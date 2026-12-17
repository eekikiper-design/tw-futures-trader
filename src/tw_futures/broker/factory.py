"""券商選擇器（factory）：把「永豐/凱基 二選一」收斂到這裡。

呼叫端只依賴 `make_broker()`，不直接 import 具體券商（ShioajiBroker/KgiBroker）。
換券商 = 改 `name` 參數（未來改 config 的 `broker` 欄位），不必改引擎/daemon。

用法：
    broker = make_broker(config, session)                 # 依 name 預設 shioaji
    broker = make_broker(config, session, name="kgi")     # 未來凱基
    broker = make_broker(config, paper=True)              # 模擬
"""

from __future__ import annotations

from typing import Optional

from .base import Broker
from .paper import PaperBroker

# 支援的券商名（未來凱基接好後，加 KgiBroker 即可，不用改呼叫端）
BROKER_CHOICES = ("shioaji", "kgi")


def make_broker(
    config,
    session=None,
    *,
    name: str = "shioaji",
    paper: bool = False,
) -> Broker:
    """建立券商。

    - ``paper=True`` → PaperBroker（模擬，不需連線）。
    - ``name="shioaji"`` → ShioajiBroker（需已登入 session）。
    - ``name="kgi"`` → KgiBroker（未來，尚未實作）。
    """
    if paper:
        return PaperBroker(config.risk.equity, config.costs)

    if name == "shioaji":
        from .shioaji import ShioajiBroker

        if session is None:
            raise ValueError("ShioajiBroker 需要已登入的 session")
        return ShioajiBroker(session, config)

    if name == "kgi":
        # 未來：實作 KgiBroker(Broker) 後，在此 return KgiBroker(session, config)。
        raise NotImplementedError("KgiBroker 尚未實作（凱基券商，待接）")

    raise ValueError(f"不支援的券商：{name}（可選 {BROKER_CHOICES}）")
