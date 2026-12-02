#!/usr/bin/env python3
"""5 分鐘級即時監控畫面：台指期 vs 富台指 價差 + Paper 資訊。

輸出：reports/sgx/txf_vs_twn_live.html
資料：歷史 2 週（5 分鐘）+ 即時 signal.json（每 1 分鐘 JS 更新）+ paper 記錄
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

W_COEF = 0.25
STOP_PCT = 0.03      # -3% 安全網
COST = 0.0003        # 來回 0.03% 成本
WEEKS = 2            # 顯示 2 週

BASE = Path("/Users/shiuclaire/Documents/deepseek-harness/default-workspace/tw-futures-trader")


def load_baseline():
    """六年日級 baseline（w=0.25，排除凌晨盤+換月日）。"""
    d = BASE
    txf = pd.concat([
        pd.read_csv(d / "data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv(d / "data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ]); txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    twn = pd.concat([
        pd.read_csv(d / "data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv(d / "data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ]); twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]
    txf_d = txf.resample("D").last().dropna(); twn_d = twn.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    fm = pd.read_csv(d / "data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
    roll = set(pd.Timestamp(x).normalize() for x in fm.index[fm != fm.shift(1)])
    both = both.drop(both.index[both.index.normalize().isin(roll)])
    fx = yf.Ticker("TWD=X").history(start="2023-06-01", timeout=15)["Close"]
    fx.index = fx.index.tz_localize(None).normalize()
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist)
    return float(pd.Series(spread).rolling(10).mean().iloc[-1]), float(pd.Series(spread).rolling(10).std().iloc[-1])


def load_5min(mean, std):
    """載入 5 分鐘價差 + Z（近 2 週）。"""
    d = BASE
    txf = pd.concat([
        pd.read_csv(d / "data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv(d / "data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ]); txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    twn = pd.concat([
        pd.read_csv(d / "data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv(d / "data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ]); twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]
    txf5 = txf.resample("5min").last().dropna()
    twn5 = twn.resample("5min").last().dropna()
    both = pd.concat([txf5, twn5], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    # 近 2 週
    both = both[both.index >= both.index[-1] - pd.Timedelta(weeks=WEEKS)]
    fx = yf.Ticker("TWD=X").history(start="2023-06-01", timeout=15)["Close"]
    fx.index = fx.index.tz_localize(None).normalize()
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist)
    z = (spread - mean) / std
    return both, spread, z


def load_paper():
    """讀 paper 狀態。"""
    d = BASE
    def j(p):
        if (d / p).exists():
            try:
                return json.loads((d / p).read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}
    pos = j("data/sgx/position.json")
    sig = j("reports/sgx/spread_signal.json")
    summ = j("reports/paper/paper_summary.json")
    trades = []
    tp = d / "reports/paper/paper_trades.csv"
    if tp.exists():
        with open(tp, encoding="utf-8") as f:
            trades = list(csv.DictReader(f))
    return pos, sig, summ, trades


def main() -> int:
    mean, std = load_baseline()
    both, spread, z = load_5min(mean, std)
    pos, sig, summ, trades = load_paper()

    # 序列轉 lightweight-charts 格式（時間用分鐘級字串）
    def ts(t):
        return t.strftime("%Y-%m-%d %H:%M")

    txf_series = [{"time": ts(t), "value": round(float(both.txf[t]), 1)} for t in both.index]
    twn_series = [{"time": ts(t), "value": round(float(both.twn[t]), 1)} for t in both.index]
    spread_series = [{"time": ts(t), "value": round(float(spread[i]), 5)} for i, t in enumerate(both.index)]
    z_series = [{"time": ts(t), "value": round(float(z[i]), 3)} for i, t in enumerate(both.index)]

    # 進出場箭頭（from paper_trades.csv，時間對齊到 5 分鐘）
    markers = []
    for tr in trades:
        try:
            e = datetime.fromisoformat(tr["entry_ts"]).strftime("%Y-%m-%d %H:%M")
            x = datetime.fromisoformat(tr["exit_ts"]).strftime("%Y-%m-%d %H:%M")
        except Exception:
            continue
        d_ = tr["dir"]
        markers.append({"time": e, "position": "belowBar" if d_ == "long" else "aboveBar",
                        "color": "#22C55E" if d_ == "long" else "#EF4444",
                        "shape": "arrowUp" if d_ == "long" else "arrowDown", "text": "做多" if d_ == "long" else "做空"})
        markers.append({"time": x, "position": "aboveBar" if d_ == "long" else "belowBar",
                        "color": "#94A3B8", "shape": "circle", "text": "平倉"})

    # 停損價差線（若有持倉）
    stop_spread = None
    if pos.get("state") != "flat" and pos.get("entry", {}).get("spread") is not None:
        es = float(pos["entry"]["spread"])
        stop_spread = round(es - STOP_PCT if pos["state"] == "long" else es + STOP_PCT, 5)

    # 狀態列初始值（淨浮盈/距停損/累計）
    direction = pos.get("state", "flat")
    entry_ts = (pos.get("entry", {}).get("ts", "") or "")[:16]
    entry_spread = pos.get("entry", {}).get("spread")
    cur_spread = sig.get("spread")
    cur_z = sig.get("z")
    pnl_pct = None
    stop_dist = None
    if direction != "flat" and entry_spread is not None and cur_spread is not None:
        es = float(entry_spread); cs = float(cur_spread)
        raw = (cs - es) if direction == "long" else (es - cs)
        pnl_pct = raw - COST
        stop_price = es - STOP_PCT if direction == "long" else es + STOP_PCT
        stop_dist = (cs - stop_price) / es if direction == "long" else (stop_price - cs) / es
    n_trades = summ.get("trades", 0)
    win_rate = summ.get("win_rate")
    cum_pnl = summ.get("cum_pnl", 0.0)

    # 狀態列顯示字串
    pos_init = "🔴做空" if direction == "short" else "🟢做多" if direction == "long" else "⚪空手"
    spread_init = f"{cur_spread:.4f}" if cur_spread is not None else "-"
    z_init = f"{cur_z:+.2f}" if cur_z is not None else "-"
    pnl_init = f"{pnl_pct*100:+.2f}%" if pnl_pct is not None else "-"
    stop_init = f"{stop_dist*100:.1f}%" if stop_dist is not None else "-"
    cum_init = (f"{n_trades} 筆｜勝率 {win_rate*100:.0f}%｜累計 {cum_pnl*100:+.2f}%"
                if win_rate is not None else f"{n_trades} 筆")
    entry_js = json.dumps({"spread": entry_spread, "dir": direction})

    html = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>台指期 vs 富台指 即時監控</title>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
body{{font-family:'Inter',-apple-system,sans-serif;margin:0;background:#020617;color:#F8FAFC}}
#bar{{padding:10px 16px;border-bottom:1px solid #334155;font-size:14px;display:flex;flex-wrap:wrap;gap:20px;background:#0E1223}}
#bar .k{{color:#94A3B8;font-size:12px}} #bar .v{{font-weight:600;font-size:15px;color:#F8FAFC}}
.chart{{width:100%}} #c1{{height:32vh}} #c2{{height:30vh}} #c3{{height:24vh}}
#trades{{padding:10px 16px;border-top:1px solid #334155}}
table{{border-collapse:collapse;width:100%;font-size:12px}}
th,td{{padding:4px 8px;text-align:left;border-bottom:1px solid #1E293B}}
th{{color:#94A3B8;font-weight:600}}
.long{{color:#22C55E}} .short{{color:#EF4444}}
.pos-long{{color:#22C55E}} .pos-short{{color:#EF4444}} .pos-flat{{color:#94A3B8}}
</style></head><body>
<div id="bar">
  <span><span class="k">倉位</span> <span class="v" id="pos">{pos_init}</span></span>
  <span><span class="k">進場</span> <span class="v" id="entry">{entry_ts or "-"}</span></span>
  <span><span class="k">價差</span> <span class="v" id="spread">{spread_init}</span></span>
  <span><span class="k">Z</span> <span class="v" id="z">{z_init}</span></span>
  <span><span class="k">淨浮盈</span> <span class="v" id="pnl">{pnl_init}</span></span>
  <span><span class="k">距停損</span> <span class="v" id="stop">{stop_init}</span></span>
  <span><span class="k">累計</span> <span class="v" id="cum">{cum_init}</span></span>
  <span><span class="k">更新</span> <span class="v" id="upd">-</span></span>
</div>
<div id="c1" class="chart"></div>
<div id="c2" class="chart"></div>
<div id="c3" class="chart"></div>
<div id="trades"><h3 style="margin:4px 0">Paper 交易明細</h3><table id="tbl"></table></div>
<script>
const TXF={json.dumps(txf_series)}, TWN={json.dumps(twn_series)}, SPREAD={json.dumps(spread_series)}, Z={json.dumps(z_series)};
const MARKERS={json.dumps(markers)}, STOP_SPREAD={json.dumps(stop_spread)}, ENTRY={entry_js};
const opts={{layout:{{background:{{color:'#020617'}},textColor:'#F8FAFC'}},grid:{{vertLines:{{color:'#1E293B'}},horzLines:{{color:'#1E293B'}}}},timeScale:{{borderColor:'#334155',rightOffset:2}},rightPriceScale:{{borderColor:'#334155'}}}};
const c1=LightweightCharts.createChart(document.getElementById('c1'),opts);
c1.addLineSeries({{color:'#38BDF8',lineWidth:1}}).setData(TXF);
c1.addLineSeries({{color:'#F59E0B',lineWidth:1}}).setData(TWN);
const c2=LightweightCharts.createChart(document.getElementById('c2'),opts);
const s=c2.addLineSeries({{color:'#A78BFA',lineWidth:1}}); s.setData(SPREAD);
s.setMarkers(MARKERS);
if(STOP_SPREAD!==null){{ s.createPriceLine({{price:STOP_SPREAD,color:'#EF4444',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'停損'}}); }}
const c3=LightweightCharts.createChart(document.getElementById('c3'),opts);
const zs=c3.addLineSeries({{color:'#22D3EE',lineWidth:1}}); zs.setData(Z);
zs.createPriceLine({{price:2,color:'#EF4444',lineWidth:1,lineStyle:2,title:'+2'}});
zs.createPriceLine({{price:-2,color:'#EF4444',lineWidth:1,lineStyle:2,title:'-2'}});
zs.createPriceLine({{price:0.5,color:'#22C55E',lineWidth:1,lineStyle:1,title:'+0.5'}});
zs.createPriceLine({{price:-0.5,color:'#22C55E',lineWidth:1,lineStyle:1,title:'-0.5'}});
// 同步時間軸（按時間）
const charts=[c1,c2,c3]; let syncing=false;
charts.forEach((ch,i)=>{{ ch.timeScale().subscribeVisibleTimeRangeChange((r)=>{{ if(syncing||!r) return; syncing=true; charts.forEach((o,j)=>{{ if(j!==i) o.timeScale().setVisibleRange(r); }}); syncing=false; }}); }});
charts.forEach(ch=>ch.timeScale().fitContent());
// 每 1 分鐘抓 signal.json 更新狀態列 + 今日最新一根
function r5(ts){{ const d=ts.slice(0,10), h=+ts.slice(11,13), m=+ts.slice(14,16); const m5=Math.floor(m/5)*5; return d+" "+String(h).padStart(2,"0")+":"+String(m5).padStart(2,"0"); }}
async function refresh(){{
  try {{
    const r=await fetch("spread_signal.json",{{cache:"no-store"}}); const g=await r.json();
    const raw=(g.ts||"");
    const t=r5(raw);
    const p=document.getElementById("pos");
    p.textContent = g.position==="short"?"🔴做空":g.position==="long"?"🟢做多":"⚪空手";
    p.className = "v "+(g.position==="short"?"pos-short":g.position==="long"?"pos-long":"pos-flat");
    document.getElementById("z").textContent = g.z!=null? (g.z>=0?"+":"")+g.z.toFixed(2) : "-";
    document.getElementById("spread").textContent = g.spread!=null? g.spread.toFixed(4) : "-";
    document.getElementById("upd").textContent = raw? raw.slice(0,16).replace("T"," ") : "-";
    // 淨浮盈 + 距停損（用 ENTRY 進場價差算，扣 0.03% 成本）
    if(g.spread!=null && ENTRY.spread!=null){{
      const raw2 = ENTRY.dir==="long" ? (g.spread-ENTRY.spread) : (ENTRY.spread-g.spread);
      const pnl = raw2 - 0.0003;
      const pe=document.getElementById("pnl");
      pe.textContent = (pnl>=0?"+":"")+(pnl*100).toFixed(2)+"%";
      pe.className = "v "+(pnl>=0?"pos-long":"pos-short");
      const sp = ENTRY.dir==="long" ? ENTRY.spread-0.03 : ENTRY.spread+0.03;
      const dist = ENTRY.dir==="long" ? (g.spread-sp)/ENTRY.spread : (sp-g.spread)/ENTRY.spread;
      const se=document.getElementById("stop");
      se.textContent = (dist*100).toFixed(1)+"%";
      se.className = "v "+(dist>=0.01?"pos-long":"pos-short");
    }}
    // 今日最新一根（對齊 5 分鐘格）
    if(g.spread!=null && raw){{ s.update({{time:t,value:g.spread}}); }}
    if(g.z!=null && raw){{ zs.update({{time:t,value:g.z}}); }}
  }} catch(e){{}}
}}
refresh(); setInterval(refresh,60000);
// Paper 交易明細
const TRADES={json.dumps(trades)};
const tb=document.getElementById("tbl");
tb.innerHTML="<tr><th>進場</th><th>方向</th><th>進場→出場價差</th><th>淨P&L</th></tr>"+
  TRADES.map(x=>`<tr><td>${{x.entry_ts.slice(0,16)}}</td><td class="${{x.dir}}">${{x.dir==="long"?"做多":"做空"}}</td><td>${{x.entry_spread}}→${{x.exit_spread}}</td><td>${{(parseFloat(x.pnl)*100).toFixed(2)}}%</td></tr>`).join("");
</script></body></html>'''

    out = BASE / "reports/sgx/txf_vs_twn_live.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已產生 {out}（{len(spread_series)} 根 5 分鐘、{len(trades)} 筆 paper 交易）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
