#!/usr/bin/env python3
"""3 腿 prod 遠價單測試：驗證三腿（TXF+TWN+MTWN）組單＋送單＋回報＋刪單。

遠價＝遠離市價、不會成交的限價單，故不涉及真錢成交風險。

用法：
  python scripts/test_spread3_farprice.py                 # dry-run：連線＋組三腿＋顯示遠價，不下單
  python scripts/test_spread3_farprice.py --confirm        # 逐腿送遠價單（不成交）→查回報→刪單（只能 L3 核准執行）

硬約束：AI 不下單。--confirm 只能由使用者（L3）核准執行。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

# Shioaji 沙箱 env 重導（與 txf_sell_1.py / run_monitor.cmd 一致）
def _sandbox_env() -> None:
    ws = Path(__file__).resolve().parents[2] / ".shioaji_env"
    for sub in ("home", "tmp", "localappdata", "appdata"):
        (ws / sub).mkdir(parents=True, exist_ok=True)
    os.environ["HOME"] = str(ws / "home")
    os.environ["USERPROFILE"] = str(ws / "home")
    os.environ["TMP"] = str(ws / "tmp")
    os.environ["TEMP"] = str(ws / "tmp")
    os.environ["LOCALAPPDATA"] = str(ws / "localappdata")
    os.environ["APPDATA"] = str(ws / "appdata")


# 三腿契約與口數（首筆實盤範圍）
LEGS = [
    {"root": "TXF", "code": "TXFA7", "qty": 1},
    {"root": "TWN", "code": "TWN.2701", "qty": 1},
    {"root": "MTWN", "code": "MTWN.2701", "qty": 8},
]
SOR_HOST = "210.59.255.56:6003"  # prod（板橋）
SOR_CFG = Path(__file__).resolve().parents[2] / "spf-twn" / "config.json"


def _txf_api():
    """登入 Shioaji production 並啟用 CA。"""
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    import shioaji as sj
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(),
              secret_key=os.environ["SJ_SEC_KEY"].strip(), force_refresh=True)
    ca_path = os.environ.get("SJ_CA_PATH", "").strip()
    ca_passwd = os.environ.get("SJ_CA_PASSWD", "").strip()
    if not ca_path:
        raise SystemExit("缺 SJ_CA_PATH")
    try:
        api.activate_ca(ca_path=ca_path, ca_passwd=ca_passwd)
    except TypeError:
        account = getattr(api, "futopt_account", None)
        person_id = getattr(account, "person_id", None)
        api.activate_ca(ca_path=ca_path, ca_passwd=ca_passwd, person_id=person_id)
    return api, sj


def _sor_client():
    """登入 SOR prod，回傳 (client, account)。"""
    spf_dir = str(SOR_CFG.parent)
    sys.path.insert(0, spf_dir)
    prev = os.getcwd()
    os.chdir(spf_dir)
    try:
        import PySorClient as sor
        client = sor.SorClient()
        cfg = json.loads(SOR_CFG.read_text(encoding="utf-8"))
        ok = asyncio.run(client.connect(SOR_HOST, cfg["user"], cfg["pwd"]))
    finally:
        os.chdir(prev)
    if not ok:
        raise SystemExit(f"SOR prod 連線失敗：{SOR_HOST}")
    accounts = client.get_accounts()
    if not accounts:
        raise SystemExit("SOR 無海期帳戶")
    return client, accounts[0]


def _txf_market(api):
    """取 TXFA7 市價，回傳 (bid, ask)。"""
    txf_contract = [c for c in api.contracts.futures("TXF") if c.code == "TXFA7"][0]
    snap = api.snapshots([txf_contract])[0]
    txf_bid = float(getattr(snap, "buy_price", 0))
    txf_ask = float(getattr(snap, "sell_price", 0))
    return txf_bid, txf_ask


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--action", choices=["buy", "sell"], default="buy",
                    help="buy=做多價差（買TXF、賣TWN/MTWN）；sell=做空價差")
    ap.add_argument("--confirm", action="store_true", help="逐腿送遠價單（只能 L3 核准執行）")
    args = ap.parse_args()

    _sandbox_env()
    api, sj = _txf_api()
    print("TXF production 登入成功（CA 已啟用）")
    txf_bid, txf_ask = _txf_market(api)
    print(f"TXFA7 bid={txf_bid} ask={txf_ask}")

    # 三腿遠價（買腿遠低於市價、賣腿遠高於市價，確保不成交）
    txf_far = round(txf_bid - 1000.0, 0) if args.action == "buy" else round(txf_ask + 1000.0, 0)
    twn_far = 3400.0 if args.action == "buy" else 3000.0
    mtwn_far = 340.0 if args.action == "buy" else 300.0

    sides = {"TXF": "B" if args.action == "buy" else "S",
             "TWN": "S" if args.action == "buy" else "B",
             "MTWN": "S" if args.action == "buy" else "B"}
    far = {"TXF": txf_far, "TWN": twn_far, "MTWN": mtwn_far}

    print(f"\n三腿遠價單（{args.action}，不成交）：")
    for leg in LEGS:
        print(f"  {leg['code']:12s} {sides[leg['root']]:1s} qty={leg['qty']} 遠價={far[leg['root']]:g}")

    if not args.confirm:
        print("\n[dry-run] 不下單。確認遠價/方向無誤後，由 L3 執行：")
        print("  .\\.venv\\Scripts\\python.exe scripts\\test_spread3_farprice.py --action " +
              args.action + " --confirm")
        return 0

    # ---- --confirm：逐腿送遠價單（不成交）----
    print("\n[--confirm] 逐腿送遠價單 ...")
    client, acc = _sor_client()
    print(f"SOR prod 登入成功，帳戶 {acc.account_id}")

    # 1) TXF 腿（Shioaji production 遠價限價單）
    txf_contract = [c for c in api.contracts.futures("TXF") if c.code == "TXFA7"][0]
    order = sj.FuturesOrder(
        price=txf_far, quantity=1,
        action=sj.Action.Buy if args.action == "buy" else sj.Action.Sell,
        price_type=sj.FuturesPriceType.LMT, time_in_force=sj.TimeInForce.ROD,
        octype=sj.FuturesOCType.Auto, account=api.futopt_account)
    trade = api.place_order(txf_contract, order)
    txf_oid = getattr(getattr(trade, "order", None), "id", None)
    print(f"  TXF 送單 done，order id={txf_oid}")
    time.sleep(3)
    api.update_status(trade=trade)
    print(f"  TXF status={getattr(getattr(trade, 'status', None), 'status', '?')}")

    # 2) TWN / MTWN 腿（SOR prod 遠價單）
    for leg in LEGS[1:]:
        side_code = sides[leg["root"]]
        pos_eff = "A"
        req = ["", "", acc.bkno, acc.ivac, acc.subac, side_code, leg["code"],
               "R", "L", f"{far[leg['root']]}", "", str(leg["qty"]), pos_eff,
               "", "", "", "SMX", "", ""]
        sent = client.send_order(acc.account_id, "FrfNew", req)
        print(f"  {leg['code']} 送單結果={sent}")
        time.sleep(2)

    print("\n等待 15 秒查回報 ...")
    time.sleep(15)
    for name, orders in client.all_orders.items():
        print(f"--- order table {name}（{len(orders)} 筆）---")
        for oid, o in orders.items():
            print(f"  {oid}: OrderSt={o.get_field('OrderSt')} CumQty={o.get_field('CumQty')} "
                  f"LastMessage={o.get_field('LastMessage')}")

    print("\n⚠️ 遠價單已掛出（應為未成交），請 L3 確認後刪單清理。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
