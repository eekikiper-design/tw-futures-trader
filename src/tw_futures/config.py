"""YAML 設定檔載入與驗證。

設計原則：
- 所有交易參數都放在 config.yaml，程式碼不寫死任何「會隨時間變動」的規格
  （保證金比率、手續費、漲跌停、夜盤適用清單…）。
- 環境變數（API Key、CA 憑證路徑）只從 .env / 系統環境讀取，不進設定檔。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


class ConfigError(ValueError):
    """設定檔格式或內容錯誤。"""


_MODE_CHOICES = {"backtest", "paper", "live"}
_SOURCE_CHOICES = {"synthetic", "csv", "shioaji"}
_BROKER_CHOICES = {"shioaji", "kgi"}
_INSTRUMENT_CHOICES = {"stock", "etf", "futures"}


def _get(d: Dict[str, Any], key: str, default: Any = None) -> Any:
    if not isinstance(d, dict):
        return default
    value = d.get(key, default)
    return default if value is None else value


def _to_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "on")


def _shioaji_flag(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"shioaji.{name} 必須是布林值 true / false")
    return value


def _to_time(value: Any, default: time) -> time:
    if value is None:
        return default
    if isinstance(value, time):
        return value
    text = str(value).strip()
    try:
        hour, minute = text.split(":")[:2]
        return time(int(hour), int(minute))
    except (ValueError, TypeError) as exc:  # pragma: no cover - defensive
        raise ConfigError(f"時間格式錯誤：{value!r}（應為 HH:MM）") from exc


def _to_date(value: Any) -> Optional[date]:
    if value in (None, "", "null", "None"):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ConfigError(f"日期格式錯誤：{value!r}（應為 YYYY-MM-DD）") from exc


def _to_float(value: Any, default: float, name: str) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:  # pragma: no cover - defensive
        raise ConfigError(f"{name} 必須是數字，收到 {value!r}") from exc


def _to_int(value: Any, default: int, name: str) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:  # pragma: no cover - defensive
        raise ConfigError(f"{name} 必須是整數，收到 {value!r}") from exc


# ---------------------------------------------------------------------------
# 各區段設定
# ---------------------------------------------------------------------------


@dataclass
class SymbolConfig:
    underlying: str
    product: Optional[str] = None
    name: str = ""
    multiplier: float = 2000.0
    margin_rate: float = 0.162
    tick: Optional[float] = None
    last_trading_date: Optional[date] = None
    base_price: Optional[float] = None
    instrument: str = "stock"
    supports_night_session: bool = False

    def __post_init__(self) -> None:
        self.underlying = str(self.underlying).strip()
        if not self.underlying:
            raise ConfigError("symbols[].underlying 不可為空")
        if self.product is not None:
            self.product = str(self.product).strip().upper() or None
        self.name = self.name or self.underlying
        self.multiplier = _to_float(self.multiplier, 2000.0, "multiplier")
        self.margin_rate = _to_float(self.margin_rate, 0.162, "margin_rate")
        if self.multiplier <= 0:
            raise ConfigError(f"{self.underlying} multiplier 必須 > 0")
        if not 0 < self.margin_rate < 1:
            raise ConfigError(f"{self.underlying} margin_rate 必須介於 0 與 1")
        self.instrument = str(self.instrument).lower()
        if self.instrument not in _INSTRUMENT_CHOICES:
            raise ConfigError(f"{self.underlying} instrument 必須是 stock / etf / futures")


@dataclass
class SyntheticConfig:
    seed: int = 42
    base_price: float = 1500.0
    daily_vol: float = 0.018
    drift: float = 0.00002
    mean_reversion: float = 0.00003
    spread_ticks: float = 1.0


@dataclass
class ShioajiDataConfig:
    chunk_days: int = 29
    cache_dir: Optional[Path] = None


@dataclass
class DataConfig:
    source: str = "synthetic"
    csv_dir: Path = Path("data/bars")
    quality_gate: bool = True
    quality_min_score: float = 70.0
    stream_tick_stale_sec: float = 15.0
    stream_bar_stale_intervals: float = 2.5
    stream_halt_after_sec: float = 30.0
    stream_max_gaps: int = 3
    stream_max_duplicates: int = 1
    feature_stale_sec: float = 30.0
    feature_stale_bars: int = 3
    synthetic: SyntheticConfig = field(default_factory=SyntheticConfig)
    shioaji: ShioajiDataConfig = field(default_factory=ShioajiDataConfig)


@dataclass
class StrategyConfig:
    name: str = "ma_cross"
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class WalkForwardConfig:
    """Walk-forward 分析設定。

    流程：用 is_days 的樣本內資料做參數網格搜尋 → 用 oos_days 的樣本外資料驗證
    → 往前滾動 step_days，重複。最後把所有 OOS 段串成連續績效。
    """

    is_days: int = 40
    oos_days: int = 10
    step_days: int = 10
    objective: str = "sharpe"
    min_trades: int = 3
    warmup_days: int = 5
    anchored: bool = False
    grid: Dict[str, List[Any]] = field(
        default_factory=lambda: {"fast": [5, 10, 20], "slow": [20, 30, 60]}
    )

    def __post_init__(self) -> None:
        allowed = {
            "sharpe",
            "sortino",
            "calmar",
            "total_return",
            "profit_factor",
            "expectancy",
            "net_profit",
        }
        if self.objective not in allowed:
            raise ConfigError(f"walkforward.objective 必須是 {sorted(allowed)}")
        if self.is_days <= 0 or self.oos_days <= 0:
            raise ConfigError("walkforward.is_days / oos_days 必須 > 0")
        if self.step_days <= 0:
            raise ConfigError("walkforward.step_days 必須 > 0")
        if self.min_trades < 0 or self.warmup_days < 0:
            raise ConfigError("walkforward.min_trades / warmup_days 不可為負")


@dataclass
class RiskConfig:
    equity: float = 1_000_000.0
    risk_per_trade_pct: float = 0.01
    max_position_contracts: int = 3
    max_order_contracts: int = 10  # 單筆下單「硬上限」（broker 層強制，防 bug 爆量）
    sizing_mode: str = "risk"
    fixed_margin_pct: float = 0.20
    max_daily_loss_pct: float = 0.03
    max_margin_usage_pct: float = 0.5
    session_start: time = time(8, 50)
    session_end: time = time(13, 30)
    session_open_wait_min: int = 5
    entry_cutoff_min: int = 10
    flatten_at_close: bool = True
    rollover_days: int = 2
    price_limit_pct: float = 0.10
    default_stop_pct: float = 0.02
    account_reconcile_sec: float = 60.0
    account_block_on_stale: bool = True
    account_halt_on_margin_call: bool = True
    account_risk_indicator_halt: float = 0.0
    account_min_available_margin: float = 0.0

    def __post_init__(self) -> None:
        if self.equity <= 0:
            raise ConfigError("risk.equity 必須 > 0")
        for name in ("risk_per_trade_pct", "max_daily_loss_pct", "max_margin_usage_pct"):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ConfigError(f"risk.{name} 必須介於 0 與 1")
        if self.max_position_contracts <= 0:
            raise ConfigError("risk.max_position_contracts 必須 > 0")
        if self.sizing_mode not in ("risk", "fixed_margin"):
            raise ConfigError("risk.sizing_mode 必須是 risk 或 fixed_margin")
        if not 0 < self.fixed_margin_pct <= 1:
            raise ConfigError("risk.fixed_margin_pct 必須介於 0 與 1")
        if self.account_reconcile_sec < 0:
            raise ConfigError("risk.account_reconcile_sec 不可為負")
        if self.account_risk_indicator_halt < 0:
            raise ConfigError("risk.account_risk_indicator_halt 不可為負")


@dataclass
class CostConfig:
    fee_per_contract: float = 40.0
    tax_rate: float = 0.00002
    slippage_ticks: float = 1.0

    def __post_init__(self) -> None:
        if self.fee_per_contract < 0:
            raise ConfigError("costs.fee_per_contract 不可為負")
        if not 0 <= self.tax_rate < 0.01:
            raise ConfigError("costs.tax_rate 不合理")


@dataclass
class ExecutionConfig:
    bar_interval_min: int = 5
    order_timeout_sec: int = 30
    poll_interval_sec: float = 2.0
    session_open_wait_min: int = 5

    def __post_init__(self) -> None:
        if self.bar_interval_min <= 0:
            raise ConfigError("execution.bar_interval_min 必須 > 0")


@dataclass
class ShioajiConfig:
    simulation: bool = True
    production: bool = False
    api_key_env: str = "SJ_API_KEY"
    secret_key_env: str = "SJ_SEC_KEY"
    ca_path_env: str = "SJ_CA_PATH"
    ca_passwd_env: str = "SJ_CA_PASSWD"

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "")

    @property
    def secret_key(self) -> str:
        return os.environ.get(self.secret_key_env, "")

    @property
    def ca_path(self) -> str:
        return os.environ.get(self.ca_path_env, "")

    @property
    def ca_passwd(self) -> str:
        return os.environ.get(self.ca_passwd_env, "")


@dataclass
class LoggingConfig:
    level: str = "INFO"
    dir: Path = Path("logs")


@dataclass
class ReportConfig:
    dir: Path = Path("reports")


@dataclass
class Config:
    mode: str = "backtest"
    broker: str = "shioaji"
    symbols: List[SymbolConfig] = field(default_factory=list)
    data: DataConfig = field(default_factory=DataConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    walkforward: WalkForwardConfig = field(default_factory=WalkForwardConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    costs: CostConfig = field(default_factory=CostConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    shioaji: ShioajiConfig = field(default_factory=ShioajiConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    reports: ReportConfig = field(default_factory=ReportConfig)
    path: Optional[Path] = None

    # -- 便利屬性 ---------------------------------------------------------
    @property
    def primary_symbol(self) -> SymbolConfig:
        if not self.symbols:
            raise ConfigError("設定檔沒有任何交易標的")
        return self.symbols[0]

    def symbol(self, underlying: str) -> SymbolConfig:
        for item in self.symbols:
            if item.underlying == underlying:
                return item
        raise KeyError(f"unknown symbol: {underlying}")

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    @property
    def shioaji_simulation(self) -> bool:
        simulation = _shioaji_flag(self.shioaji.simulation, "simulation")
        production = _shioaji_flag(self.shioaji.production, "production")
        if simulation == production:
            raise ConfigError("shioaji.simulation 與 shioaji.production 必須恰有一項為 true")
        if self.mode == "paper" and not simulation:
            raise ConfigError("paper 模式只允許 Shioaji 模擬環境")
        return simulation

    def authorize_shioaji(self, *, confirm_live: bool = False) -> bool:
        """Check connection authorization and return the SDK's simulation flag."""
        simulation = self.shioaji_simulation
        if not simulation:
            if not self.is_live:
                raise ConfigError("拒絕登入：Shioaji 正式環境只允許 live 模式")
            if confirm_live is not True or os.environ.get("ENABLE_LIVE_TRADING", "").lower() != "true":
                raise ConfigError(
                    "拒絕登入：Shioaji 正式環境同時需要 --confirm-live 與 ENABLE_LIVE_TRADING=true"
                )
        return simulation

    def validate(self) -> List[str]:
        """回傳錯誤訊息清單；空清單代表通過。"""
        errors: List[str] = []
        if self.mode not in _MODE_CHOICES:
            errors.append(f"mode 必須是 {sorted(_MODE_CHOICES)}")
        if self.broker not in _BROKER_CHOICES:
            errors.append(f"broker 必須是 {sorted(_BROKER_CHOICES)}")
        if not self.symbols:
            errors.append("symbols 至少要有一個標的")
        if self.data.source not in _SOURCE_CHOICES:
            errors.append(f"data.source 必須是 {sorted(_SOURCE_CHOICES)}")
        seen = set()
        for sym in self.symbols:
            if sym.underlying in seen:
                errors.append(f"symbols 重複：{sym.underlying}")
            seen.add(sym.underlying)
        if self.mode in ("paper", "live") and self.data.source != "shioaji":
            errors.append("paper / live 模式必須使用 data.source: shioaji")
        try:
            _ = self.shioaji_simulation
        except ConfigError as exc:
            errors.append(str(exc))
        if self.risk.session_start >= self.risk.session_end:
            errors.append("risk.session_start 必須早於 session_end")
        return errors

    # -- 載入 -------------------------------------------------------------
    @classmethod
    def from_dict(cls, raw: Dict[str, Any], path: Optional[Path] = None) -> "Config":
        if not isinstance(raw, dict):
            raise ConfigError("設定檔最外層必須是 mapping")
        # A merged spread config must not silently fall back to the single-leg strategy.
        instrument = raw.get("instrument")
        if {"spread", "execution_policy", "sea_api"}.intersection(raw) or (
            isinstance(instrument, dict) and {"leg1", "leg2"}.intersection(instrument)
        ):
            raise ConfigError("價差專用設定不可由一般交易 CLI 使用；目前未支援成對 LIVE 執行")

        mode = str(_get(raw, "mode", "backtest")).strip().lower()
        broker = str(_get(raw, "broker", "shioaji")).strip().lower()

        symbols_raw = raw.get("symbols") or []
        if not isinstance(symbols_raw, list):
            raise ConfigError("symbols 必須是 list")
        symbols: List[SymbolConfig] = []
        for item in symbols_raw:
            if not isinstance(item, dict) or not item.get("underlying"):
                raise ConfigError(f"symbols 項目格式錯誤：{item!r}")
            last_td = _to_date(item.get("last_trading_date"))
            symbols.append(
                SymbolConfig(
                    underlying=item["underlying"],
                    product=item.get("product"),
                    name=str(item.get("name") or ""),
                    multiplier=item.get("multiplier", 2000.0),
                    margin_rate=item.get("margin_rate", 0.162),
                    tick=float(item["tick"]) if item.get("tick") else None,
                    last_trading_date=last_td,
                    base_price=float(item["base_price"]) if item.get("base_price") else None,
                    instrument=str(item.get("instrument", "stock")),
                    supports_night_session=_to_bool(item.get("supports_night_session"), False),
                )
            )

        data_raw = raw.get("data") or {}
        syn_raw = data_raw.get("synthetic") or {}
        sj_data_raw = data_raw.get("shioaji") or {}
        synthetic = SyntheticConfig(
            seed=_to_int(syn_raw.get("seed"), 42, "data.synthetic.seed"),
            base_price=_to_float(syn_raw.get("base_price"), 1500.0, "base_price"),
            daily_vol=_to_float(syn_raw.get("daily_vol"), 0.018, "daily_vol"),
            drift=_to_float(syn_raw.get("drift"), 0.00002, "drift"),
            mean_reversion=_to_float(
                syn_raw.get("mean_reversion"), 0.00003, "mean_reversion"
            ),
            spread_ticks=_to_float(syn_raw.get("spread_ticks"), 1.0, "spread_ticks"),
        )
        cache_dir = sj_data_raw.get("cache_dir")
        data = DataConfig(
            source=str(data_raw.get("source", "synthetic")).strip().lower(),
            csv_dir=Path(data_raw.get("csv_dir") or "data/bars"),
            quality_gate=_to_bool(data_raw.get("quality_gate"), True),
            quality_min_score=_to_float(data_raw.get("quality_min_score"), 70.0, "data.quality_min_score"),
            stream_tick_stale_sec=_to_float(data_raw.get("stream_tick_stale_sec"), 15.0, "data.stream_tick_stale_sec"),
            stream_bar_stale_intervals=_to_float(data_raw.get("stream_bar_stale_intervals"), 2.5, "data.stream_bar_stale_intervals"),
            stream_halt_after_sec=_to_float(data_raw.get("stream_halt_after_sec"), 30.0, "data.stream_halt_after_sec"),
            stream_max_gaps=_to_int(data_raw.get("stream_max_gaps"), 3, "data.stream_max_gaps"),
            stream_max_duplicates=_to_int(data_raw.get("stream_max_duplicates"), 1, "data.stream_max_duplicates"),
            feature_stale_sec=_to_float(data_raw.get("feature_stale_sec"), 30.0, "data.feature_stale_sec"),
            feature_stale_bars=_to_int(data_raw.get("feature_stale_bars"), 3, "data.feature_stale_bars"),
            synthetic=synthetic,
            shioaji=ShioajiDataConfig(
                chunk_days=_to_int(sj_data_raw.get("chunk_days"), 29, "chunk_days"),
                cache_dir=Path(cache_dir) if cache_dir else None,
            ),
        )
        if data.shioaji.chunk_days > 29:
            raise ConfigError("data.shioaji.chunk_days 不可超過 29（Shioaji 單次上限 30 天）")

        strategy_raw = raw.get("strategy") or {}
        strategy = StrategyConfig(
            name=str(strategy_raw.get("name", "ma_cross")),
            params=dict(strategy_raw.get("params") or {}),
        )

        wf_raw = raw.get("walkforward") or {}
        grid_raw = wf_raw.get("grid") or {}
        grid: Dict[str, List[Any]] = {}
        for key, value in dict(grid_raw).items():
            grid[str(key)] = list(value) if isinstance(value, (list, tuple)) else [value]
        walkforward = WalkForwardConfig(
            is_days=_to_int(wf_raw.get("is_days"), 40, "walkforward.is_days"),
            oos_days=_to_int(wf_raw.get("oos_days"), 10, "walkforward.oos_days"),
            step_days=_to_int(wf_raw.get("step_days"), 10, "walkforward.step_days"),
            objective=str(wf_raw.get("objective") or "sharpe").lower(),
            min_trades=_to_int(wf_raw.get("min_trades"), 3, "walkforward.min_trades"),
            warmup_days=_to_int(wf_raw.get("warmup_days"), 5, "walkforward.warmup_days"),
            anchored=_to_bool(wf_raw.get("anchored"), False),
            grid=grid or WalkForwardConfig().grid,
        )

        risk_raw = raw.get("risk") or {}
        risk = RiskConfig(
            equity=_to_float(risk_raw.get("equity"), 1_000_000.0, "risk.equity"),
            risk_per_trade_pct=_to_float(
                risk_raw.get("risk_per_trade_pct"), 0.01, "risk_per_trade_pct"
            ),
            max_position_contracts=_to_int(
                risk_raw.get("max_position_contracts"), 3, "max_position_contracts"
            ),
            sizing_mode=str(risk_raw.get("sizing_mode") or "risk").lower(),
            fixed_margin_pct=_to_float(
                risk_raw.get("fixed_margin_pct"), 0.20, "fixed_margin_pct"
            ),
            max_daily_loss_pct=_to_float(
                risk_raw.get("max_daily_loss_pct"), 0.03, "max_daily_loss_pct"
            ),
            max_margin_usage_pct=_to_float(
                risk_raw.get("max_margin_usage_pct"), 0.5, "max_margin_usage_pct"
            ),
            session_start=_to_time(risk_raw.get("session_start"), time(8, 50)),
            session_end=_to_time(risk_raw.get("session_end"), time(13, 30)),
            session_open_wait_min=_to_int(
                risk_raw.get("session_open_wait_min"), 5, "session_open_wait_min"
            ),
            entry_cutoff_min=_to_int(
                risk_raw.get("entry_cutoff_min"), 10, "entry_cutoff_min"
            ),
            flatten_at_close=_to_bool(risk_raw.get("flatten_at_close"), True),
            rollover_days=_to_int(risk_raw.get("rollover_days"), 2, "rollover_days"),
            price_limit_pct=_to_float(
                risk_raw.get("price_limit_pct"), 0.10, "price_limit_pct"
            ),
            default_stop_pct=_to_float(
                risk_raw.get("default_stop_pct"), 0.02, "default_stop_pct"
            ),
            account_reconcile_sec=_to_float(
                risk_raw.get("account_reconcile_sec"), 60.0, "account_reconcile_sec"
            ),
            account_block_on_stale=_to_bool(
                risk_raw.get("account_block_on_stale"), True
            ),
            account_halt_on_margin_call=_to_bool(
                risk_raw.get("account_halt_on_margin_call"), True
            ),
            account_risk_indicator_halt=_to_float(
                risk_raw.get("account_risk_indicator_halt"), 0.0,
                "account_risk_indicator_halt",
            ),
            account_min_available_margin=_to_float(
                risk_raw.get("account_min_available_margin"), 0.0,
                "account_min_available_margin",
            ),
        )

        costs_raw = raw.get("costs") or {}
        costs = CostConfig(
            fee_per_contract=_to_float(
                costs_raw.get("fee_per_contract"), 40.0, "fee_per_contract"
            ),
            tax_rate=_to_float(costs_raw.get("tax_rate"), 0.00002, "tax_rate"),
            slippage_ticks=_to_float(costs_raw.get("slippage_ticks"), 1.0, "slippage_ticks"),
        )

        exec_raw = raw.get("execution") or {}
        execution = ExecutionConfig(
            bar_interval_min=_to_int(exec_raw.get("bar_interval_min"), 5, "bar_interval_min"),
            order_timeout_sec=_to_int(exec_raw.get("order_timeout_sec"), 30, "order_timeout_sec"),
            poll_interval_sec=_to_float(exec_raw.get("poll_interval_sec"), 2.0, "poll_interval_sec"),
            session_open_wait_min=_to_int(exec_raw.get("session_open_wait_min"), 5, "wait"),
        )

        sj_raw = raw.get("shioaji", {})
        if not isinstance(sj_raw, dict):
            raise ConfigError("shioaji 必須是 mapping")
        shioaji = ShioajiConfig(
            simulation=_shioaji_flag(sj_raw.get("simulation", True), "simulation"),
            production=_shioaji_flag(sj_raw.get("production", False), "production"),
            api_key_env=str(sj_raw.get("api_key_env") or "SJ_API_KEY"),
            secret_key_env=str(sj_raw.get("secret_key_env") or "SJ_SEC_KEY"),
            ca_path_env=str(sj_raw.get("ca_path_env") or "SJ_CA_PATH"),
            ca_passwd_env=str(sj_raw.get("ca_passwd_env") or "SJ_CA_PASSWD"),
        )

        logging_raw = raw.get("logging") or {}
        logging_cfg = LoggingConfig(
            level=str(logging_raw.get("level") or "INFO").upper(),
            dir=Path(logging_raw.get("dir") or "logs"),
        )
        reports_raw = raw.get("reports") or {}
        reports = ReportConfig(dir=Path(reports_raw.get("dir") or "reports"))

        return cls(
            mode=mode,
            broker=broker,
            symbols=symbols,
            data=data,
            strategy=strategy,
            walkforward=walkforward,
            risk=risk,
            costs=costs,
            execution=execution,
            shioaji=shioaji,
            logging=logging_cfg,
            reports=reports,
            path=path,
        )

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        config_path = Path(path)
        if not config_path.exists():
            raise ConfigError(f"找不到設定檔：{config_path}")
        text = config_path.read_text(encoding="utf-8")
        # 支援 ${ENV_VAR} 展開（主要用於路徑；API 金鑰請用 .env）
        text = os.path.expandvars(text)
        try:
            raw = yaml.safe_load(text) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"YAML 解析失敗：{exc}") from exc
        cfg = cls.from_dict(raw, path=config_path)
        errors = cfg.validate()
        if errors:
            raise ConfigError("設定檔驗證失敗：\n- " + "\n- ".join(errors))
        return cfg

    def summary(self) -> str:
        lines = [
            f"mode={self.mode} source={self.data.source} "
            f"strategy={self.strategy.name} interval={self.execution.bar_interval_min}m",
            f"equity={self.risk.equity:,.0f} symbols="
            + ", ".join(f"{s.underlying}({s.product or 'auto'})" for s in self.symbols),
        ]
        return " | ".join(lines)

    def to_summary_dict(self) -> Dict[str, Any]:
        """給 journal / dashboard 用的結構化設定摘要（只放可公開的參數）。"""
        return {
            "mode": self.mode,
            "data_source": self.data.source,
            "data": {
                "source": self.data.source,
                "csv_dir": str(self.data.csv_dir),
                "quality_gate": self.data.quality_gate,
                "quality_min_score": self.data.quality_min_score,
            },
            "strategy": {
                "name": self.strategy.name,
                "params": dict(self.strategy.params),
            },
            "symbols": [
                {
                    "underlying": symbol.underlying,
                    "product": symbol.product,
                    "name": symbol.name,
                    "multiplier": symbol.multiplier,
                    "margin_rate": symbol.margin_rate,
                }
                for symbol in self.symbols
            ],
            "risk": {
                "equity": self.risk.equity,
                "risk_per_trade_pct": self.risk.risk_per_trade_pct,
                "max_position_contracts": self.risk.max_position_contracts,
                "max_daily_loss_pct": self.risk.max_daily_loss_pct,
                "max_margin_usage_pct": self.risk.max_margin_usage_pct,
                "session_start": self.risk.session_start.strftime("%H:%M"),
                "session_end": self.risk.session_end.strftime("%H:%M"),
                "flatten_at_close": self.risk.flatten_at_close,
            },
            "costs": {
                "fee_per_contract": self.costs.fee_per_contract,
                "tax_rate": self.costs.tax_rate,
                "slippage_ticks": self.costs.slippage_ticks,
            },
            "execution": {"bar_interval_min": self.execution.bar_interval_min},
            "shioaji": {
                "simulation": self.shioaji.simulation,
                "production": self.shioaji.production,
            },
        }
