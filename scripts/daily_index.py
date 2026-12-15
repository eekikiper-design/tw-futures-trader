#!/usr/bin/env python3
"""日報索引產生器：把 reports/daily/YYYY/MM/ 的日報 + 複核，彙整成日曆總覽。

產出（在 reports/daily/ 下）：
  - index.json   機器可讀索引（子代理/腳本用）
  - index.html   日曆介面（人用，內嵌資料，file:// 或 http:// 都能開）

用法：python scripts/daily_index.py
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "reports" / "daily"

STATUS_EMOJI = {"pass": "🟢", "warn": "🟡", "fail": "🔴", "skip": "⚪"}


def extract_summary(md_text: str) -> str:
    """抓 .md 的 §0 一句話摘要（🟢/🟡/🔴 開頭那一行）。"""
    for line in md_text.splitlines():
        if re.match(r"^[🟢🟡🔴]", line.strip()):
            return line.strip()
    return ""


def scan_reports() -> dict:
    """掃 reports/daily/YYYY/MM/ 下的 .md 與 .review.json，回傳 {date: {...}}。"""
    index: dict = {}
    for md_path in sorted(DAILY.glob("*/*/*.md")):
        date = md_path.stem
        status = "skip"
        review_path = md_path.with_suffix(".review.json")
        if review_path.exists():
            try:
                status = json.loads(review_path.read_text(encoding="utf-8")).get("status", "skip")
            except Exception:
                pass
        summary = ""
        try:
            summary = extract_summary(md_path.read_text(encoding="utf-8"))
        except Exception:
            pass
        # 相對路徑（從 reports/daily 起算，供 HTML 連結）
        rel_md = md_path.relative_to(DAILY).as_posix()
        rel_review = review_path.relative_to(DAILY).as_posix() if review_path.exists() else ""
        index[date] = {
            "date": date, "status": status, "summary": summary,
            "md": rel_md, "review": rel_review,
        }
    return index


HTML_TEMPLATE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>價差 Paper 日報</title>
<style>
:root{--bg:#020617;--fg:#f8fafc;--muted:#94a3b8;--border:#334155;--cell:#0f172a;--hover:#1e293b}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--fg)}
header{padding:16px 20px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:16px}
header h1{font-size:18px;margin:0;font-weight:600}
#nav{margin-left:auto;display:flex;align-items:center;gap:12px}
#nav button{background:var(--cell);color:var(--fg);border:1px solid var(--border);border-radius:6px;padding:4px 12px;cursor:pointer;font-size:16px}
#nav button:hover{background:var(--hover)}
#title{min-width:120px;text-align:center;font-weight:600}
#updated{color:var(--muted);font-size:12px}
main{padding:12px 20px;max-width:1000px;margin:0 auto}
.grid{display:grid;grid-template-columns:repeat(7,1fr);gap:6px}
.dow{color:var(--muted);font-size:12px;text-align:center;padding:4px 0}
.cell{background:var(--cell);border:1px solid var(--border);border-radius:8px;min-height:74px;padding:6px;cursor:default;display:flex;flex-direction:column;gap:2px}
.cell.blank{background:transparent;border:none;cursor:default}
.cell.has{cursor:pointer}.cell.has:hover{background:var(--hover)}
.cell .d{font-size:13px;color:var(--muted)}
.cell .z{font-size:12px;color:#22d3ee}
.cell .s{font-size:11px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#detail{margin-top:16px;background:var(--cell);border:1px solid var(--border);border-radius:8px;padding:14px;display:none}
#detail .h{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
#detail .sum{font-size:15px;line-height:1.6}
#detail a{color:#38bdf8;text-decoration:none;margin-right:12px}
.legend{display:flex;gap:14px;margin:10px 0;color:var(--muted);font-size:12px}
</style></head><body>
<header><h1>📊 價差 Paper 日報</h1>
<span id="updated">更新於 __GENERATED__</span>
<div id="nav"><button onclick="shift(-1)">◀</button><span id="title"></span><button onclick="shift(1)">▶</button></div></header>
<main>
<div class="legend"><span>🟢 pass</span><span>🟡 warn</span><span>🔴 fail</span><span>⚪ 無複核</span><span style="color:#64748b">— 無日報</span></div>
<div class="grid" id="dow"></div>
<div class="grid" id="grid"></div>
<div id="detail"></div>
</main>
<script>
const INDEX = __INDEX__;
const DOW = ["日","一","二","三","四","五","六"];
let cur = new Date();
// 有資料的最後一天當預設月份
const keys = Object.keys(INDEX);
if (keys.length) { const last = keys.sort().pop(); cur = new Date(last+"T00:00:00"); }
document.getElementById("dow").innerHTML = DOW.map(d=>'<div class="dow">'+d+'</div>').join("");

function shift(d){ cur = new Date(cur.getFullYear(), cur.getMonth()+d, 1); render(); }
function render(){
  const y=cur.getFullYear(), m=cur.getMonth();
  document.getElementById("title").textContent = y+" 年 "+(m+1)+" 月";
  const first = new Date(y,m,1).getDay();
  const days = new Date(y,m+1,0).getDate();
  let html="";
  for(let i=0;i<first;i++) html+='<div class="cell blank"></div>';
  for(let d=1;d<=days;d++){
    const key = y+"-"+String(m+1).padStart(2,"0")+"-"+String(d).padStart(2,"0");
    const it = INDEX[key];
    if(it){
      const z = (it.summary.match(/Z=([+-]?[0-9.]+)/)||[])[1];
      html+='<div class="cell has" data-date="'+key+'"><span class="d">'+d+'</span>'+
        '<span class="z">'+(z?'Z='+z:'')+'</span><span class="s">'+(it.summary||'')+'</span></div>';
    } else {
      html+='<div class="cell"><span class="d">'+d+'</span></div>';
    }
  }
  document.getElementById("grid").innerHTML = html;
  document.getElementById("detail").style.display="none";
}
function show(key){
  const it = INDEX[key];
  const el = document.getElementById("detail");
  const emoji = {pass:"🟢",warn:"🟡",fail:"🔴",skip:"⚪"}[it.status]||"⚪";
  el.innerHTML = '<div class="h"><b>'+key+'　'+emoji+' '+it.status+'</b>'+
    '<span><a href="'+it.md+'" target="_blank">日報</a>'+
    (it.review?'<a href="'+it.review+'" target="_blank">複核</a>':'')+'</span></div>'+
    '<div class="sum">'+(it.summary||'（無摘要）')+'</div>';
  el.style.display="block";
}
document.getElementById("grid").addEventListener("click", function(e){
  const c = e.target.closest(".cell.has");
  if(c) show(c.getAttribute("data-date"));
});
render();
</script>
</body></html>
"""


def main() -> int:
    index = scan_reports()
    DAILY.mkdir(parents=True, exist_ok=True)

    # 機器可讀索引
    (DAILY / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    # 日曆介面（內嵌資料 + 產生時間）
    html = HTML_TEMPLATE.replace("__INDEX__", json.dumps(index, ensure_ascii=False))
    html = html.replace("__GENERATED__", datetime.now().strftime("%Y-%m-%d %H:%M"))
    (DAILY / "index.html").write_text(html, encoding="utf-8")

    print(f"已產生索引：{len(index)} 天 → reports/daily/index.json + index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
