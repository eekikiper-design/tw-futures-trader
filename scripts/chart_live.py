#!/usr/bin/env python3
"""5 分鐘級即時監控畫面：台指期 vs 富台指 價差 + Paper 資訊。

輸出：reports/sgx/txf_vs_twn_live.html
資料：歷史 5 分鐘棒 + 看板行情快照 + 最新 Paper 訊號
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

if __package__:
    from .publish_dashboard_history import atomic_text, wall_time
else:
    from publish_dashboard_history import atomic_text, wall_time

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
    series: { txf: "#38BDF8", twn: "#F59E0B", spread: "#A78BFA", ma: "#94A3B8", z: "#FB7185", z_anchor: "#22D3EE" },
    cost: 0.0003, stopPct: 0.03, refreshMs: 15000,
  };

  // lightweight-charts 的 UTC 刻度顯示台北牆鐘；Python 和發布器使用相同編碼。
  const shiftTime = (t) => t;
  const shiftSeries = (s) => s.map((x) => ({ time: shiftTime(x.time), value: x.value }));
  const shiftMarkers = (ms) => ms.map((x) => ({ ...x, time: shiftTime(x.time) }));

  // 圖表面板：封裝建立邏輯（統一右側價位刻度寬度，讓底部時間軸對齊）
  function createPanel(id, height) {
    const el = document.getElementById(id);
    el.style.height = height;
    return LightweightCharts.createChart(el, {
      autoSize: true,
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
      const gate = sig.execution_check;
      const age = Date.now() - Date.parse((sig.ts || "").slice(0, 19) + "+08:00");
      this.el("exec_status").textContent = age >= 0 && age <= 10000 && gate?.status === "ready" && gate.pair?.length === 2
        ? gate.pair.join(" × ") : "暫停訊號";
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

  // 交易明細：單一職責（只顯示最近 20 筆，避免頁面無限變長；完整對帳見日報）
  const TradeTable = {
    render(trades) {
      const tb = document.getElementById("tbl");
      const recent = trades.slice(-20);
      tb.innerHTML = "<tr><th>進場</th><th>方向</th><th>進場→出場價差</th><th>淨P&L</th></tr>" +
        recent.map((x) =>
          `<tr><td>${x.entry_ts}</td><td class="${x.dir}">${x.dir === "long" ? "做多" : "做空"}</td>` +
          `<td>${x.entry_spread}→${x.exit_spread}</td><td>${(x.pnl >= 0 ? "+" : "") + x.pnl.toFixed(2)}%</td></tr>`
        ).join("");
    },
  };

  function mergeSeries(base, bars, pick) {
    const byTime = new Map(base.map(p => [p.time, p]));
    for (const b of bars) {
      const value = pick(b);
      if (Number.isFinite(value)) byTime.set(b.time, {time: b.time, value});
    }
    const sorted = [...byTime.values()].sort((a, b) => a.time - b.time);
    return sorted.flatMap((p, i) => i && p.time - sorted[i - 1].time > 300
      ? [{time: sorted[i - 1].time + 300}, p] : [p]);
  }

  // 兩地市場開盤時間（Asia/Taipei，分鐘制；夜盤跨午夜）
  function fmtMin(m) {
    return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  }
  function sessionOf(now, cfg) {
    const m = now.getHours() * 60 + now.getMinutes();
    const day = now.getDay();
    if (day === 0 || (day === 6 && m >= cfg.nightEnd) || (day === 1 && m < cfg.nightEnd)) return "週末休市";
    if (m >= cfg.dayStart && m < cfg.dayEnd) return "日盤中（收 " + fmtMin(cfg.dayEnd) + "）";
    if (m >= cfg.nightStart || m < cfg.nightEnd) return "夜盤中（收 " + fmtMin(cfg.nightEnd) + "）";
    if (m < cfg.dayStart) return "未開盤（日盤 " + fmtMin(cfg.dayStart) + "）";
    return "午休（夜盤 " + fmtMin(cfg.nightStart) + "）";
  }
  const TXF_SESS = { dayStart: 8 * 60 + 45, dayEnd: 13 * 60 + 45, nightStart: 15 * 60, nightEnd: 5 * 60 };
  const TWN_SESS = { dayStart: 8 * 60 + 45, dayEnd: 13 * 60 + 45, nightStart: 14 * 60, nightEnd: 5 * 60 + 15 };
  const Session = {
    update() {
      const t = new Date(Date.now() + 8 * 3600000);
      const now = {getHours: () => t.getUTCHours(), getMinutes: () => t.getUTCMinutes(), getDay: () => t.getUTCDay()};
      document.getElementById("txf_sess").textContent = sessionOf(now, TXF_SESS);
      document.getElementById("twn_sess").textContent = sessionOf(now, TWN_SESS);
    },
  };

  // Dashboard 控制器：組合各職責
  function boot() {
    StatusBar.render(DATA.init);
    TradeTable.render(DATA.trades);
    Session.update();
    setInterval(Session.update, 30000);

    const c1 = createPanel("c1", "26vh");
    const trend = {lineVisible: true, lineWidth: 2, pointMarkersVisible: false};
    const txfSeries = c1.addLineSeries({ color: THEME.series.txf, ...trend });
    txfSeries.setData(shiftSeries(DATA.txf));
    const twnSeries = c1.addLineSeries({ color: THEME.series.twn, ...trend });
    twnSeries.setData(shiftSeries(DATA.twn));

    const c2 = createPanel("c2", "20vh");
    const spread = c2.addLineSeries({ color: THEME.series.spread, ...trend });
    const ma = c2.addLineSeries({ color: THEME.series.ma, lineWidth: 1, lineStyle: 2 });
    ma.setData(shiftSeries(DATA.ma));
    // 持倉陰影帶（黃色半透明，標示「持倉/無持倉」期間）
    const holding = c2.addHistogramSeries({
      priceScaleId: "hold", color: "rgba(255,235,59,0.28)",
      lastValueVisible: false, priceLineVisible: false,
    });
    c2.priceScale("hold").applyOptions({ scaleMargins: { top: 0.9, bottom: 0 }, visible: false });
    let livePos = null;
    function renderSpread(points) {
      spread.setData(points);
      const periods = [...DATA.holdingPeriods];
      if (livePos && points.length) {
        const last = points[points.length - 1].time;
        periods.push([livePos.entryTs != null ? livePos.entryTs : last, last]);
      }
      holding.setData(points.map(({time}) => periods.some(([start, end]) =>
        start <= time && time <= end) ? {time, value: 1} : {time}));
      const markers = [...DATA.markers];
      if (livePos && livePos.entryTs != null) {
        markers.push({
          time: livePos.entryTs, position: livePos.dir === "long" ? "belowBar" : "aboveBar",
          color: livePos.dir === "long" ? "#22C55E" : "#EF4444",
          shape: livePos.dir === "long" ? "arrowUp" : "arrowDown",
          text: livePos.dir === "long" ? "做多" : "做空",
        });
      }
      spread.setMarkers(markers.sort((a, b) => a.time - b.time));
    }
    renderSpread(shiftSeries(DATA.spread));

    const c3 = createPanel("c3", "20vh");
    const z = c3.addLineSeries({ color: THEME.series.z, ...trend });
    z.setData(shiftSeries(DATA.z));
    const zAnchor = c3.addLineSeries({ color: THEME.series.z_anchor, lineWidth: 1, lineStyle: 2 });
    zAnchor.setData(shiftSeries(DATA.z_anchor));
    z.createPriceLine({ price: 2.0, color: THEME.red, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" });
    z.createPriceLine({ price: -2.0, color: THEME.red, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" });
    z.createPriceLine({ price: 1.6, color: THEME.yellow, lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: "" });
    z.createPriceLine({ price: -1.6, color: THEME.yellow, lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: "" });

    new TimeSync([c1, c2, c3]);

    const el = (id) => document.getElementById(id);
    let lastHistory = null;
    let lastSample = "";
    async function getJson(path) {
      const r = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(7000)});
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    }
    function renderHistory(history) {
      const {latest, bars} = history;
      if (!latest || !bars.length) throw new Error("empty history");
      const age = (Date.now() - Date.parse(latest.ts + "+08:00")) / 1000;
      if (!Number.isFinite(age) || age < -10 || latest.ts < lastSample) throw new Error("樣本時間無效或倒退");
      el("quote_state").textContent = age > 150 ? `報價未更新（${Math.floor(age / 60)} 分前）` : "";
      el("quote_txf").textContent = `${latest.txf_code || "—"} ${latest.txf_mid}（中價）`;
      el("quote_twn").textContent = `${latest.twn_sym || "—"} ${latest.twn_price}（${latest.twn_est ? "估算" : latest.twn_source}）`;
      lastSample = latest.ts;
      const signature = JSON.stringify(bars);
      if (signature === lastHistory) return;
      txfSeries.setData(mergeSeries(DATA.txf, bars, b => b.txf_mid / DATA.init.txf_base));
      twnSeries.setData(mergeSeries(DATA.twn, bars, b => b.twn_price * b.usdtwd / DATA.init.twn_twd_base));
      renderSpread(mergeSeries(DATA.spread, bars, b => b.spread));
      z.setData(mergeSeries(DATA.z, bars, b => b.z));
      if (lastHistory === null) c1.timeScale().fitContent();
      lastHistory = signature;
    }
    async function loadBackfill() {
      try {
        const data = await getJson("dashboard_backfill.json");
        if (data.kind !== "official_trade_close" || data.schema_version !== 1) throw new Error("未知格式");
        const table = el("archive_bars");
        const body = document.createDocumentFragment();
        for (const b of data.bars) {
          const row = document.createElement("tr");
          for (const val of [b.ts.slice(0, 16).replace("T", " "), b.txf_close, b.twn_close]) {
            const td = document.createElement("td");
            td.textContent = val;
            row.append(td);
          }
          body.append(row);
        }
        table.replaceChildren(body);
        for (const [key, host] of [["txf", "www.taifex.com.tw"], ["twn", "links.sgx.com"]]) {
          const u = new URL(data.sources[key].url);
          if (u.protocol === "https:" && u.hostname === host) el("archive_" + key).href = u.href;
        }
        el("archive_state").textContent = `${data.bars.length} 筆；台指 ${data.sources.txf.contract}／富台 ${data.sources.twn.contract}`;
      } catch (err) {
        el("archive_state").textContent = `暫無已發布的補查資料（${err.message}）`;
      }
    }
    async function refresh() {
      const [history, signal] = await Promise.allSettled([getJson("dashboard_history.json"), getJson("spread_signal.json")]);
      try {
        const s = signal.status === "fulfilled" ? signal.value : null;
        if (s && s.position && s.position !== "flat") {
          const ts = s.position_ts;
          livePos = { dir: s.position, entryTs: ts ? Math.floor(Date.parse(ts.slice(0, 19) + "Z") / 1000) : null };
        } else {
          livePos = null;
        }
      } catch (err) {
        livePos = null;
      }
      try {
        if (history.status !== "fulfilled") throw history.reason;
        renderHistory(history.value);
      } catch (err) {
        el("quote_state").textContent = "行情更新失敗";
      }
      try {
        if (signal.status !== "fulfilled") throw signal.reason;
        StatusBar.update(signal.value);
      } catch (err) {
        el("upd").textContent = `訊號讀取失敗（${err.message}）`;
      }
      setTimeout(refresh, THEME.refreshMs);
    }
    refresh();
    loadBackfill();
  }

  boot();
})();
'''


def load_fx():
    """匯率 USD/TWD：優先用快取 usdtwd_full.csv，失敗回退 yfinance。"""
    try:
        fx = pd.read_csv(BASE / "data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True).squeeze()
        fx = fx.iloc[:, 0] if fx.ndim == 2 else fx
        fx.index = fx.index.tz_localize(None).normalize()
    except Exception:
        fx = yf.Ticker("TWD=X").history(period="max")["Close"]
        fx.index = fx.index.tz_localize(None).normalize()
    return fx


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
    fx = load_fx()
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist)
    return float(pd.Series(spread).rolling(10).mean().iloc[-1]), float(pd.Series(spread).rolling(10).std().iloc[-1])


def baseline_series():
    """日級 10 日滾動 mean/std（shift 1、排除換月日），與 monitor 的 load_baseline 同源。

    回傳 (mean_series, std_series)，index 為「日期」，供「即時 Z」按日映射到 5 分鐘。
    """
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
    fx = load_fx()
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = pd.Series(
        np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist),
        index=both.index.normalize(),
    )
    return spread.rolling(10).mean().shift(1), spread.rolling(10).std().shift(1)


def load_5min(mean, std):
    """載入 5 分鐘價差 + Z（近 2 週）——改讀 spread_monitor.csv（即時、與監控同源）。

    2026-12-30：原讀「每日批次抓的 1 分 K」導致 5 分線停在昨天（twn_1min 只到 12/29）。
    改用監控每分鐘寫的 spread_monitor.csv，線才能畫到現在，且 spread/z 與監控完全一致。
    """
    d = BASE
    df = pd.read_csv(d / "data/sgx/spread_monitor.csv", parse_dates=["ts"]).set_index("ts")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    g = df.resample("5min").last().dropna(subset=["txf_mid", "twn_price", "spread", "z"])
    cut = g.index[-1] - pd.Timedelta(weeks=WEEKS)
    g = g[g.index >= cut]
    both = pd.DataFrame({"txf": g["txf_mid"].astype(float), "twn": g["twn_price"].astype(float)},
                        index=g.index)
    spread = g["spread"].astype(float)
    z = g["z"].astype(float)
    fx = g["usdtwd"].astype(float)
    # 10 日均線（日級 rolling，shift 1）
    daily = spread.resample("D").last().dropna()
    daily_ma = daily.rolling(10).mean().shift(1)
    ma_by_day = daily_ma.to_dict()
    ma_5min = np.array([ma_by_day.get(t.normalize(), np.nan) for t in both.index])
    # 即時 Z：與 monitor load_baseline 同源的日級 mean/std（換月日排除、shift 1），
    # 始終用「當下市場尺」算 Z，供看板與「錨定 Z（持倉時鎖 entry baseline）」對照。
    live_mean_s, live_std_s = baseline_series()
    live_mean = live_mean_s.reindex(both.index.normalize(), method="ffill").values
    live_std = live_std_s.reindex(both.index.normalize(), method="ffill").values
    live_z = (spread.values - live_mean) / live_std
    live_z = np.where(np.isfinite(live_z), live_z, np.nan)
    twn_twd = both.twn.values * fx.values
    txf_n = both.txf.values / both.txf.values[0]
    twn_n = twn_twd / twn_twd[0]
    return both, spread.values, z.values, ma_5min, txf_n, twn_n, float(both.txf.values[0]), float(twn_twd[0]), live_z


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


def paper_holding_periods(trades):
    """Return chart-bucket intervals from PAPER records, never from prices."""
    def bucket(value):
        return int(pd.Timestamp(wall_time(value)).floor("5min").timestamp())

    periods = []
    for tr in trades:
        try:
            start, end = bucket(tr["entry_ts"]), bucket(tr["exit_ts"])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= end:
            periods.append((start, end))
    return periods


def main() -> int:
    pos, sig, summ, trades = load_paper()
    mean, std = load_baseline()
    # 出場 Z 已定案「即時 Z」（2026-12-31）；圖表「即時 Z」直接讀 spread_monitor.csv 的 z
    # （monitor 已寫即時 Z），不再有「持倉鎖 entry baseline」的覆蓋。
    both, spread, z, ma_5min, txf_n, twn_n, txf_base, twn_twd_base, live_z = load_5min(mean, std)
    # 錨定 Z：進場後鎖 entry.baseline 的 Z（歷史參考，顯示「若仍用進場那把尺」）
    entry = pos.get("entry") or {}
    eb = entry.get("baseline") or {}
    if eb.get("mean") is not None and eb.get("std") is not None:
        anchor_z = (spread - float(eb["mean"])) / float(eb["std"])
    else:
        anchor_z = np.full(len(spread), np.nan)

    # 序列轉 lightweight-charts 格式（分鐘級需用 UNIX 時間戳「秒」，不能用字串）
    # 固定顯示「交易所時間（Asia/Taipei）」：把台灣牆鐘「當成 UTC」存 epoch，
    # lightweight-charts 以 UTC 顯示 → 即台灣牆鐘，不受瀏覽器時區影響。
    def ts(t):
        return int(pd.Timestamp(wall_time(t.isoformat())).timestamp())

    txf_series = [{"time": ts(t), "value": round(float(txf_n[i]), 4)} for i, t in enumerate(both.index)]
    twn_series = [{"time": ts(t), "value": round(float(twn_n[i]), 4)} for i, t in enumerate(both.index)]
    spread_series = [{"time": ts(t), "value": round(float(spread[i]), 5)} for i, t in enumerate(both.index)]
    ma_series = [{"time": ts(t), "value": round(float(ma_5min[i]), 5)}
                 for i, t in enumerate(both.index) if not np.isnan(ma_5min[i])]
    z_series = [{"time": ts(t), "value": round(float(z[i]), 3)} for i, t in enumerate(both.index)]
    z_anchor_series = [{"time": ts(t), "value": round(float(anchor_z[i]), 3)}
                       for i, t in enumerate(both.index) if np.isfinite(anchor_z[i])]

    # 進出場箭頭（from paper_trades.csv，時間對齊到 5 分鐘）
    # 注意：marker 時間戳要跟 series 一樣用「牆鐘當 UTC」（pd.Timestamp 對 naive 用 UTC），
    # 不能用 datetime.fromisoformat().timestamp()（那會用「本機時區」，差 8 小時）
    markers = []
    for tr in trades:
        try:
            e = ts(pd.Timestamp(tr["entry_ts"]))
            x = ts(pd.Timestamp(tr["exit_ts"]))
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
    pos_init = "🔴 做空" if direction == "short" else "🟢 做多" if direction == "long" else "⚪ 空手"
    spread_init = f"{cur_spread:.4f}" if cur_spread is not None else "-"
    z_init = f"{cur_z:+.2f}" if cur_z is not None else "-"
    pnl_init = f"{pnl_pct*100:+.2f}%" if pnl_pct is not None else "-"
    stop_init = f"{stop_dist*100:.1f}%" if stop_dist is not None else "-"
    cum_init = (f"{n_trades} 筆｜勝率 {win_rate*100:.0f}%｜累計 {cum_pnl*100:+.2f}%"
                if win_rate is not None else f"{n_trades} 筆")

    entry_txf = (pos.get("entry") or {}).get("txf")
    entry_twn = (pos.get("entry") or {}).get("twn")
    entry_txf_s = f"{float(entry_txf):.0f}" if entry_txf is not None else "-"
    entry_twn_s = f"{float(entry_twn):.0f}" if entry_twn is not None else "-"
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
        "txf": txf_series, "twn": twn_series, "spread": spread_series, "ma": ma_series,
        "z": z_series, "z_anchor": z_anchor_series,
        "markers": markers, "holdingPeriods": paper_holding_periods(trades), "stopSpread": stop_spread,
        "entry": {"spread": entry_spread, "dir": direction, "txf": entry_txf, "twn": entry_twn},
        "trades": trades_js,
        "init": {"pos": pos_init, "entry": entry_ts or "", "spread": spread_init, "z": z_init,
                 "pnl": pnl_init, "stop": stop_init, "cum": cum_init,
                 "txf_base": txf_base, "twn_twd_base": twn_twd_base},
    }

    html = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>台指期 vs 富台指 即時監控</title>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
body{{font-family:'Inter',-apple-system,sans-serif;margin:0;background:#020617;color:#F8FAFC}}
#bar{{padding:12px 16px;border-bottom:1px solid #334155;display:flex;flex-wrap:wrap;gap:24px;background:#0E1223;align-items:center}}
#bar .item{{display:inline-flex;align-items:baseline;gap:6px}}
#bar .k{{color:#94A3B8;font-size:12px;white-space:nowrap}}
#bar .v{{font-weight:600;font-size:13px;color:#F8FAFC}}
[hidden]{{display:none !important}}
#session,#value,#value18{{padding:6px 16px;border-bottom:1px solid #334155;background:#0E1223;display:flex;flex-wrap:wrap;gap:20px;align-items:center}}
#session .item,#value .item,#value18 .item{{display:inline-flex;align-items:baseline;gap:6px}}
#session .k,#value .k,#value18 .k{{color:#94A3B8;font-size:12px}}
#session .v,#value .v,#value18 .v{{font-weight:600;font-size:13px;color:#F8FAFC}}
.chart{{width:100%}} #c1{{height:26vh}} #c2{{height:20vh}} #c3{{height:20vh}}
#trades{{padding:12px 16px;border-top:1px solid #334155}}
details,#trades{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{padding:6px 8px;text-align:left;border-bottom:1px solid #1E293B}}
th{{color:#94A3B8;font-weight:600}}
.long{{color:#22C55E}} .short{{color:#EF4444}}
.pos-long{{color:#22C55E}} .pos-short{{color:#EF4444}} .pos-flat{{color:#94A3B8}}
</style></head><body>
<div id="bar">
  <span class="item"><span class="k">倉位</span><span class="v" id="pos">-</span></span>
  <span class="item"><span class="k">進場</span><span class="v" id="entry">-</span></span>
  <span class="item"><span class="k">參考價差</span><span class="v" id="spread">-</span></span>
  <span class="item"><span class="k">參考 Z</span><span class="v" id="z">-</span></span>
  <span class="item" hidden><span class="k">淨浮盈</span><span class="v" id="pnl">-</span></span>
  <span class="item" hidden><span class="k">距停損</span><span class="v" id="stop">-</span></span>
  <span class="item"><span class="k">累計</span><span class="v" id="cum">-</span></span>
  <span class="item"><span class="k">訊號</span><span class="v" id="exec_status">暫停訊號</span></span>
  <span class="item"><span class="k">更新時間</span><span class="v" id="upd">-</span></span>
</div>
<div id="session">
  <span class="item"><span class="k">台指期</span><span class="v" id="txf_sess">-</span></span>
  <span class="item"><span class="k">富台指</span><span class="v" id="twn_sess">-</span></span>
  <span class="item"><span class="k">時區</span><span class="v">台灣時間 UTC+8</span></span>
  <span class="item"><span class="k">台指期進場</span><span class="v" id="e_txf">{entry_txf_s}</span></span>
  <span class="item"><span class="k">第二腿進場</span><span class="v" id="e_twn">{entry_twn_s}</span></span>
</div>
<div style="padding:4px 16px;color:#94A3B8;font-size:12px">
  正規化走勢（換台幣＋重定基=1.0）　<span style="color:#38BDF8">■ 台指期 <span id="quote_txf">—</span></span>
  <span style="color:#F59E0B">■ 富台指 <span id="quote_twn">—</span></span>
  <span id="quote_state" role="status" style="margin-left:12px;color:#FACC15"></span>
</div>
<div id="c1" class="chart"></div>
<div style="padding:2px 16px;color:#94A3B8;font-size:12px">Z-score（進場 |Z|&gt;2.0、出場 進場Z±1.5、接近通知 |Z|&gt;1.6）　<span style="color:#FB7185">■ 即時 Z</span>　<span style="color:#22D3EE">■ 錨定 Z</span></div>
<div id="c3" class="chart"></div>
<div style="padding:2px 16px;color:#94A3B8;font-size:12px">價差（log 價差＋10日均線）　<span style="color:#FACC15">■ 持倉期間</span></div>
<div id="c2" class="chart"></div>
<details style="padding:8px 16px"><summary>交易所補查：分鐘成交價</summary>
  <div id="archive_state">載入中</div><a id="archive_txf" style="color:#38BDF8">期交所原檔</a>　<a id="archive_twn" style="color:#F59E0B">SGX 原檔</a>
  <table><thead><tr><th>分鐘起點（台北）</th><th>台指期成交</th><th>富台指成交</th></tr></thead><tbody id="archive_bars"></tbody></table>
</details>
<details id="trades" style="padding:8px 16px"><summary style="cursor:pointer;color:#F8FAFC;font-weight:600">交易明細（最近 20 筆）　<a href="../daily/" target="_blank" rel="noopener" style="font-size:12px;font-weight:400;color:#38BDF8">完整對帳見價差日報 →</a></summary><table id="tbl"></table></details>
<script>window.DASH_DATA = {json.dumps(data, ensure_ascii=False)};</script>
<script>
{JS_TEMPLATE}
</script></body></html>'''

    out = BASE / "reports/sgx/txf_vs_twn_live.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(out, html)
    print(f"已產生 {out}（{len(spread_series)} 根 5 分鐘、{len(trades)} 筆 paper 交易）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
