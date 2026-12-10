#!/usr/bin/env python3
"""看盤工具：用 TradingView lightweight-charts 產生互動式 K線圖（可重複使用）。

用法：
  python scripts/chart_tool.py --symbol 2377 --start 2026-09-01 --end 2026-11-13 --vcp --ma
  python scripts/chart_tool.py --symbol 2330 --vcp   # 預設近 120 日

輸出：reports/chart_{symbol}.html（瀏覽器打開，支援縮放/平移/滑鼠看價）
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def load_ohlcv(sym: str) -> pd.DataFrame:
    df = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")
    return df[df.close > 0]


def vcp_setup(close, high, low, vol, bk=1.2):
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < 0.12)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * 0.8
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * bk)
    return trend & contraction & dry & breakout


def detect_fvg(high, low):
    """ICT FVG：回傳 (bull, bear)，每個 = (index, top, bottom) 缺口區。"""
    bull, bear = [], []
    for i in range(2, len(high)):
        if low[i] > high[i - 2]:      # 看漲：第3根低 > 第1根高
            bull.append((i, float(low[i]), float(high[i - 2])))
        elif high[i] < low[i - 2]:    # 看跌：第3根高 < 第1根低
            bear.append((i, float(low[i - 2]), float(high[i])))
    return bull, bear


def vcp_trades(full: pd.DataFrame):
    """回傳 (訊號日, 進場日, 進場價, 出場日, 出場價, 原因) 清單。"""
    sig = vcp_setup(full.close, full.high, full.low, full.volume)
    o, _h, l, c = full.open.values, full.high.values, full.low.values, full.close.values
    idx = full.index
    n = len(full)
    trades = []
    for d in range(n - 2):
        if not sig.iloc[d] or not np.isfinite(o[d + 1]) or o[d + 1] <= 0:
            continue
        entry = o[d + 1]; stop = entry * 0.95
        exit_i = None; reason = ""
        for j in range(d + 1, min(d + 1 + 180, n)):
            if l[j] <= stop:
                exit_i = j; reason = "止損"; break
        if exit_i is None:
            exit_i = min(d + 180, n - 1); reason = "時間出場"
        trades.append((idx[d], idx[d + 1], entry, idx[exit_i], c[exit_i], reason))
    return trades


def build(sym, start, end, with_vcp, with_ma, with_fvg):
    df = load_ohlcv(sym)
    if start:
        df = df[df.index >= start]
    if end:
        df = df[df.index <= end]
    if not start and not end:
        df = df.tail(120)
    markers = []
    if with_fvg:
        bull, bear = detect_fvg(df.high.values, df.low.values)
        for i, top, bottom in bull:
            t = df.index[i].strftime("%Y-%m-%d")
            markers.append({"time": t, "position": "belowBar", "color": "#26a69a",
                            "shape": "square", "text": f"FVG+ {bottom:.0f}-{top:.0f}"})
        for i, top, bottom in bear:
            t = df.index[i].strftime("%Y-%m-%d")
            markers.append({"time": t, "position": "aboveBar", "color": "#ef5350",
                            "shape": "square", "text": f"FVG- {bottom:.0f}-{top:.0f}"})
    if with_vcp:
        full = load_ohlcv(sym)
        trades = vcp_trades(full)
        lo = df.index.min(); hi = df.index.max()
        for sig_d, ent_d, ent_px, ext_d, ext_px, reason in trades:
            if lo <= sig_d <= hi:
                markers.append({"time": sig_d.strftime("%Y-%m-%d"), "position": "belowBar",
                                "color": "#ffcc00", "shape": "arrowUp", "text": "訊號"})
            if lo <= ent_d <= hi:
                markers.append({"time": ent_d.strftime("%Y-%m-%d"), "position": "belowBar",
                                "color": "#00ff88", "shape": "circle", "text": f"進場{ent_px:.0f}"})
            if lo <= ext_d <= hi:
                markers.append({"time": ext_d.strftime("%Y-%m-%d"), "position": "aboveBar",
                                "color": "#ff5555", "shape": "arrowDown", "text": f"{reason}{ext_px:.0f}"})
    candles = [{"time": d.strftime("%Y-%m-%d"), "open": r.open, "high": r.high, "low": r.low, "close": r.close}
               for d, r in df.iterrows()]
    volume = [{"time": d.strftime("%Y-%m-%d"), "value": int(r.volume),
               "color": "#2e7d32" if r.close >= r.open else "#c62828"} for d, r in df.iterrows()]
    ma_data = {}
    if with_ma:
        for w in (5, 10, 20, 60):
            ma = df.close.rolling(w).mean().dropna()
            ma_data[f"ma{w}"] = [{"time": d.strftime("%Y-%m-%d"), "value": float(v)} for d, v in ma.items()]
        # 布林通道（20日，2倍標準差）
        mid = df.close.rolling(20).mean()
        sd = df.close.rolling(20).std()
        for key, series in [("bb_up", mid + 2 * sd), ("bb_mid", mid), ("bb_low", mid - 2 * sd)]:
            s = series.dropna()
            ma_data[key] = [{"time": d.strftime("%Y-%m-%d"), "value": float(v)} for d, v in s.items()]
    return candles, volume, markers, ma_data, df


HTML = r'''<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>看盤 {{sym}}</title>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<style>body{font-family:sans-serif;margin:0;background:#131722;color:#d1d4dc}#hdr{padding:10px 16px;font-size:15px;border-bottom:1px solid #2a2e39}</style></head>
<body>
<div id="hdr">{{sym}} ｜ {{start}} ~ {{end}} ｜ 滑鼠滾輪縮放、拖曳平移、hover 看價</div>
<div id="chart" style="width:100%;height:calc(100vh - 42px)"></div>
<script>
const CANDLES = {{candles}};
const VOLUME = {{volume}};
const MARKERS = {{markers}};
const MA = {{ma}};
if (typeof LightweightCharts === 'undefined') {
  document.getElementById('chart').innerHTML = '<p style="color:red;padding:20px">圖表庫載入失敗（請確認網路可連到 cdn.jsdelivr.net）</p>';
} else {
const chart = LightweightCharts.createChart(document.getElementById('chart'), {
  layout: { background: { color: '#131722' }, textColor: '#d1d4dc' },
  grid: { vertLines: { color: '#1e222d' }, horzLines: { color: '#1e222d' } },
  crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
  rightPriceScale: { borderColor: '#2a2e39' },
  timeScale: { borderColor: '#2a2e39' }
});
const candle = chart.addCandlestickSeries({ upColor: '#26a69a', downColor: '#ef5350', borderVisible: false, wickUpColor: '#26a69a', wickDownColor: '#ef5350' });
candle.setData(CANDLES);
if (MARKERS.length) candle.setMarkers(MARKERS);
const vol = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol' });
chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
vol.setData(VOLUME);
const MA_STYLE = {
  ma5:   { color: '#e91e63', width: 1 },
  ma10:  { color: '#ff9800', width: 1 },
  ma20:  { color: '#42a5f5', width: 1 },
  ma60:  { color: '#9c27b0', width: 1 },
  bb_up:  { color: '#546e7a', width: 1, dashed: true },
  bb_mid: { color: '#b0bec5', width: 1, dashed: true },
  bb_low: { color: '#546e7a', width: 1, dashed: true }
};
for (const [k, data] of Object.entries(MA)) {
  const st = MA_STYLE[k] || { color: '#888', width: 1 };
  const line = chart.addLineSeries({ color: st.color, lineWidth: st.width, priceScaleId: 'right' });
  if (st.dashed) line.applyOptions({ lineStyle: LightweightCharts.LineStyle.Dashed });
  line.setData(data);
}
chart.timeScale().fitContent();
}
</script></body></html>'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--vcp", action="store_true", help="標記 VCP 訊號")
    ap.add_argument("--ma", action="store_true", help="畫 MA/布林通道")
    ap.add_argument("--fvg", action="store_true", help="標記 ICT FVG 缺口")
    args = ap.parse_args()
    candles, volume, markers, ma_data, df = build(args.symbol, args.start, args.end, args.vcp, args.ma, args.fvg)
    html = HTML.replace("{{sym}}", args.symbol).replace("{{start}}", str(df.index[0].date())).replace("{{end}}", str(df.index[-1].date()))
    html = html.replace("{{candles}}", json.dumps(candles)).replace("{{volume}}", json.dumps(volume))
    html = html.replace("{{markers}}", json.dumps(markers)).replace("{{ma}}", json.dumps(ma_data))
    out = Path(f"reports/chart_{args.symbol}.html")
    out.write_text(html, encoding="utf-8")
    print(f"已產生：{out}（{len(candles)} 根 K線，VCP 訊號 {len(markers)} 個）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
