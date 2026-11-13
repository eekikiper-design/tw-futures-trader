"""日報產生器（P1）。

從 journal 讀取：
- 當日 runs / trades / equity
- 最新資料品質
輸出 Markdown 檔案，並寫入 reports 表。
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .constants import TAIPEI
from .storage import TradeJournal


def _fmt_money(value: Any) -> str:
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_pct(value: Any) -> str:
    try:
        return f"{float(value):.1%}"
    except (TypeError, ValueError):
        return "—"


def _table(headers: List[str], rows: List[List[Any]]) -> str:
    if not rows:
        return "_無資料_\n"
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines) + "\n"


def generate_daily_report(
    journal_path: str | Path = "data/journal.sqlite",
    report_date: Optional[str] = None,
    output_dir: str | Path = "reports/daily",
) -> Dict[str, Any]:
    report_date = report_date or datetime.now(tz=TAIPEI).date().isoformat()
    journal_path = Path(journal_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(journal_path))
    conn.row_factory = sqlite3.Row
    try:
        runs = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM runs WHERE started_at LIKE ? ORDER BY started_at ASC",
                (f"{report_date}%",),
            )
        ]
        trades = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM trades WHERE entry_ts LIKE ? ORDER BY entry_ts ASC",
                (f"{report_date}%",),
            )
        ]
        run_ids = [run["run_id"] for run in runs]
        equities: Dict[str, float] = {}
        for run_id in run_ids:
            row = conn.execute(
                "SELECT equity FROM equity WHERE run_id = ? ORDER BY ts DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            if row is not None:
                equities[run_id] = row["equity"]
        quality = [
            dict(row)
            for row in conn.execute(
                """SELECT q.* FROM data_quality q
                   JOIN (SELECT symbol, MAX(id) AS max_id FROM data_quality GROUP BY symbol) x
                     ON q.id = x.max_id
                   ORDER BY q.symbol"""
            )
        ]
        reports = [dict(row) for row in conn.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 10")]
    finally:
        conn.close()

    pnls = [float(trade.get("pnl") or 0.0) for trade in trades]
    wins = [pnl for pnl in pnls if pnl > 0]
    net = sum(pnls)
    summary = (
        f"{report_date}：{len(trades)} 筆交易，"
        f"淨損益 {_fmt_money(net)}，勝率 {_fmt_pct(len(wins) / len(trades) if trades else 0.0)}"
    )

    lines = [f"# 交易日報 {report_date}", "", "## 摘要", "", f"- {summary}"]
    if runs:
        lines.append(f"- 執行次數：{len(runs)}")
        lines.append(f"- 期末權益合計：{_fmt_money(sum(equities.values()))}")
    lines.append("")

    lines.append("## 執行紀錄")
    lines.append("")
    run_rows = []
    for run in runs:
        run_trades = [trade for trade in trades if trade.get("run_id") == run["run_id"]]
        run_pnl = sum(float(trade.get("pnl") or 0.0) for trade in run_trades)
        run_rows.append(
            [
                run["run_id"],
                run.get("mode") or "—",
                len(run_trades),
                _fmt_money(run_pnl),
                _fmt_money(equities.get(run["run_id"])),
            ]
        )
    lines.append(_table(["run_id", "模式", "交易數", "淨損益", "期末權益"], run_rows))
    lines.append("")

    lines.append("## 交易明細")
    lines.append("")
    trade_rows = []
    for trade in trades:
        trade_rows.append(
            [
                trade.get("symbol") or "—",
                trade.get("side") or "—",
                trade.get("qty"),
                trade.get("entry_ts") or "—",
                _fmt_money(trade.get("entry_price")),
                trade.get("exit_ts") or "—",
                _fmt_money(trade.get("exit_price")),
                _fmt_money(trade.get("pnl")),
                trade.get("exit_reason") or "—",
            ]
        )
    lines.append(
        _table(
            ["標的", "方向", "口數", "進場", "進場價", "出場", "出場價", "淨損益", "原因"],
            trade_rows,
        )
    )
    lines.append("")

    lines.append("## 資料品質")
    lines.append("")
    quality_rows = []
    for row in quality:
        quality_rows.append(
            [
                row.get("symbol"),
                f"{float(row.get('score') or 0):.1f}",
                row.get("rows"),
                row.get("missing_bars"),
                row.get("duplicates"),
                row.get("gaps"),
                row.get("last_ts") or "—",
            ]
        )
    lines.append(_table(["標的", "分數", "筆數", "缺 bar", "重複", "斷層", "最後時間"], quality_rows))
    lines.append("")

    lines.append("## 備註")
    lines.append("")
    lines.append("- 本報告由 `python -m tw_futures report` 自動產生，內容來自 SQLite journal。")
    lines.append("- 交易明細只包含當日進場的交易；跨日持倉請看 equity/positions。")
    lines.append("- 資料品質分數為 heuristic，缺 bar 可能包含無成交分鐘，需搭配交易日誌判讀。")

    content = "\n".join(lines).rstrip() + "\n"
    output_path = output_dir / f"{report_date}.md"
    output_path.write_text(content, encoding="utf-8")

    journal = TradeJournal(journal_path)
    try:
        report_id = journal.log_report(report_date, "daily", f"交易日報 {report_date}", summary, content)
    finally:
        journal.close()

    return {
        "report_date": report_date,
        "path": str(output_path),
        "report_id": report_id,
        "summary": summary,
        "runs": len(runs),
        "trades": len(trades),
        "net_pnl": net,
        "content": content,
    }
