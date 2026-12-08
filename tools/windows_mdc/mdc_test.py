# -*- coding: utf-8 -*-
"""永豐期貨 MDC 行情 API 測試（Windows 專用）。

用途：驗證三件事
  1. 能不能用帳號登入
  2. 列出交易所清單
  3. 訂閱富台指（SGX）即時價

用法（在 Windows 上）：
  1. 解壓縮 spf_python_api.zip 到一個資料夾
  2. 把本檔案放到「跟 PyMdcClient.py 同一層」
  3. 填下面的 HOST / USER / PWD
  4. 開命令提示字元：python mdc_test.py
"""
import asyncio

import PyMdcClient as mdc
from PyMdcQuote import MdcQuotation

# ===================== 改成你的登入資訊 =====================
HOST = "127.0.0.1:0"          # 永豐期貨行情主機位址（跟營業員拿，格式 ip:port）
USER = "你的帳號"
PWD = "你的密碼"
# =========================================================

# 富台指候選代碼（會逐一嘗試訂閱，哪個有報價就是哪個）
CANDIDATES = [
    ("SGX", "STWN.2612"),   # 2026/12 合約
    ("SGX", "STWN.2701"),   # 2027/01 合約
    ("SGX", "STWN.2702"),   # 2027/02 合約
    ("SGX", "TWN.2612"),    # 另一種代碼猜測
]


async def main():
    def on_realtime(quote: MdcQuotation):
        print(f"⚡即時 {quote.exchange}.{quote.commodity} | "
              f"價={quote.price} 量={quote.volume} 漲跌={quote.diff_rate:.2%}")

    def on_snapshot(quote: MdcQuotation):
        print(f"📸快照 {quote.exchange}.{quote.commodity} | "
              f"價={quote.price} 量={quote.volume}")

    client = mdc.MdcClient(on_realtime_quote=on_realtime, on_snapshot_quote=on_snapshot)

    ok = await client.connect(HOST, USER, PWD)
    print(f"\n登入結果: {'✅ 成功' if ok else '❌ 失敗'}")
    if not ok:
        print("→ 檢查 HOST/USER/PWD。若帳密不對，可能需跟永豐期貨申請「行情 API 帳密」")
        return

    print("\n查詢交易所 + 商品清單（commodity_request）...")
    client.commodity_request()
    await asyncio.sleep(5)   # 等 commodity_response 印出交易所清單

    print("\n嘗試訂閱富台指候選代碼...")
    for exch, code in CANDIDATES:
        print(f"  訂閱 {exch}.{code} ...")
        client.quotation_subscribe(exch, [code])

    print("\n等待即時報價 30 秒（有富台指價就會印出來）...")
    await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())
