"""建立 3 腿 live broker（TXF Shioaji + TWN/MTWN SOR）。

供 monitor_spread.py 的 live 下單分支使用；實際啟動需 L3 開三道鎖
（production:true＋mode=live＋--confirm-live＋ENABLE_LIVE_TRADING=true）。
"""
from __future__ import annotations

from typing import Tuple

from ..config import Config
from .base import Broker
from .shioaji import ShioajiBroker, ShioajiSession
from .sor import SorBroker


def build_live_brokers(shioaji_config_path: str, sor_config_path: str) -> Tuple[Broker, Broker, Broker]:
    """建立並回傳 (txf_broker, twn_broker, mtwn_broker)。

    - TXF：ShioajiBroker（需 production config + confirm_live 登入）。
    - TWN/MTWN：SorBroker（spf-twn/config.json 的 SOR 帳密）。
    """
    config = Config.load(shioaji_config_path)
    config.mode = "live"
    # fail-closed：production 未開就拒絕，避免「TXF 模擬 + TWN/MTWN 真單」的單腿曝險
    if config.shioaji_simulation:
        raise BrokerError("LIVE 需 shioaji.production=true；否則 TXF 模擬而 TWN/MTWN 真單，會形成單腿曝險")
    session = ShioajiSession(config).connect(confirm_live=True)
    txf = ShioajiBroker(session, config)
    twn = SorBroker(sor_config_path, env="prod")
    mtwn = SorBroker(sor_config_path, env="prod")
    return txf, twn, mtwn
