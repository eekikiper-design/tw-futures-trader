"""台灣期交所（TAIFEX）股票期貨規格常數。

資料來源（2026-10 查證，實盤前請以交易所公告為準）：
- 契約規格：https://www.taifex.com.tw/cht/2/sTF
- 保證金一覽表：https://www.taifex.com.tw/cht/5/stockMargining
- 交易稅費率：https://www.taifex.com.tw/cht/4/feeSchedules

重點：
- 股票期貨契約單位 2,000 股；小型股票期貨 100 股。
- 交割月份：當月 + 次月 + 接下來 3 個季月（3/6/9/12），共 5 期。
- 最後交易日：該月第三個星期三，現金交割。
- 一般交易時段（日盤）08:45–13:45；最後交易日僅到 13:30。
- 夜盤 17:25–次日 05:00，但僅限期交所公告之契約（目前 6 檔）。
- 漲跌停 ±10%（以「前一一般交易時段每日結算價」為基準）。
- 期貨交易稅：契約金額 × 0.00002，買賣雙方各課一次。
- 原始保證金依風險級距：13.5% / 16.2% / 20.25%（另有加高級距至 24.3%）。
  維持保證金 ≈ 原始 × 0.7667（結算:維持:原始 = 1 : 1.035 : 1.35）。
"""

from datetime import time
from zoneinfo import ZoneInfo

# 台灣時區（所有時間一律使用 tz-aware 的 Asia/Taipei）
TAIPEI = ZoneInfo("Asia/Taipei")

# ---------------------------------------------------------------------------
# 交易時段
# ---------------------------------------------------------------------------
DAY_SESSION_START = time(8, 45)
DAY_SESSION_END = time(13, 45)
LAST_TRADING_DAY_END = time(13, 30)

# 盤後（夜盤）時段；是否可交易依標的而定，本專案 v1 預設只交易日盤。
NIGHT_SESSION_START = time(17, 25)
NIGHT_SESSION_END = time(5, 0)

# 目前期交所公告可夜盤交易之股票期貨（2026-10）
NIGHT_SESSION_PRODUCTS = {
    "CDF",  # 台積電期貨
    "QFF",  # 小型台積電期貨
    "CCF",  # 聯電期貨
    "NYF",  # 元大台灣50期貨
    "SRF",  # 小型元大台灣50期貨
    "RZF",  # 元大美債20年期貨
}

# ---------------------------------------------------------------------------
# 契約單位
# ---------------------------------------------------------------------------
STOCK_FUTURES_MULTIPLIER = 2000  # 一般股票期貨：2,000 股
MINI_STOCK_FUTURES_MULTIPLIER = 100  # 小型股票期貨：100 股
ETF_FUTURES_MULTIPLIER = 10000  # ETF 期貨：10,000 受益權單位

# ---------------------------------------------------------------------------
# 成本預設值
# ---------------------------------------------------------------------------
DEFAULT_TAX_RATE = 0.00002  # 期貨交易稅（十萬分之二），買賣各一次
DEFAULT_FEE_PER_CONTRACT = 40.0  # 券商手續費（元/口/單邊），實務約 20–50
DEFAULT_SLIPPAGE_TICKS = 1.0

# 期交所收取費用（僅供成本估算參考）
TAIFEX_EXCHANGE_FEE = 3.0  # 經手費（元/口）
TAIFEX_CLEARING_FEE = 2.0  # 結算費（元/口）
TAIFEX_DELIVERY_FEE = 2.0  # 交割費（元/口）

# ---------------------------------------------------------------------------
# 保證金
# ---------------------------------------------------------------------------
DEFAULT_MARGIN_RATE = 0.162  # 若未指定，取中間級距；實際依期交所公告
MARGIN_RATE_LEVELS = (0.135, 0.162, 0.2025, 0.2160, 0.2295, 0.2430)
MAINTENANCE_TO_INITIAL = 0.7667  # 維持 / 原始 ≈ 1.035 / 1.35

# 漲跌停
DEFAULT_PRICE_LIMIT_PCT = 0.10


def tick_size(price: float, instrument: str = "stock") -> float:
    """依台期所股票期貨最小升降單位表回傳 tick。

    股票期貨（標的為股票）：
        < 10           -> 0.01
        10 – < 50      -> 0.05
        50 – < 100     -> 0.1
        100 – < 500    -> 0.5
        500 – < 2500   -> 1
        >= 2500        -> 5

    ETF 期貨：
        < 50           -> 0.01
        >= 50          -> 0.05
    """
    instrument = (instrument or "stock").lower()
    if instrument == "futures":
        return 1.0
    if instrument == "etf":
        return 0.01 if price < 50 else 0.05
    if price < 10:
        return 0.01
    if price < 50:
        return 0.05
    if price < 100:
        return 0.1
    if price < 500:
        return 0.5
    if price < 2500:
        return 1.0
    return 5.0


def round_to_tick(price: float, tick: float) -> float:
    """四捨五入到最接近的 tick。"""
    if tick <= 0:
        return price
    return round(round(price / tick) * tick, 6)


def aggressive_price(price: float, is_buy: bool, tick: float) -> float:
    """把價格調整成對自己不利但容易成交的 tick（買進向上取、賣出向下取）。"""
    if tick <= 0:
        return price
    if is_buy:
        n = -(-price // tick)  # ceil
        return round(n * tick, 6)
    return round((price // tick) * tick, 6)
