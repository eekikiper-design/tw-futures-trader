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
    """SOR 雙腿權益查詢（不需簽章、只讀）——2026-12-28 起分開查：

    - QBal（國內）：BALN 帳戶權益／EXAMT 可動用餘額／IMAMT 原始保證金／ACBAL 本日餘額
    - QBalF（國外）：DBALN 本日權益／DBALNE 可委託額／DTIMMRG 部位保金／DWARN 風險係數

    回傳 {"domestic": {...}, "foreign": {...}} 或 {"error": ...}。
    work_id 出自 SDK「參考範例_SorApiCSTester查詢.pdf」。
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
        out = {}

        # 1) QBal 國內權益數（分幣別：NTX 台幣 / USD 美金；單一幣別查詢，需分次）
        def num(row_, k):
            try:
                return float(row_.get(k, "").strip())
            except (ValueError, AttributeError):
                return None

        async def _qbal(mcode):
            client._last_task_result = ""
            sent = client.send_task_request(
                "QBal", [("bkno", acc.bkno), ("ivac", acc.ivac), ("MCODE", mcode)])
            await asyncio.sleep(3)
            rows = _parse_task_result(client._last_task_result)
            if not sent or not rows:
                return {}
            r = rows[0]
            return {"baln": num(r, "BALN"), "examt": num(r, "EXAMT"),
                    "imamt": num(r, "IMAMT"), "mmamt": num(r, "MMAMT"),
                    "acbal": num(r, "ACBAL"), "unpl": num(r, "UNPL"),
                    "acno": r.get("ACNO"), "time": r.get("QTIME")}
        ntd = await _qbal("NTX")
        if not ntd:
            return {"error": "QBal NTX 無結果"}
        out["domestic"] = {"ntd": ntd, "usd": await _qbal("USD")}

        # 2) QBalF 國外權益數（分幣別：USD 美金 / NTD 台幣；空幣別列為約當台幣彙整）
        client._last_task_result = ""
        sent = client.send_task_request(
            "QBalF", [("bkno", acc.bkno), ("ivac", acc.ivac), ("CURRENCY", "ALL")])
        await asyncio.sleep(4)
        raw = client._last_task_result
        rows = _parse_task_result(raw)
        if not sent or not rows:
            return {**out, "foreign": {"note": "QBalF 無結果（海期帳戶未入金？）"}}
        usd_row = next((r for r in rows if r.get("CURRENCY") == "USD"), None)
        ntd_row = next((r for r in rows if r.get("CURRENCY") == "NTD"), None)

        def _fx_bal(rr):
            if not rr:
                return {}
            return {"dbaln": num(rr, "DBALN"), "dbalne": num(rr, "DBALNE"),
                    "dbalnc": num(rr, "DBALNC"), "dtimmrg": num(rr, "DTIMMRG"),
                    "dwarn": num(rr, "DWARN"), "dadamt": num(rr, "DADAMT"),
                    "derate": num(rr, "DERATE")}
        out["foreign"] = {"usd": _fx_bal(usd_row), "ntd": _fx_bal(ntd_row),
                          "acno": (usd_row or ntd_row or {}).get("ACNO"),
                          "time": (usd_row or ntd_row or {}).get("QTIME")}
        return out

    try:
        return asyncio.run(_run())
    except Exception as exc:
        return {"error": f"SOR 查詢失敗：{exc}"}


def _load_state() -> dict:
    try:
        return json.loads(MARGIN_STATUS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    MARGIN_STATUS.parent.mkdir(parents=True, exist_ok=True)
    MARGIN_STATUS.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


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
    # 雙腿分拆（2026-12-28）：國內 TXF 腿與國外 MTWN 腿各自算保證金＋MDD＋緩衝。
    # MDD 總額維持原定義（mdd_pct × TXF 名目），依兩腿名目比例分拆，總水位與舊版一致。
    mdd_total = mg["mdd_pct"] * txf_notional
    txf_share = txf_notional / (txf_notional + mtwn_notional)
    txf_initial = mg["txf_initial_twd"]
    mtwn_initial = mg["mtwn_initial_twd"] * 18
    mtwn_initial_usd = mg["mtwn_initial_usd"] * 18  # 美金保證金（分幣別檢核用）
    txf_mdd = mdd_total * txf_share
    mtwn_mdd = mdd_total * (1 - txf_share)
    mtwn_mdd_usd = mtwn_mdd / float(fx)
    txf_buffer = txf_initial * mg["safety_buffer_ratio"]
    mtwn_buffer = mtwn_initial * mg["safety_buffer_ratio"]
    mtwn_buffer_usd = mtwn_initial_usd * mg["safety_buffer_ratio"]
    initial_margin = txf_initial + mtwn_initial
    return {
        "txf": float(txf), "mtwn": float(mtwn), "fx": float(fx),
        "txf_notional": txf_notional, "mtwn_notional": mtwn_notional,
        "initial_margin": initial_margin,
        "maintenance": initial_margin * mg["maintenance_ratio"],
        "mdd_amount": txf_mdd + mtwn_mdd,
        "buffer": txf_buffer + mtwn_buffer,
        "safety_level": initial_margin + txf_mdd + mtwn_mdd + txf_buffer + mtwn_buffer,
        "txf_leg": {"initial": txf_initial, "mdd": txf_mdd, "buffer": txf_buffer,
                     "safety": txf_initial + txf_mdd + txf_buffer},
        "mtwn_leg": {"initial": mtwn_initial, "mdd": mtwn_mdd, "buffer": mtwn_buffer,
                      "safety": mtwn_initial + mtwn_mdd + mtwn_buffer,
                      "initial_usd": mtwn_initial_usd, "mdd_usd": mtwn_mdd_usd,
                      "buffer_usd": mtwn_buffer_usd,
                      "safety_usd": mtwn_initial_usd + mtwn_mdd_usd + mtwn_buffer_usd},
    }


def normalize_to_twd(balances: dict, fx: float):
    """多幣別權益 → 約當台幣（統一核算工廠：正負平衡 + 永豐折價）。

    國內/國外帳戶都用同一套換算，再分別對應各自帳戶與保證金。
    - 台幣（NTD/NTX）：1:1。
    - 美金（USD）為正 → 90% 匯率（正外幣換台幣打 9 折）。
    - 美金為負 → 110% 匯率（負外幣加 10% 匯率風險）。
    回傳 None 表示無任何權益資料。
    """
    total = 0.0
    has = False
    for ccy, amt in balances.items():
        if amt is None:
            continue
        has = True
        if ccy in ("NTD", "NTX"):
            total += amt
        elif ccy == "USD":
            total += amt * fx * (0.90 if amt >= 0 else 1.10)
    return total if has else None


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
    ap.add_argument("--sor", action="store_true", help="SOR QBal+QBalF 雙腿分開查權益（不需簽章，只讀）")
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
        "",
        f"分腿：TXF 原始 NT${fmt(r['txf_leg']['initial'])}／水位 NT${fmt(r['txf_leg']['safety'])}｜"
        f"MTWN×18 原始 NT${fmt(r['mtwn_leg']['initial'])}／水位 NT${fmt(r['mtwn_leg']['safety'])}",
    ]

    status = "估算（未查真實帳戶）"
    notify = {"dom_twd": None, "frn_twd": None, "margin_call": None}
    if args.sor:
        bal = query_sor_balance()
        if "error" in bal:
            lines.append("\n⚠️ SOR 查詢失敗：" + bal["error"])
            status = "查詢失敗"
        else:
            dom, frn = bal.get("domestic", {}), bal.get("foreign", {})
            dom_ntd = dom.get("ntd") or {}
            dom_usd = dom.get("usd") or {}
            frn_usd_bal = frn.get("usd", {}).get("dbaln")
            frn_ntd_bal = frn.get("ntd", {}).get("dbaln")
            fx_rate = r["fx"]
            dom_twd = normalize_to_twd({"NTD": dom_ntd.get("baln"), "USD": dom_usd.get("baln")}, fx_rate)
            frn_twd = normalize_to_twd({"NTD": frn_ntd_bal, "USD": frn_usd_bal}, fx_rate)
            notify["dom_twd"] = dom_twd
            notify["frn_twd"] = frn_twd
            lines += [
                "",
                "── 雙腿分開檢核（2026-12-28 起：QBal 國內 ＋ QBalF 國外）──",
            ]
            verdicts = []
            # 國內腿（TXF）：約當台幣（正負平衡）vs 台幣保證金
            if dom_twd is None:
                lines.append("⚠️ 國內 QBal 無資料")
            else:
                gap_s = dom_twd - r["txf_leg"]["safety"]
                gap_i = dom_twd - r["txf_leg"]["initial"]
                lines += [
                    "",
                    f"🇹🇼 國內腿 TXF（QBal {dom_ntd.get('acno')} @ {dom_ntd.get('time')}）：",
                    f"  台幣權益 NTX：NT${fmt(dom_ntd['baln'])}｜美金權益 USD：US${fmt(dom_usd.get('baln'), 2)}",
                    f"  約當台幣（正負平衡＋10%折價）：NT${fmt(dom_twd)}",
                    f"  需原始保證金：NT${fmt(r['txf_leg']['initial'])}｜安全水位：NT${fmt(r['txf_leg']['safety'])}",
                ]
                if gap_s >= 0:
                    lines.append(f"  ✅ 國內足夠（+NT${fmt(gap_s)}）")
                    verdicts.append("pass")
                elif gap_i >= 0:
                    lines.append(f"  🟡 國內偏緊（低於安全水位 NT${fmt(-gap_s)}，夠開倉）")
                    verdicts.append("warn")
                else:
                    lines.append(f"  🔴 國內不足（低於原始保證金 NT${fmt(-gap_i)}，禁止開倉）")
                    verdicts.append("fail")
            # 國外腿（MTWN）：約當台幣（正負平衡）vs 台幣保證金；美金本位供參考
            if frn_twd is None:
                note = frn.get("note") or "QBalF 無資料（海期帳戶未入金？）"
                lines.append(f"\n🌏 國外腿 TWN/MTWN：⚠️ {note}")
                verdicts.append("fail")
            else:
                gap_s = frn_twd - r["mtwn_leg"]["safety"]
                gap_i = frn_twd - r["mtwn_leg"]["initial"]
                lines += [
                    "",
                    f"🌏 國外腿 TWN/MTWN（QBalF {frn.get('acno')} @ {frn.get('time')}）：",
                    f"  美金 USD：US${fmt(frn_usd_bal, 2)}｜台幣 NTD：NT${fmt(frn_ntd_bal)}",
                    f"  約當台幣（正負平衡＋10%折價）：NT${fmt(frn_twd)}",
                    f"  需原始保證金：NT${fmt(r['mtwn_leg']['initial'])}（=US$1,210×18）｜安全水位：NT${fmt(r['mtwn_leg']['safety'])}",
                ]
                if gap_s >= 0:
                    lines.append(f"  ✅ 國外足夠（+NT${fmt(gap_s)}）")
                    verdicts.append("pass")
                elif gap_i >= 0:
                    lines.append(f"  🟡 國外偏緊（低於安全水位 NT${fmt(-gap_s)}，夠開倉）")
                    verdicts.append("warn")
                else:
                    lines.append(f"  🔴 國外不足（低於原始保證金 NT${fmt(-gap_i)}，禁止開倉）")
                    verdicts.append("fail")
            lines.append("")
            if "fail" in verdicts:
                lines.append("🔴 整體：至少一腿不足（禁止開倉／需補足）")
                status = "不足"
            elif "warn" in verdicts:
                lines.append("🟡 整體：有腿偏緊（夠開倉但建議補充）")
                status = "偏緊"
            else:
                lines.append("✅ 整體：雙腿都足夠")
                status = "足夠"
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
                notify["margin_call"] = real.get("margin_call")
                notify["dom_twd"] = eq  # Shioaji 的國內權益（若有，覆蓋 QBal）
                # Shioaji api.margin() 只反映「國內腿 TXF」→ 比對 txf_leg，不再用合併水位（2026-12-28）
                gap_s = eq - r["txf_leg"]["safety"]
                gap_i = eq - r["txf_leg"]["initial"]
                lines += [
                    "",
                    f"🇹🇼 國內腿 TXF（Shioaji 真實帳戶）：",
                    f"  帳戶權益：NT${fmt(eq)}",
                    f"  可用保證金：NT${fmt(real['available'])}",
                    f"  margin_call：{fmt(real['margin_call'])}",
                    f"  需原始保證金：NT${fmt(r['txf_leg']['initial'])}｜安全水位：NT${fmt(r['txf_leg']['safety'])}",
                ]
                if gap_s >= 0:
                    lines.append(f"  ✅ 國內足夠（+NT${fmt(gap_s)}）")
                    live_status = "足夠"
                elif gap_i >= 0:
                    lines.append(f"  🟡 國內偏緊（低於安全水位 NT${fmt(-gap_s)}，夠開倉）")
                    live_status = "偏緊"
                else:
                    lines.append(f"  🔴 國內不足（低於原始保證金 NT${fmt(-gap_i)}，禁止開倉）")
                    live_status = "不足"
                # 與 --sor 的雙腿結果取「較差」的（不足 > 偏緊 > 足夠）
                rank = {"足夠": 0, "偏緊": 1, "不足": 2}
                if rank.get(live_status, 0) > rank.get(status, 0):
                    status = live_status

    text = "\n".join(lines)
    print(text)

    # ---- Telegram 通知（2026-12-28 擴充：A 追繳 / B 每日摘要 / C 臨界預警 / 原狀態變化）----
    state = _load_state()
    today = datetime.now().strftime("%Y-%m-%d")
    msgs = []
    queried = args.sor or args.live

    # 原狀態變化（偏緊/不足 且狀態有變 → 發整份）
    if queried and status in ("偏緊", "不足"):
        if state.get("status") != status:
            msgs.append(text)
        state["status"] = status
    elif queried and status == "足夠":
        state["status"] = "足夠"

    # A 追繳告警（margin_call > 0 → 立即發）
    mc = notify.get("margin_call")
    if mc is not None:
        try:
            mc_v = float(mc)
        except (TypeError, ValueError):
            mc_v = 0.0
        if mc_v > 0:
            if state.get("margin_call") != "yes":
                msgs.append(f"🚨 追繳告警：margin_call = NT${fmt(mc_v)}（帳戶被追繳，請立即處理）")
                state["margin_call"] = "yes"
        else:
            state.pop("margin_call", None)

    # C 臨界預警（任一腿約當台幣權益 < 原始保證金 × 1.2）
    for leg_key, bal_key, label in (
            ("txf_leg", "dom_twd", "國內腿 TXF"),
            ("mtwn_leg", "frn_twd", "國外腿 TWN/MTWN")):
        bal = notify.get(bal_key)
        threshold = r[leg_key]["initial"] * 1.2
        if bal is not None and bal < threshold:
            if state.get(f"warn_{leg_key}") != "yes":
                msgs.append(f"⚠️ 臨界預警：{label}約當台幣 NT${fmt(bal)} 低於原始保證金×1.2（NT${fmt(threshold)}）")
                state[f"warn_{leg_key}"] = "yes"
        else:
            state.pop(f"warn_{leg_key}", None)

    # B 每日摘要（每天一次，08:30 後第一次執行時發整份）
    _hm = datetime.now().hour * 60 + datetime.now().minute
    if queried and state.get("daily") != today and _hm >= 8 * 60 + 30:
        if text not in msgs:
            msgs.append(text)
        state["daily"] = today

    _save_state(state)
    for m in msgs:
        ok = send_telegram(m)
        print("已送 Telegram" if ok else "Telegram 未送出（無憑證）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
