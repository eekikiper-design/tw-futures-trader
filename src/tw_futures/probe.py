"""Shioaji 唯讀檢查（probe）。

目的：在不送出任何委託的前提下，確認：
1. API Key 能否登入
2. 帳戶清單（有沒有期貨帳戶）
3. 個股 1 分 K / snapshot 能否取得
4. 股票期貨 chain / 1 分 K 能否取得（有些權限可能擋）
5. API 流量使用量

限制：只呼叫 contracts / kbars / snapshots / list_positions / usage，
      絕對不呼叫 place_order / cancel_order / update_order。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

from .config import Config
from .constants import TAIPEI
from .security import redact_object


def _mask(value: Any, keep: int = 4) -> str:
    text = str(value or "")
    if not text:
        return "(空)"
    if len(text) <= keep:
        return "*" * len(text)
    return text[:keep] + "*" * (len(text) - keep)


def _ns_to_text(value: Any) -> str:
    try:
        return (
            datetime.fromtimestamp(int(value) / 1e9, tz=timezone.utc)
            .astimezone(TAIPEI)
            .strftime("%Y-%m-%d %H:%M")
        )
    except Exception:
        return str(value)


def _check_kbars(api: Any, contract: Any, days: int = 10) -> Dict[str, Any]:
    end = date.today()
    start = end - timedelta(days=days)
    try:
        kbars = api.kbars(
            contract=contract,
            start=start.isoformat(),
            end=end.isoformat(),
        )
        timestamps = list(getattr(kbars, "ts", []) or [])
        return {
            "ok": bool(timestamps),
            "rows": len(timestamps),
            "last": _ns_to_text(timestamps[-1]) if timestamps else None,
        }
    except Exception as exc:  # 權限、資料源、時間範圍錯誤
        return {"ok": False, "rows": 0, "error": f"{type(exc).__name__}: {exc}"}


def _check_snapshot(api: Any, contract: Any) -> Dict[str, Any]:
    try:
        snaps = api.snapshots([contract])
        if not snaps:
            return {"ok": False, "error": "empty snapshots"}
        snap = snaps[0]
        return {
            "ok": True,
            "close": getattr(snap, "close", None),
            "bid": getattr(snap, "buy_price", None),
            "ask": getattr(snap, "sell_price", None),
        }
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_probe(config: Config, simulation: bool | None = None) -> Dict[str, Any]:
    """執行唯讀檢查；回傳可直接輸出的 dict（不含任何金鑰）。"""
    from dotenv import load_dotenv

    load_dotenv(".env")
    import shioaji as sj

    sim = config.shioaji.simulation if simulation is None else simulation
    report: Dict[str, Any] = {
        "simulation": sim,
        "accounts": [],
        "has_stock_account": False,
        "has_futures_account": False,
        "checks": {},
    }

    api = sj.Shioaji(simulation=sim)
    accounts = api.login(
        api_key=config.shioaji.api_key,
        secret_key=config.shioaji.secret_key,
        # 避開 1.7.6+ 對 signed=False 帳戶的 406 Account Not Acceptable
        force_refresh=True,
    ) or []

    try:
        for account in accounts:
            report["accounts"].append(
                {
                    "type": type(account).__name__,
                    "broker": getattr(account, "broker_id", None),
                    "account": _mask(getattr(account, "account_id", None)),
                    "signed": getattr(account, "signed", None),
                }
            )

        stock_account = getattr(api, "stock_account", None)
        futures_account = getattr(api, "futopt_account", None)
        report["has_stock_account"] = stock_account is not None
        report["has_futures_account"] = futures_account is not None

        # 1) 個股契約 / K 線 / snapshot
        stock_contract = None
        try:
            stock_contract = api.contracts.get("2330")
            report["checks"]["stock_contract"] = {
                "ok": stock_contract is not None,
                "code": getattr(stock_contract, "code", None),
                "exchange": getattr(stock_contract, "exchange", None),
            }
        except Exception as exc:
            report["checks"]["stock_contract"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }

        if stock_contract is not None:
            report["checks"]["stock_kbars"] = _check_kbars(api, stock_contract)
            report["checks"]["stock_snapshot"] = _check_snapshot(api, stock_contract)

        # 2) 股票期貨 chain / K 線 / snapshot
        futures_contract = None
        try:
            infos = list(api.contracts.futures("CDF") or [])
            report["checks"]["futures_chain"] = {
                "ok": bool(infos),
                "count": len(infos),
                "sample": [getattr(info, "code", None) for info in infos[:5]],
            }
            if infos:
                chosen = next(
                    (info for info in infos if str(getattr(info, "code", "")).endswith("R1")),
                    infos[0],
                )
                code = str(getattr(chosen, "code", ""))
                futures_contract = api.contracts.get(code)
                report["checks"]["futures_contract"] = {
                    "ok": futures_contract is not None,
                    "code": code,
                    "name": getattr(chosen, "name", None),
                    "multiplier": getattr(chosen, "multiplier", None),
                    "contract_size": getattr(chosen, "contract_size", None),
                }
        except Exception as exc:
            report["checks"]["futures_chain"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }

        if futures_contract is not None:
            report["checks"]["futures_kbars"] = _check_kbars(api, futures_contract)
            report["checks"]["futures_snapshot"] = _check_snapshot(api, futures_contract)

        # 3) 指數（大盤）
        try:
            index_contract = api.contracts.get("IX0001")
            report["checks"]["index_contract"] = {
                "ok": index_contract is not None,
                "code": getattr(index_contract, "code", None),
            }
            if index_contract is not None:
                report["checks"]["index_snapshot"] = _check_snapshot(api, index_contract)
        except Exception as exc:
            report["checks"]["index_contract"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }

        # 4) 證券帳務（只讀）
        if stock_account is not None:
            try:
                positions = api.list_positions(account=stock_account)
                report["checks"]["stock_positions"] = {
                    "ok": True,
                    "count": len(positions or []),
                }
            except Exception as exc:
                report["checks"]["stock_positions"] = {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }

        # 5) 流量
        try:
            usage = api.usage()
            report["usage"] = {
                "connections": getattr(usage, "connections", None),
                "bytes": getattr(usage, "bytes", None),
                "limit_bytes": getattr(usage, "limit_bytes", None),
                "remaining_bytes": getattr(usage, "remaining_bytes", None),
            }
        except Exception as exc:
            report["usage"] = {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        try:
            api.logout()
        except Exception:
            pass

    # 錯誤訊息可能包含金鑰（Shioaji 的 login 錯誤會帶 key），先遮罩
    return redact_object(
        report, config.shioaji.api_key, config.shioaji.secret_key
    )


def format_probe(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("Shioaji 唯讀檢查")
    lines.append(f"  模式：{'模擬 simulation' if report.get('simulation') else '正式 production'}")
    lines.append("")
    lines.append("帳戶：")
    accounts = report.get("accounts") or []
    if not accounts:
        lines.append("  （沒有回傳帳戶）")
    for account in accounts:
        lines.append(
            f"  - {account.get('type')}｜{account.get('broker')}｜"
            f"{account.get('account')}｜signed={account.get('signed')}"
        )
    lines.append(
        f"  證券帳戶：{'有' if report.get('has_stock_account') else '沒有'}"
        f"｜期貨帳戶：{'有' if report.get('has_futures_account') else '沒有'}"
    )
    lines.append("")
    lines.append("資料權限：")
    checks = report.get("checks") or {}
    labels = {
        "stock_contract": "個股契約 (2330)",
        "stock_kbars": "個股 1 分 K（10 天）",
        "stock_snapshot": "個股 snapshot",
        "futures_chain": "期貨商品鏈 (CDF)",
        "futures_contract": "期貨契約",
        "futures_kbars": "期貨 1 分 K（10 天）",
        "futures_snapshot": "期貨 snapshot",
        "index_contract": "指數契約 (IX0001)",
        "index_snapshot": "指數 snapshot",
        "stock_positions": "證券部位",
    }
    for key, label in labels.items():
        if key not in checks:
            continue
        result = checks[key]
        if result.get("ok"):
            detail = ""
            if key.endswith("_kbars"):
                detail = f"（{result.get('rows')} 根，最新 {result.get('last')}）"
            elif key == "futures_chain":
                detail = f"（{result.get('count')} 檔，例：{', '.join(result.get('sample') or [])}）"
            elif key in ("stock_snapshot", "futures_snapshot", "index_snapshot"):
                detail = f"（close={result.get('close')}, bid={result.get('bid')}, ask={result.get('ask')}）"
            elif key == "stock_positions":
                detail = f"（{result.get('count')} 筆）"
            lines.append(f"  ✅ {label} {detail}")
        else:
            lines.append(f"  ❌ {label}：{result.get('error', 'unknown')}")

    usage = report.get("usage") or {}
    if usage and "error" not in usage:
        lines.append("")
        lines.append(
            f"流量：connections={usage.get('connections')}，"
            f"used={usage.get('bytes')} bytes，remaining={usage.get('remaining_bytes')} bytes"
        )

    lines.append("")
    stock_ok = bool((checks.get("stock_kbars") or {}).get("ok"))
    futures_ok = bool((checks.get("futures_kbars") or {}).get("ok"))
    if stock_ok and futures_ok:
        lines.append("結論：個股與期貨歷史資料都可讀；可以先做真實期貨回測。")
    elif stock_ok:
        lines.append("結論：個股資料可讀、期貨資料不可讀；先做個股 proxy 回測 / paper。")
    else:
        lines.append("結論：資料讀取失敗；請確認 API 權限與 .env 是否正確。")
    return "\n".join(lines)
