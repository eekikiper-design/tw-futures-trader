#!/usr/bin/env python3
"""賣 1 口 TXFA7（台指空）——實盤對沖國內腿。使用者核准後執行。

用法：
  .venv\\Scripts\\python.exe scripts\\txf_sell_1.py
"""
import os
import sys
import time


def _sandbox_env() -> None:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ws = os.path.join(base, ".shioaji_env")
    for sub in ("home", "tmp", "localappdata", "appdata"):
        os.makedirs(os.path.join(ws, sub), exist_ok=True)
    os.environ["HOME"] = os.path.join(ws, "home")
    os.environ["USERPROFILE"] = os.path.join(ws, "home")
    os.environ["TMP"] = os.path.join(ws, "tmp")
    os.environ["TEMP"] = os.path.join(ws, "tmp")
    os.environ["LOCALAPPDATA"] = os.path.join(ws, "localappdata")
    os.environ["APPDATA"] = os.path.join(ws, "appdata")


def main() -> int:
    _sandbox_env()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    from dotenv import load_dotenv
    load_dotenv(os.path.join(root, ".env"))
    import shioaji as sj

    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(),
              secret_key=os.environ["SJ_SEC_KEY"].strip(),
              force_refresh=True)

    # CA 憑證啟用（正式環境下單必要；否則會回「CA not activated」）
    ca_path = os.environ.get("SJ_CA_PATH", "").strip()
    ca_passwd = os.environ.get("SJ_CA_PASSWD", "").strip()
    if not ca_path:
        print("缺 SJ_CA_PATH")
        return 1
    try:
        api.activate_ca(ca_path=ca_path, ca_passwd=ca_passwd)
    except TypeError:
        account = getattr(api, "futopt_account", None)
        person_id = getattr(account, "person_id", None)
        api.activate_ca(ca_path=ca_path, ca_passwd=ca_passwd, person_id=person_id)
    print("CA activated")

    cands = [c for c in api.contracts.futures("TXF") if c.code == "TXFA7"]
    if not cands:
        print("找不到 TXFA7 契約")
        return 1
    contract = cands[0]

    snaps = api.snapshots([contract])
    if not snaps:
        print("無快照")
        return 1
    snap = snaps[0]
    # Shioaji Snapshot 的買價欄位是 buy_price（=bid），賣價是 sell_price（=ask）
    bid = getattr(snap, "buy_price", None)
    if not bid:
        print("無 bid 報價")
        return 1
    print(f"TXFA7 bid(buy_price) = {bid}")

    order = sj.FuturesOrder(
        price=float(bid),
        quantity=1,
        action=sj.Action.Sell,
        price_type=sj.FuturesPriceType.LMT,
        time_in_force=sj.TimeInForce.ROD,
        octype=sj.FuturesOCType.Auto,
        account=api.futopt_account,
    )
    trade = api.place_order(contract, order)
    print("place_order done, trade id =", getattr(getattr(trade, "order", None), "id", None))
    time.sleep(6)
    try:
        api.update_status(trade=trade)
        st = getattr(getattr(trade, "status", None), "status", "?")
        deal = getattr(getattr(trade, "status", None), "deal_quantity", 0)
        print(f"status = {st}, deal_quantity = {deal}")
    except Exception as exc:
        print(f"update_status 失敗: {type(exc).__name__}: {exc}")
    api.logout()
    return 0


if __name__ == "__main__":
    sys.exit(main())
