#!/usr/bin/env python3
"""測試 Futu OpenAPI 抓富台指（TWNMAIN-SG）報價。"""

from futu import OpenQuoteContext, RET_OK

codes = ["SG.TWNMAIN", "SG.TWN", "SG.TWNCON"]
q = OpenQuoteContext(host="127.0.0.1", port=11111)
try:
    for code in codes:
        ret, data = q.get_stock_quote([code])
        if ret == RET_OK and len(data) > 0:
            r = data.iloc[0]
            print(f"✅ {code}: 最新 {r['last_price']} 昨收 {r['prev_close_price']} "
                  f"高 {r['high_price']} 低 {r['low_price']} 更新 {r['update_time']}")
        else:
            print(f"❌ {code}: 無資料（ret={ret}, {data}）")
finally:
    q.close()
