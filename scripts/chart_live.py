#!/usr/bin/env python3
"""5 分鐘級即時監控畫面：台指期 vs 富台指 價差 + Paper 資訊。

輸出：reports/sgx/txf_vs_twn_live.html
資料：歷史 2 週（5 分鐘）+ 即時 signal.json（每 1 分鐘 JS 更新）+ paper 記錄
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

W_COEF = 0.25
STOP_PCT = 0.03      # -3% 安全網
COST = 0.0003        # 來回 0.03% 成本
WEEKS = 2            # 顯示 2 週

BASE = Path(__file__).resolve().parents[1]  # repo 根目錄（跨平台，取代寫死的 macOS 路徑）

# 前端 JS 模板（純字串，與資料解耦：資料由 window.DASH_DATA 注入）
JS_TEMPLATE = r'''
(function () {
  "use strict";
  const DATA = window.DASH_DATA;

  // 設計系統 tokens（集中管理）
  const THEME = {
    bg: "#020617", fg: "#F8FAFC", muted: "#94A3B8", border: "#334155", grid: "#1E293B",
    green: "#22C55E", red: "#EF4444", yellow: "#FACC15",
    series: { txf: "#38BDF8", twn: "#F59E0B", spread: "#A78BFA", ma: "#94A3B8", z: "#22D3EE" },
    cost: 0.0003, stopPct: 0.03, refreshMs: 60000,
  };

  // 時區：lightweight-charts 會自行依瀏覽器時區顯示，直接給「真實 UTC epoch」即可。
  // 資料在 Python 端已用 tz_localize("Asia/Taipei").timestamp() 存成 UTC epoch，
  // 這裡不再預先偏移（舊的 +TZ_SHIFT 會跟 lightweight-charts 的本地時區顯示疊加，造成 +8h 時間差）。
  const shiftTime = (t) => t;
  const shiftSeries = (s) => s.map((x) => ({ time: shiftTime(x.time), value: x.value }));
  const shiftMarkers = (ms) => ms.map((x) => ({ ...x, time: shiftTime(x.time) }));

  // 圖表面板：封裝建立邏輯（統一右側價位刻度寬度，讓底部時間軸對齊）
  function createPanel(id, height) {
    const el = document.getElementById(id);
    el.style.height = height;
    return LightweightCharts.createChart(el, {
      layout: { background: { color: THEME.bg }, textColor: THEME.fg },
      grid: { vertLines: { color: THEME.grid }, horzLines: { color: THEME.grid } },
      timeScale: { borderColor: THEME.border, rightOffset: 2, timeVisible: true },
      rightPriceScale: { borderColor: THEME.border, minimumWidth: 86 },
    });
  }

  // 時間軸同步：三窗資料等長，用「邏輯範圍」同步（標準做法，縮放/捲動連動）
  class TimeSync {
    constructor(charts) {
      this.charts = charts;
      this.busy = false;
      charts.forEach((ch, i) =>
        ch.timeScale().subscribeVisibleLogicalRangeChange((r) => this.onChange(r, i)));
      charts.forEach((ch) => ch.timeScale().fitContent());
    }
    onChange(range, from) {
      if (this.busy || !range) return;
      this.busy = true;
      this.charts.forEach((ch, i) => { if (i !== from) ch.timeScale().setVisibleLogicalRange(range); });
      this.busy = false;
    }
  }

  // 狀態列：單一職責（初始 render + 即時 update）
  const StatusBar = {
    el(id) { return document.getElementById(id); },
    render(init) {
      this.el("pos").textContent = init.pos;
      this.el("entry").textContent = init.entry || "-";
      this.el("spread").textContent = init.spread;
      this.el("z").textContent = init.z;
      this.el("pnl").textContent = init.pnl;
      this.el("stop").textContent = init.stop;
      this.el("cum").textContent = init.cum;
    },
    update(sig) {
      const p = this.el("pos");
      p.textContent = sig.position === "short" ? "🔴 做空" : sig.position === "long" ? "🟢 做多" : "⚪ 空手";
      p.className = "v " + (sig.position === "short" ? "pos-short" : sig.position === "long" ? "pos-long" : "pos-flat");
      this.el("z").textContent = sig.z != null ? (sig.z >= 0 ? "+" : "") + sig.z.toFixed(2) : "-";
      this.el("spread").textContent = sig.spread != null ? sig.spread.toFixed(4) : "-";
      this.el("upd").textContent = sig.ts ? sig.ts.slice(0, 16).replace("T", " ") : "-";
      if (sig.spread != null && DATA.entry.spread != null) {
        const raw = DATA.entry.dir === "long" ? sig.spread - DATA.entry.spread : DATA.entry.spread - sig.spread;
        const pnl = raw - THEME.cost;
        const pe = this.el("pnl");
        pe.textContent = (pnl >= 0 ? "+" : "") + (pnl * 100).toFixed(2) + "%";
        pe.className = "v " + (pnl >= 0 ? "pos-long" : "pos-short");
        const sp = DATA.entry.dir === "long" ? DATA.entry.spread - THEME.stopPct : DATA.entry.spread + THEME.stopPct;
        const dist = DATA.entry.dir === "long" ? (sig.spread - sp) / DATA.entry.spread : (sp - sig.spread) / DATA.entry.spread;
        const se = this.el("stop");
        se.textContent = (dist * 100).toFixed(1) + "%";
        se.className = "v " + (dist >= 0.01 ? "pos-long" : "pos-short");
      }
    },
  };

  // 交易明細：單一職責
  const TradeTable = {
    render(trades) {
      const tb = document.getElementById("tbl");
      tb.innerHTML = "<tr><th>進場</th><th>方向</th><th>進場→出場價差</th><th>淨P&L</th></tr>" +
        trades.map((x) =>
          `<tr><td>${x.entry_ts}</td><td class="${x.dir}">${x.dir === "long" ? "做多" : "做空"}</td>` +
          `<td>${x.entry_spread}→${x.exit_spread}</td><td>${(x.pnl >= 0 ? "+" : "") + x.pnl.toFixed(2)}%</td></tr>`
        ).join("");
    },
  };

  // 即時更新：訊號 ts（台北時間字串）→ 牆鐘 epoch（對齊 5 分鐘）
  function r5unix(s) {
    const d = s.slice(0, 10), h = s.slice(11, 13), m = s.slice(14, 16);
    const m5 = String(Math.floor(+m / 5) * 5).padStart(2, "0");
    // 固定交易所時間：把台北時間字串「當成 UTC」→ 牆鐘 epoch（與 Python ts() 一致）
    return Math.floor(Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10), +h, +m5, 0) / 1000);
  }

  // 兩地市場開盤時間（Asia/Taipei，分鐘制；夜盤跨午夜）
  function fmtMin(m) {
    return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  }
  function sessionOf(now, cfg) {
    const m = now.getHours() * 60 + now.getMinutes();
    const day = now.getDay();
    if (day === 0 || day === 6) return "週末休市";
    if (m >= cfg.dayStart && m < cfg.dayEnd) return "日盤中（收 " + fmtMin(cfg.dayEnd) + "）";
    if (m >= cfg.nightStart || m < cfg.nightEnd) return "夜盤中（收 " + fmtMin(cfg.nightEnd) + "）";
    if (m < cfg.dayStart) return "未開盤（日盤 " + fmtMin(cfg.dayStart) + "）";
    return "午休（夜盤 " + fmtMin(cfg.nightStart) + "）";
  }
  const TXF_SESS = { dayStart: 8 * 60 + 45, dayEnd: 13 * 60 + 45, nightStart: 15 * 60, nightEnd: 5 * 60 };
  const TWN_SESS = { dayStart: 8 * 60 + 45, dayEnd: 13 * 60 + 50, nightStart: 14 * 60, nightEnd: 5 * 60 + 15 };
  const Session = {
    update() {
      const now = new Date();
      document.getElementById("txf_sess").textContent = sessionOf(now, TXF_SESS);
      document.getElementById("twn_sess").textContent = sessionOf(now, TWN_SESS);
    },
  };

  // 對沖 P&L 價值標示（富台指 1:2 + 微型富台指 1:18）
  const Value = {
    el(id) { return document.getElementById(id); },
    fmt(n, unit) { return (n >= 0 ? "+" : "") + Math.round(n).toLocaleString() + " " + unit; },
    update(sig) {
      const e = DATA.entry, s = DATA.spec;
      if (e.txf == null || e.twn == null || sig.txf_mid == null || sig.twn_price == null) return;
      const fx = sig.usdtwd || 0;
      const txfPnL = (e.txf - sig.txf_mid) * s.txfMult;
      const twnPnL = (sig.twn_price - e.twn) * s.twnMult * s.twnLots;      // 富台指 1:2（×40）
      const mtwnPnL = (sig.twn_price - e.twn) * s.mtwnMult * s.mtwnLots;   // 微型 1:18（×4）
      const txfStr = this.fmt(txfPnL, "TWD");
      this.el("v_txf").textContent = txfStr;
      this.el("v_txf18").textContent = txfStr;
      this.el("v_net12").textContent = this.fmt(txfPnL + twnPnL * fx, "TWD");
      this.el("v_twn").textContent = this.fmt(twnPnL, "USD");
      this.el("v_net18").textContent = this.fmt(txfPnL + mtwnPnL * fx, "TWD");
      this.el("v_mtwn").textContent = this.fmt(mtwnPnL, "USD");
    },
  };

  // Dashboard 控制器：組合各職責
  function boot() {
    StatusBar.render(DATA.init);
    TradeTable.render(DATA.trades);
    Session.update();
    setInterval(Session.update, 30000);

    const c1 = createPanel("c1", "26vh");
    const txfSeries = c1.addLineSeries({ color: THEME.series.txf, lineWidth: 1 });
    txfSeries.setData(shiftSeries(DATA.txf));
    const twnSeries = c1.addLineSeries({ color: THEME.series.twn, lineWidth: 1 });
    twnSeries.setData(shiftSeries(DATA.twn));

    const c2 = createPanel("c2", "20vh");
    const spread = c2.addLineSeries({ color: THEME.series.spread, lineWidth: 1 });
    spread.setData(shiftSeries(DATA.spread));
    spread.setMarkers(shiftMarkers(DATA.markers));
    const ma = c2.addLineSeries({ color: THEME.series.ma, lineWidth: 1, lineStyle: 2 });
    ma.setData(shiftSeries(DATA.ma));
    // 持倉陰影帶（黃色半透明，標示「持倉/無持倉」期間）
    const holding = c2.addHistogramSeries({
      priceScaleId: "hold", color: "rgba(255,235,59,0.28)",
      lastValueVisible: false, priceLineVisible: false,
    });
    holding.setData(shiftSeries(DATA.holding));
    c2.priceScale("hold").applyOptions({ scaleMargins: { top: 0.9, bottom: 0 }, visible: false });
    if (DATA.stopSpread != null)
      spread.createPriceLine({ price: DATA.stopSpread, color: THEME.red, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "停損" });

    const c3 = createPanel("c3", "20vh");
    const z = c3.addLineSeries({ color: THEME.series.z, lineWidth: 1 });
    z.setData(shiftSeries(DATA.z));
    z.createPriceLine({ price: 2.0, color: THEME.red, lineWidth: 1, lineStyle: 2, title: "+2.0" });
    z.createPriceLine({ price: -2.0, color: THEME.red, lineWidth: 1, lineStyle: 2, title: "-2.0" });
    z.createPriceLine({ price: 1.6, color: THEME.yellow, lineWidth: 1, lineStyle: 1, title: "+1.6 接近" });
    z.createPriceLine({ price: -1.6, color: THEME.yellow, lineWidth: 1, lineStyle: 1, title: "-1.6 接近" });

    new TimeSync([c1, c2, c3]);

    async function refresh() {
      try {
        const r = await fetch("spread_signal.json", { cache: "no-store" });
        const sig = await r.json();
        StatusBar.update(sig);
        Value.update(sig);
        const t = r5unix(sig.ts || "");
        if (sig.spread != null && sig.ts) spread.update({ time: shiftTime(t), value: sig.spread });
        if (sig.z != null && sig.ts) z.update({ time: shiftTime(t), value: sig.z });
        if (sig.position != null && sig.ts) holding.update({ time: shiftTime(t), value: sig.position !== "flat" ? 1 : 0 });
        // 正規化走勢（面板一）也即時更新：TXF/TWN 用同一基準重定基
        if (sig.txf_mid != null && sig.ts && DATA.init.txf_base)
          txfSeries.update({ time: shiftTime(t), value: sig.txf_mid / DATA.init.txf_base });
        if (sig.twn_price != null && sig.ts && DATA.init.twn_twd_base)
          twnSeries.update({ time: shiftTime(t), value: sig.twn_price * (sig.usdtwd || 0) / DATA.init.twn_twd_base });
      } catch (e) {}
    }
    refresh();
    setInterval(refresh, THEME.refreshMs);
  }

  boot();
})();
'''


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
    # 合併即時監控的近期 5 分棒（spread_monitor.csv）：補上「1 分 K 還沒回補」的今天
    mon_path = d / "data/sgx/spread_monitor.csv"
    if mon_path.exists():
        mon = pd.read_csv(mon_path, parse_dates=["ts"]).set_index("ts")
        mon = mon[["txf_mid", "twn_price"]].dropna()
        mon = mon.resample("5min").last().dropna()
        mon.columns = ["txf", "twn"]
        both = pd.concat([both, mon[~mon.index.isin(both.index)]]).sort_index()
    fx = yf.Ticker("TWD=X").history(start="2023-06-01", timeout=15)["Close"]
    fx.index = fx.index.tz_localize(None).normalize()
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = pd.Series(np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist), index=both.index)
    # 10 日均線（用「全期日級」滾動，非 2 週窗；shift(1) 同回測/舊圖）
    daily_ma = spread.resample("D").last().dropna().rolling(10).mean().shift(1)
    ma_by_day = daily_ma.to_dict()
    # 近 2 週
    cut = both.index[-1] - pd.Timedelta(weeks=WEEKS)
    both = both[both.index >= cut]
    spread = spread[spread.index >= cut]
    ma_5min = np.array([ma_by_day.get(t.normalize(), np.nan) for t in both.index])
    z = (spread.values - mean) / std
    # 正規化走勢（換台幣 + 重定基到 2 週窗起點）：讓 TXF / TWN 尺度可比
    fx_hist_cut = both.index.normalize().map(fx_map).values
    twn_twd = both.twn.values * fx_hist_cut
    txf_n = both.txf.values / both.txf.values[0]
    twn_n = twn_twd / twn_twd[0]
    return both, spread.values, z, ma_5min, txf_n, twn_n, float(both.txf.values[0]), float(twn_twd[0])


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
    both, spread, z, ma_5min, txf_n, twn_n, txf_base, twn_twd_base = load_5min(mean, std)
    pos, sig, summ, trades = load_paper()

    # 序列轉 lightweight-charts 格式（分鐘級需用 UNIX 時間戳「秒」，不能用字串）
    # 固定顯示「交易所時間（Asia/Taipei）」：把台灣牆鐘「當成 UTC」存 epoch，
    # lightweight-charts 以 UTC 顯示 → 即台灣牆鐘，不受瀏覽器時區影響。
    def ts(t):
        return int(t.timestamp())

    txf_series = [{"time": ts(t), "value": round(float(txf_n[i]), 4)} for i, t in enumerate(both.index)]
    twn_series = [{"time": ts(t), "value": round(float(twn_n[i]), 4)} for i, t in enumerate(both.index)]
    spread_series = [{"time": ts(t), "value": round(float(spread[i]), 5)} for i, t in enumerate(both.index)]
    ma_series = [{"time": ts(t), "value": round(float(ma_5min[i]), 5)}
                 for i, t in enumerate(both.index) if not np.isnan(ma_5min[i])]
    z_series = [{"time": ts(t), "value": round(float(z[i]), 3)} for i, t in enumerate(both.index)]

    # 進出場箭頭（from paper_trades.csv，時間對齊到 5 分鐘）
    # 注意：marker 時間戳要跟 series 一樣用「牆鐘當 UTC」（pd.Timestamp 對 naive 用 UTC），
    # 不能用 datetime.fromisoformat().timestamp()（那會用「本機時區」，差 8 小時）
    markers = []
    for tr in trades:
        try:
            e = int(pd.Timestamp(tr["entry_ts"]).timestamp())
            x = int(pd.Timestamp(tr["exit_ts"]).timestamp())
        except Exception:
            continue
        d_ = tr["dir"]
        markers.append({"time": e, "position": "belowBar" if d_ == "long" else "aboveBar",
                        "color": "#22C55E" if d_ == "long" else "#EF4444",
                        "shape": "arrowUp" if d_ == "long" else "arrowDown", "text": "做多" if d_ == "long" else "做空"})
        markers.append({"time": x, "position": "aboveBar" if d_ == "long" else "belowBar",
                        "color": "#94A3B8", "shape": "circle", "text": "平倉"})

    # 未平倉持倉（position.json）也加「進場」標記
    open_dir = pos.get("state", "flat")
    if open_dir != "flat" and pos.get("entry", {}).get("ts"):
        try:
            e_ts = int(pd.Timestamp(pos["entry"]["ts"]).timestamp())
            markers.append({
                "time": e_ts,
                "position": "belowBar" if open_dir == "long" else "aboveBar",
                "color": "#22C55E" if open_dir == "long" else "#EF4444",
                "shape": "arrowUp" if open_dir == "long" else "arrowDown",
                "text": "做多" if open_dir == "long" else "做空",
            })
        except Exception:
            pass

    # 持倉區間（供中窗「持倉/無持倉」陰影帶）
    holding_periods = []
    for tr in trades:
        try:
            holding_periods.append((int(pd.Timestamp(tr["entry_ts"]).timestamp()),
                                    int(pd.Timestamp(tr["exit_ts"]).timestamp())))
        except Exception:
            pass
    if open_dir != "flat" and pos.get("entry", {}).get("ts"):
        try:
            holding_periods.append((int(pd.Timestamp(pos["entry"]["ts"]).timestamp()),
                                    ts(both.index[-1])))
        except Exception:
            pass
    holding_series = [{"time": ts(t), "value": 1 if any(s <= ts(t) <= e for s, e in holding_periods) else 0}
                      for t in both.index]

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
    pos_init = "🔴 做空" if direction == "short" else "🟢 做多" if direction == "long" else "⚪ 空手"
    spread_init = f"{cur_spread:.4f}" if cur_spread is not None else "-"
    z_init = f"{cur_z:+.2f}" if cur_z is not None else "-"
    pnl_init = f"{pnl_pct*100:+.2f}%" if pnl_pct is not None else "-"
    stop_init = f"{stop_dist*100:.1f}%" if stop_dist is not None else "-"
    cum_init = (f"{n_trades} 筆｜勝率 {win_rate*100:.0f}%｜累計 {cum_pnl*100:+.2f}%"
                if win_rate is not None else f"{n_trades} 筆")

    # 對沖價值標示初始值（富台指 1:2 + 微型富台指 1:18）
    entry_txf = pos.get("entry", {}).get("txf")
    entry_twn = pos.get("entry", {}).get("twn")
    cur_txf = sig.get("txf_mid")
    cur_twn = sig.get("twn_price")
    cur_fx = sig.get("usdtwd")
    val12 = {"net": "-", "txf": "-", "twn": "-"}
    val18 = {"net": "-", "txf": "-", "mtwn": "-"}
    if None not in (entry_txf, entry_twn, cur_txf, cur_twn, cur_fx):
        txf_pnl = (float(entry_txf) - float(cur_txf)) * 200
        twn_pnl = (float(cur_twn) - float(entry_twn)) * 40 * 2   # 富台指 1:2（大契約 ×40）
        mtwn_pnl = (float(cur_twn) - float(entry_twn)) * 4 * 18  # 微型富台指 1:18（×4）
        fx = float(cur_fx)
        val12 = {"net": f"{txf_pnl + twn_pnl * fx:+,.0f} TWD",
                 "txf": f"{txf_pnl:+,.0f} TWD", "twn": f"{twn_pnl:+,.0f} USD"}
        val18 = {"net": f"{txf_pnl + mtwn_pnl * fx:+,.0f} TWD",
                 "txf": f"{txf_pnl:+,.0f} TWD", "mtwn": f"{mtwn_pnl:+,.0f} USD"}
    entry_txf_s = f"{float(entry_txf):.0f}" if entry_txf is not None else "-"
    entry_twn_s = f"{float(entry_twn):.0f}" if entry_twn is not None else "-"
    dir_label = "空 1口" if direction == "short" else "多 1口" if direction == "long" else "空手"
    trades_js = []
    for tr in trades:
        try:
            trades_js.append({
                "entry_ts": tr["entry_ts"][:16], "dir": tr["dir"],
                "entry_spread": tr["entry_spread"], "exit_spread": tr["exit_spread"],
                "pnl": round(float(tr["pnl"]) * 100, 2),
            })
        except Exception:
            continue

    data = {
        "txf": txf_series, "twn": twn_series, "spread": spread_series, "ma": ma_series, "z": z_series,
        "markers": markers, "holding": holding_series, "stopSpread": stop_spread,
        "entry": {"spread": entry_spread, "dir": direction, "txf": entry_txf, "twn": entry_twn},
        "spec": {"txfMult": 200, "twnMult": 40, "twnLots": 2, "mtwnMult": 4, "mtwnLots": 18},
        "trades": trades_js,
        "init": {"pos": pos_init, "entry": entry_ts or "", "spread": spread_init, "z": z_init,
                 "pnl": pnl_init, "stop": stop_init, "cum": cum_init,
                 "txf_base": txf_base, "twn_twd_base": twn_twd_base},
        "value": {"hedge12": val12, "hedge18": val18},
    }

    # 目前指數（原始價，供標題顯示）
    txf_now = both.txf.iloc[-1]
    twn_now = both.twn.iloc[-1]

    html = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>台指期 vs 富台指 即時監控</title>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
body{{font-family:'Inter',-apple-system,sans-serif;margin:0;background:#020617;color:#F8FAFC}}
#bar{{padding:12px 16px;border-bottom:1px solid #334155;display:flex;flex-wrap:wrap;gap:24px;background:#0E1223;align-items:center}}
#bar .item{{display:inline-flex;align-items:baseline;gap:6px}}
#bar .k{{color:#94A3B8;font-size:12px;white-space:nowrap}}
#bar .v{{font-weight:600;font-size:13px;color:#F8FAFC}}
#session,#value,#value18{{padding:6px 16px;border-bottom:1px solid #334155;background:#0E1223;display:flex;flex-wrap:wrap;gap:20px;align-items:center}}
#session .item,#value .item,#value18 .item{{display:inline-flex;align-items:baseline;gap:6px}}
#session .k,#value .k,#value18 .k{{color:#94A3B8;font-size:12px}}
#session .v,#value .v,#value18 .v{{font-weight:600;font-size:13px;color:#F8FAFC}}
.chart{{width:100%}} #c1{{height:26vh}} #c2{{height:20vh}} #c3{{height:20vh}}
#trades{{padding:12px 16px;border-top:1px solid #334155}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{padding:6px 8px;text-align:left;border-bottom:1px solid #1E293B}}
th{{color:#94A3B8;font-weight:600}}
.long{{color:#22C55E}} .short{{color:#EF4444}}
.pos-long{{color:#22C55E}} .pos-short{{color:#EF4444}} .pos-flat{{color:#94A3B8}}
</style></head><body>
<div id="bar">
  <span class="item"><span class="k">倉位</span><span class="v" id="pos">-</span></span>
  <span class="item"><span class="k">進場</span><span class="v" id="entry">-</span></span>
  <span class="item"><span class="k">價差</span><span class="v" id="spread">-</span></span>
  <span class="item"><span class="k">Z</span><span class="v" id="z">-</span></span>
  <span class="item"><span class="k">淨浮盈</span><span class="v" id="pnl">-</span></span>
  <span class="item"><span class="k">距停損</span><span class="v" id="stop">-</span></span>
  <span class="item"><span class="k">累計</span><span class="v" id="cum">-</span></span>
  <span class="item"><span class="k">更新</span><span class="v" id="upd">-</span></span>
</div>
<div id="session">
  <span class="item"><span class="k">台指期</span><span class="v" id="txf_sess">-</span></span>
  <span class="item"><span class="k">富台指</span><span class="v" id="twn_sess">-</span></span>
  <span class="item"><span class="k">時區</span><span class="v">台灣時間 UTC+8</span></span>
  <span class="item"><span class="k">台指期進場</span><span class="v" id="e_txf">{entry_txf_s}</span></span>
  <span class="item"><span class="k">富台指進場</span><span class="v" id="e_twn">{entry_twn_s}</span></span>
</div>
<div id="value">
  <span class="item"><span class="k">台指期({dir_label})</span><span class="v" id="v_txf">{val12['txf']}</span></span>
  <span class="item"><span class="k">淨損益</span><span class="v" id="v_net12">{val12['net']}</span></span>
  <span class="item"><span class="k">富台指(多×2)</span><span class="v" id="v_twn">{val12['twn']}</span></span>
</div>
<div id="value18">
  <span class="item"><span class="k">台指期({dir_label})</span><span class="v" id="v_txf18">{val18['txf']}</span></span>
  <span class="item"><span class="k">淨損益</span><span class="v" id="v_net18">{val18['net']}</span></span>
  <span class="item"><span class="k">微型富台指(多×18)</span><span class="v" id="v_mtwn">{val18['mtwn']}</span></span>
</div>
<div style="padding:2px 16px;color:#94A3B8;font-size:12px">正規化走勢（換台幣＋重定基=1.0）　<span style="color:#38BDF8">■ 台指期 {txf_now:.0f}</span>　<span style="color:#F59E0B">■ 富台指 {twn_now:.1f}</span></div>
<div id="c1" class="chart"></div>
<div style="padding:2px 16px;color:#94A3B8;font-size:12px">Z-score（進場 |Z|&gt;2.0、出場 進場Z±1.5、接近通知 |Z|&gt;1.6）</div>
<div id="c3" class="chart"></div>
<div style="padding:2px 16px;color:#94A3B8;font-size:12px">價差（log 價差＋10日均線）</div>
<div id="c2" class="chart"></div>
<div id="trades"><h3 style="margin:4px 0">Paper 交易明細</h3><table id="tbl"></table></div>
<script>window.DASH_DATA = {json.dumps(data, ensure_ascii=False)};</script>
<script>
{JS_TEMPLATE}
</script></body></html>'''

    out = BASE / "reports/sgx/txf_vs_twn_live.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已產生 {out}（{len(spread_series)} 根 5 分鐘、{len(trades)} 筆 paper 交易）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
