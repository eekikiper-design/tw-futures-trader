#!/usr/bin/env python3
"""保證金檢核：依當前指數算所需保證金 + 安全水位，比對帳戶資金，不足時通知。

API 保證金查詢：Shioaji 有 `api.margin(account=api.futopt_account)`，
回 equity / available_margin / initial_margin / maintenance_margin / margin_call / risk_indicator。

用法：
  python scripts/margin_check.py            # 估算模式（signal.json 價格 + config 保證金）
  python scripts/margin_check.py --live     # 真實模式（Shioaji 登入查 api.margin()）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MARGIN_STATUS = ROOT / "reports" / "paper" / "margin_status.txt"
SOR_PROD_HOST = "210.59.255.56:6003"


def _parse_task_result(text: str) -> list[dict]:
    """解析 SOR task result（\x01 分隔表格）→ list[dict]（與 spf-twn/test_sor_query.py 同格式）。"""
    if not text:
        return []
    header = None
    rows: list[dict] = []
    for raw in text.split("\n"):
        ln = raw.strip("\r")
        if not ln:
            continue
        if ln.startswith(("\x02", "big5", "records")):
            continue
        if header is None:
            if "BKNO" in ln or "ACNO" in ln or "ACCT" in ln.upper():
                header = [f for f in ln.lstrip("\x03").split("\x01") if f != ""]
            continue
        fields = ln.split("\x01")
        if len(fields) >= len(header):
            rows.append(dict(zip(header, fields[: len(header)])))
    return rows


def query_sor_balance() -> dict:
    """SOR QBal（國內權益數查詢）——不需簽章、只讀。

    回傳 BALN（帳戶權益）、EXAMT（可動用餘額）、IMAMT（原始保證金）、
    MMAMT（維持保證金）、ACBAL（本日餘額）、UNPL（未平倉損益）。
    2026-12-24 起用（work_id 出自 SDK「參考範例_SorApiCSTester查詢.pdf」）。
    """
    spf_dir = ROOT.parent / "spf-twn"
    if not (spf_dir / "PySorClient.py").exists():
        return {"error": "spf-twn/PySorClient.py 不存在"}
    sys.path.insert(0, str(spf_dir))
    try:
        cfg = json.loads((spf_dir / "config.json").read_text(encoding="utf-8"))
    except Exception as exc:
        return {"error": f"spf-twn/config.json 讀取失敗：{exc}"}

    async def _run():
        import importlib
        prev_cwd = os.getcwd()
        os.chdir(str(spf_dir))  # PySorClient 從 CWD 載 SinoPacSorApiCA.dll/SorApi.dll
        try:
            sor = importlib.import_module("PySorClient")
            client = sor.SorClient()
            ok = await client.connect(SOR_PROD_HOST, cfg["user"], cfg["pwd"])
        finally:
            os.chdir(prev_cwd)
        if not ok:
            return {"error": "SOR 連線失敗"}
        accs = client.get_accounts()
        if not accs:
            return {"error": "SOR 無可用帳戶"}
        acc = accs[0]
        client._last_task_result = ""
        sent = client.send_task_request(
            "QBal", [("bkno", acc.bkno), ("ivac", acc.ivac), ("MCODE", "NTX")])
        await asyncio.sleep(4)
        raw = client._last_task_result
        rows = _parse_task_result(raw)
        if not sent or not rows:
            return {"error": f"QBal 無結果（raw {len(raw)} bytes）"}
        row = rows[0]

        def num(k):
            try:
                return float(row.get(k, "").strip())
            except (ValueError, AttributeError):
                return None
        return {"baln": num("BALN"), "examt": num("EXAMT"), "imamt": num("IMAMT"),
                "mmamt": num("MMAMT"), "acbal": num("ACBAL"), "unpl": num("UNPL"),
                "acno": row.get("ACNO"), "time": row.get("QTIME")}

    try:
        return asyncio.run(_run())
    except Exception as exc:
        return {"error": f"SOR 查詢失敗：{exc}"}


def _load_last_status() -> str:
    try:
        return MARGIN_STATUS.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _save_last_status(status: str) -> None:
    MARGIN_STATUS.parent.mkdir(parents=True, exist_ok=True)
    MARGIN_STATUS.write_text(status, encoding="utf-8")


# ---------------------------------------------------------------- 載入
def _sandbox_env() -> None:
    """DSH 沙箱：把寫檔位置指到 workspace，否則 Shioaji 的 token pool 會被拒（存取被拒）。"""
    ws = ROOT.parent / ".shioaji_env"
    for sub in ("home", "tmp", "localappdata", "appdata"):
        os.makedirs(ws / sub, exist_ok=True)
    os.environ["HOME"] = str(ws / "home")
    os.environ["USERPROFILE"] = str(ws / "home")
    os.environ["TMP"] = str(ws / "tmp")
    os.environ["TEMP"] = str(ws / "tmp")
    os.environ["LOCALAPPDATA"] = str(ws / "localappdata")
    os.environ["APPDATA"] = str(ws / "appdata")


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config/spread.yaml").read_text(encoding="utf-8"))


def load_prices() -> dict:
    p = ROOT / "reports/sgx/spread_signal.json"
    if not p.exists():
        return {}
    try:
        sig = json.loads(p.read_text(encoding="utf-8"))
        return {"txf": sig.get("txf_mid"), "mtwn": sig.get("twn_price"),
                "fx": sig.get("usdtwd"), "ts": sig.get("ts", "")}
    except Exception:
        return {}


# ---------------------------------------------------------------- 計算
def compute(cfg: dict, prices: dict) -> dict | None:
    inst, mg = cfg["instrument"], cfg["margin"]
    txf, mtwn, fx = prices.get("txf"), prices.get("mtwn"), prices.get("fx")
    if None in (txf, mtwn, fx):
        return None
    txf_notional = float(txf) * inst["txf_multiplier_twd"]
    mtwn_notional = float(mtwn) * inst["mtwn_multiplier_usd"] * float(fx) * 18
    initial_margin = mg["txf_initial_twd"] + mg["mtwn_initial_twd"] * 18
    maintenance = initial_margin * mg["maintenance_ratio"]
    mdd_amount = mg["mdd_pct"] * txf_notional
    buffer = initial_margin * mg["safety_buffer_ratio"]
    safety_level = initial_margin + mdd_amount + buffer
    return {
        "txf": float(txf), "mtwn": float(mtwn), "fx": float(fx),
        "txf_notional": txf_notional, "mtwn_notional": mtwn_notional,
        "initial_margin": initial_margin, "maintenance": maintenance,
        "mdd_amount": mdd_amount, "buffer": buffer, "safety_level": safety_level,
    }


def query_real_margin() -> dict:
    """Shioaji 登入查真實保證金（需 .env 的 SJ_API_KEY/SEC_KEY）。"""
    _sandbox_env()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    import shioaji as sj
    api = sj.Shioaji()
    try:
        # force_refresh=True：1.7.x 需此參數避免「406 Account Not Acceptable」
        api.login(api_key=os.environ["SJ_API_KEY"].strip(),
                  secret_key=os.environ["SJ_SEC_KEY"].strip(),
                  force_refresh=True)
    except Exception as exc:
        return {"error": f"login 失敗：{exc}"}
    try:
        m = api.margin(account=api.futopt_account)
        return {
            "equity": float(getattr(m, "equity", 0) or 0),
            "available": float(getattr(m, "available_margin", 0) or 0),
            "initial": float(getattr(m, "initial_margin", 0) or 0),
            "maintenance": float(getattr(m, "maintenance_margin", 0) or 0),
            "margin_call": float(getattr(m, "margin_call", 0) or 0),
            "risk_indicator": float(getattr(m, "risk_indicator", 0) or 0),
        }
    except Exception as exc:
        return {"error": f"api.margin 失敗：{exc}"}
    finally:
        try:
            api.logout()
        except Exception:
            pass


def send_telegram(text: str) -> bool:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        urllib.request.urlopen(url, data=data, timeout=10)
        return True
    except Exception:
        return False


def fmt(x, nd=0):
    return "-" if x is None else f"{float(x):,.{nd}f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="Shioaji 登入查真實帳戶保證金")
    ap.add_argument("--sor", action="store_true", help="SOR QBal 查國內權益數（不需簽章，只讀）")
    args = ap.parse_args()

    cfg = load_config()
    prices = load_prices()
    r = compute(cfg, prices)
    if r is None:
        print("無法取得目前價格（signal.json 缺 TXF/MTWN/FX），請先跑 monitor_spread")
        return 2

    lines = [
        "📐 保證金檢核｜" + prices.get("ts", ""),
        "",
        f"台指期 TXF {fmt(r['txf'])}｜富台指 MTWN {fmt(r['mtwn'], 1)}｜FX {fmt(r['fx'], 3)}",
        f"名目：TXF 腿 NT${fmt(r['txf_notional'])}｜MTWN 腿 NT${fmt(r['mtwn_notional'])}",
        "",
        f"原始保證金：NT${fmt(r['initial_margin'])}",
        f"維持保證金：NT${fmt(r['maintenance'])}（原始×{cfg['margin']['maintenance_ratio']}）",
        f"最大回撤金額：NT${fmt(r['mdd_amount'])}（MDD {cfg['margin']['mdd_pct']*100:.2f}% × 名目）",
        f"追繳/跳空緩衝：NT${fmt(r['buffer'])}",
        f"── 安全水位：NT${fmt(r['safety_level'])} ──",
    ]

    status = "估算（未查真實帳戶）"
    if args.sor:
        bal = query_sor_balance()
        if "error" in bal:
            lines.append("\n⚠️ SOR QBal 查詢失敗：" + bal["error"])
            status = "查詢失敗"
        else:
            lines += [
                "",
                f"SOR 權益數（QBal {bal['acno']} @ {bal['time']}）：",
                f"  帳戶權益 BALN：NT${fmt(bal['baln'])}",
                f"  可動用餘額 EXAMT：NT${fmt(bal['examt'])}",
                f"  原始保證金 IMAMT：NT${fmt(bal['imamt'])}",
                f"  本日餘額 ACBAL：NT${fmt(bal['acbal'])}",
            ]
            if bal["baln"] is not None:
                if bal["baln"] >= r["safety_level"]:
                    lines.append(f"✅ 足夠（SOR 權益 − 安全水位 = +NT${fmt(bal['baln'] - r['safety_level'])}）")
                    status = "足夠"
                elif bal["baln"] >= r["initial_margin"]:
                    lines.append(f"🟡 偏緊（SOR 權益低於安全水位，缺口 NT${fmt(r['safety_level'] - bal['baln'])}）")
                    status = "偏緊"
                else:
                    lines.append(f"🔴 不足（SOR 權益低於原始保證金，缺口 NT${fmt(r['initial_margin'] - bal['baln'])}，禁止開倉）")
                    status = "不足"
    if args.live:
        # 交易時段才查真實帳戶（非交易時段/週末略過，避免每 30 分打爆 Shioaji 額度）
        _now = datetime.now()
        _m = _now.hour * 60 + _now.minute
        in_trading = _now.weekday() < 5 and (
            (8 * 60 + 45 <= _m <= 13 * 60 + 45) or (_m >= 15 * 60) or (_m < 5 * 60)
        )
        if not in_trading:
            print("非交易時段，略過真實帳戶查詢（避免浪費 Shioaji 額度）")
            status = "非交易時段略過"
        else:
            real = query_real_margin()
            if "error" in real:
                lines.append("\n⚠️ 真實帳戶查詢失敗：" + real["error"])
                status = "查詢失敗"
            else:
                eq = real["equity"]
                gap = r["safety_level"] - eq
                lines += [
                    "",
                    f"帳戶權益：NT${fmt(eq)}",
                    f"可用保證金：NT${fmt(real['available'])}",
                    f"margin_call：{fmt(real['margin_call'])}",
                ]
                if eq >= r["safety_level"]:
                    lines.append(f"✅ 足夠（權益 − 安全水位 = +NT${fmt(eq - r['safety_level'])}）")
                    status = "足夠"
                elif eq >= r["initial_margin"]:
                    lines.append(f"🟡 偏緊（低於安全水位，缺口 NT${fmt(gap)}；夠開倉但建議補充）")
                    status = "偏緊"
                else:
                    lines.append(f"🔴 不足（低於原始保證金，缺口 NT${fmt(gap)}，禁止開倉／需補充）")
                    status = "不足"

    text = "\n".join(lines)
    print(text)

    # 去重：狀態沒變就不重複發 Telegram（避免每 30 分發一次相同的「🔴 不足」）
    if args.live and status in ("偏緊", "不足"):
        last = _load_last_status()
        if last == status:
            print(f"\n（狀態與上次同為 {status}，略過 Telegram 避免重複）")
        else:
            ok = send_telegram(text)
            print("\n已送 Telegram" if ok else "\nTelegram 未送出（無憑證）")
            if ok:
                _save_last_status(status)
    elif args.live and status == "足夠":
        _save_last_status("足夠")  # 恢復足夠後重置，未來再不足會重新通知
    return 0


if __name__ == "__main__":
    sys.exit(main())
