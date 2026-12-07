#!/usr/bin/env python3
"""產生「台指期 vs 富台指」三層圖（正規化走勢 + log價差進出場 + Z-score）。

輸出：reports/sgx/txf_vs_twn_spread.html（可每日重跑更新）

用法：python scripts/chart_spread.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.sgx_twn import load_twn_daily  # noqa: E402


def main() -> int:
    # 六年資料（2021-2023 ext + 2024-2026 current）
    txf = pd.concat([
        pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ])
    txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    twn = pd.concat([
        pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ])
    twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]

    try:
        fx = pd.read_csv("data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True).squeeze()
        fx = fx.iloc[:, 0] if fx.ndim == 2 else fx
        fx.index = fx.index.tz_localize(None).normalize()
    except Exception:
        fx = yf.Ticker("TWD=X").history(period="max")["Close"]
        fx.index = fx.index.tz_localize(None).normalize()
    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    # 排除換月日（TWN 接縫）
    fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
    roll_days = set(pd.Timestamp(d).normalize() for d in fm.index[fm != fm.shift(1)])
    both = both.drop(both.index[both.index.normalize().isin(roll_days)])

    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values

    # 正規化走勢（換台幣：TWN × 匯率）
    twn_twd = both.twn * fx_hist
    txf_n = both.txf / both.txf.iloc[0]
    twn_n = twn_twd / twn_twd.iloc[0]
    # 價差：w=0.25 加權（s = ln(TXF) − ln(TWN) − 0.25×ln(FX)）
    W_COEF = 0.25
    spread = pd.Series(np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist), index=both.index)
    roll_mean = spread.rolling(10).mean().shift(1)
    roll_std = spread.rolling(10).std().shift(1)
    z = (spread - roll_mean) / roll_std

    STOP_PCT = 0.03
    markers = []
    holding_dates = set()
    state = 0
    entry_spread = None
    for t in range(len(spread)):
        zt = z.iloc[t]
        if np.isnan(zt):
            continue
        d = spread.index[t].strftime("%Y-%m-%d")
        if state == 0:
            if zt < -2:
                state = 1; entry_spread = spread.iloc[t]
                markers.append({"time": d, "position": "belowBar", "color": "#22C55E", "shape": "arrowUp", "text": "做多"})
            elif zt > 2:
                state = -1; entry_spread = spread.iloc[t]
                markers.append({"time": d, "position": "aboveBar", "color": "#EF4444", "shape": "arrowDown", "text": "做空"})
        elif state == 1:
            if zt >= -0.5:
                state = 0
                markers.append({"time": d, "position": "aboveBar", "color": "#94A3B8", "shape": "circle", "text": "平倉"})
            elif (spread.iloc[t] - entry_spread) < -STOP_PCT:
                state = 0
                markers.append({"time": d, "position": "aboveBar", "color": "#EF4444", "shape": "circle", "text": "停損"})
        elif state == -1:
            if zt <= 0.5:
                state = 0
                markers.append({"time": d, "position": "belowBar", "color": "#94A3B8", "shape": "circle", "text": "平倉"})
            elif (entry_spread - spread.iloc[t]) < -STOP_PCT:
                state = 0
                markers.append({"time": d, "position": "belowBar", "color": "#EF4444", "shape": "circle", "text": "停損"})
        if state != 0:
            holding_dates.add(d)

    def to_series(s):
        return [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), 4)} for d, v in s.items()]

    txf_series = to_series(txf_n)
    twn_series = to_series(twn_n)
    spread_series = to_series(spread)
    mean_series = [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), 4)} for d, v in roll_mean.items() if not np.isnan(v)]
    z_series = [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), 3)} for d, v in z.items() if not np.isnan(v)]

    html = '''<!DOCTYPE html><html><head><meta charset="utf-8"><title>台指期 vs 富台指 價差 + 進出場</title>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>body{font-family:'Inter',-apple-system,sans-serif;margin:0;background:#020617;color:#F8FAFC}#hdr{padding:10px 16px;font-size:14px;border-bottom:1px solid #334155}</style></head><body>
<div id="hdr">台指期 vs 富台指（換台幣）｜上：正規化走勢｜中：log價差+10日均+進出場｜下：Z-score｜每 60 秒更新今日資料（不跳動）</div>
<div style="padding:8px 16px;font-size:12px;color:#FACC15;border-bottom:1px solid #334155;line-height:1.7;background:#0E1223">
⚠️ 本圖為「6 年日線參考」，實作注意：<br>
① 實作應為「分鐘級監測及交易」（本圖是日線回測，非實作頻率）<br>
② 實盤應注意「進出場訊號窗口（平均）時間」：回測中位數持倉 ~20 小時、22% 短於 1 小時<br>
③ 自動交易程式應配合「實盤建倉所需時間」＋「訊號窗口期」調整（趕不上窗口則提早排隊／限價單預掛）<br>
④ 實盤可「依買入價 ENTRY_Z 錨定後採固定價差出場」，或「淺／深進場採不同價差出場」，以實盤較優者為策略
</div>
<div id="c1" style="width:100%;height:42vh"></div>
<div id="c2" style="width:100%;height:28vh"></div>
<div id="c3" style="width:100%;height:25vh"></div>
<script>
const TXF=__TXF__, TWN=__TWN__, SPREAD=__SPREAD__, MEAN=__MEAN__, MARKERS=__MARKERS__, Z=__Z__, HOLDING=new Set(__HOLDING__);
const opts={layout:{background:{color:'#020617'},textColor:'#F8FAFC'},grid:{vertLines:{color:'#1E293B'},horzLines:{color:'#1E293B'}},timeScale:{borderColor:'#334155',rightOffset:2},rightPriceScale:{borderColor:'#334155',minimumWidth:86}};
const c1=LightweightCharts.createChart(document.getElementById('c1'),opts);
c1.addLineSeries({color:'#38BDF8',lineWidth:2}).setData(TXF);
c1.addLineSeries({color:'#F59E0B',lineWidth:2}).setData(TWN);
const c2=LightweightCharts.createChart(document.getElementById('c2'),opts);
const s=c2.addHistogramSeries({}); s.setData(SPREAD.map(x=>({time:x.time,value:x.value,color:HOLDING.has(x.time)?'rgba(255,235,59,0.35)':(x.value>=0?'rgba(56,189,248,0.30)':'rgba(148,163,184,0.30)')})));
const m=c2.addLineSeries({color:'#94A3B8',lineWidth:1,lineStyle:2,priceLineVisible:false}); m.setData(MEAN);
s.setMarkers(MARKERS);
const c3=LightweightCharts.createChart(document.getElementById('c3'),opts);
const zs=c3.addLineSeries({color:'#22D3EE',lineWidth:1}); zs.setData(Z);
zs.createPriceLine({price:2,color:'#EF4444',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'+2'});
zs.createPriceLine({price:-2,color:'#EF4444',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'-2'});
zs.createPriceLine({price:0.5,color:'#22C55E',lineWidth:1,lineStyle:1,axisLabelVisible:false,title:'+0.5'});
zs.createPriceLine({price:-0.5,color:'#22C55E',lineWidth:1,lineStyle:1,axisLabelVisible:false,title:'-0.5'});
// 時間軸同步：3 個面板「按時間(日期)」同步（Z 因滾動暖機少 10 根，用邏輯索引會錯位約 2 週）
const charts=[c1,c2,c3];
let syncing=false;
charts.forEach((ch,i)=>{
  ch.timeScale().subscribeVisibleTimeRangeChange((range)=>{
    if(syncing||!range) return;
    syncing=true;
    charts.forEach((other,j)=>{ if(j!==i) other.timeScale().setVisibleRange(range); });
    syncing=false;
  });
});
charts.forEach(ch=>ch.timeScale().fitContent());

// 即時更新：每 60 秒抓 signal.json，只更新「今日」的價差 + Z（不整頁重載、不跳動）
setInterval(async () => {
  try {
    const r = await fetch("spread_signal.json", {cache:"no-store"});
    const sig = await r.json();
    const t = (sig.ts||"").slice(0,10);
    if (!t) return;
    if (sig.spread != null) {
      const col = (sig.position && sig.position !== "flat")
        ? "rgba(255,235,59,0.35)"
        : (sig.spread >= 0 ? "rgba(66,165,245,0.30)" : "rgba(158,158,158,0.30)");
      s.update({time:t, value:sig.spread, color:col});
    }
    if (sig.z != null) zs.update({time:t, value:sig.z});
  } catch(e) {}
}, 60000);
</script></body></html>'''
    html = (html.replace("__TXF__", json.dumps(txf_series))
                .replace("__TWN__", json.dumps(twn_series))
                .replace("__SPREAD__", json.dumps(spread_series))
                .replace("__MEAN__", json.dumps(mean_series))
                .replace("__MARKERS__", json.dumps(markers))
                .replace("__Z__", json.dumps(z_series))
                .replace("__HOLDING__", json.dumps(sorted(holding_dates))))
    out = Path("reports/sgx/txf_vs_twn_spread.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已產生 {out}（{len(spread_series)} 日、{len(markers)} 個進出場標記）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
