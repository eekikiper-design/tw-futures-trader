---
name: hard-constraints
description: 把「正確做法」寫成「寫錯就不可能通過」的硬約束（確定性檢查／Lint／架構重新設計），取代「靠提示詞祈求 AI 寫好」。源自 Lauren Tan《All Code Is Slop》信任金字塔。Use when 盤點程式碼品質、加資料或程式檢核、防 agent 犯錯重演、上防呆/護欄、code quality、lint、deterministic check、guardrail、防呆、硬約束。
whenToUse: 要幫自動化交易／agent 系統加「防錯」機制、盤點哪些地方能上硬約束、或要把一次 bug 修正「鎖死」成確定性檢查時。
---

# 硬約束（Hard Constraints）

把「正確做法」鎖死在系統裡，不賭 AI 自覺。

## 核心原則（Lauren Tan 信任金字塔，4 層，愈下層約束愈強）

```text
▉ 最上層：人工審查（最後防線，不是主要手段）
▉ 文件說明（documentation）
▉ 驗證（verification）── 確定性檢查，跑不過就擋
▉ 最底層：程式碼庫設計 + 靜態分析（最強約束）
```

關鍵句：

```text
「靠提示詞叫 AI『下次注意』＝賭 AI 自覺，守不住底線，必須上硬手段。」
「每一次糾錯，都要變成一個 deterministic check。」
「註釋會過期、編譯器無法強制；用 Lint 規則取代。」
「某 API 總被誤用 → 重新設計 API，從架構上消除誤用。」
「程式碼庫 = Agent 的記憶，會記住每個 bug 重複上演。」
```

## 盤點清單（哪裡能上硬約束）

逐層檢查，從「最強約束」往下：

```text
① 程式碼庫設計 / 架構
   - 分層是否清楚？跨層導入是否該禁止？
   - 有無「一個欄位兩種語意」的坑（例：進場/出場共用同一個欄位）？
   - 狀態機是否可能到「非法狀態」？能不能用型別/結構杜絕？

② 靜態分析（Lint / 型別）
   - ruff（Python lint）、mypy（型別）裝了沒？進 CI 了沒？
   - 有沒有「規則寫進 lint」取代「寫在註釋/文件」？

③ 驗證（確定性檢查）
   - 每個「資料來源／輸出」有沒有檢核腳本，跑不過就擋（exit 非 0）？
   - 每個「bug 修正」有沒有變成「自動檢查」而非「下次注意」？

④ 文件說明
   - 有沒有 skill / 文件記錄「正確做法」（當作 agent 的記憶）？
```

## 快速用法（可直接複製執行）

```bash
# 檢核資料完整性（跑不過 exit=1）
python scripts/verify_twn_data.py --days 10

# 執行監督（方向/平倉/停損）
python scripts/supervise_spread.py

# live vs 回測比對
python scripts/compare_live_backtest.py

# 測試
PYTHONPATH=src python -m pytest tests/ -q

# 加 Lint（還沒裝時）
pip install ruff mypy
ruff check scripts/ src/          # 靜態檢查
mypy src/                          # 型別檢查
```

## tw-futures-trader 專案實例（已上 / 待加）

### 已上的硬約束 ✅

```text
verify_twn_data.py   → 富台指夜盤完整性檢核（抓完資料必須 PASS）
supervise_spread.py  → 執行監督（建倉方向 vs Z 符號、平倉、停損）
compare_live_backtest.py → live vs 回測績效比對
watchdog_spread.py   → 心跳監控（停滯告警）
CSV header 自動重建   → 從架構上消除「欄位錯位」
paper 事件驅動記錄    → 監控出場時直接寫入，不再靠 daily 偵測漏記
```

### 待加的硬約束 ⏳（盤點結果）

```text
1. 靜態分析：ruff + mypy 未裝（目前只有 pytest）
2. 自動測試未納入排程（66 個測試檔，但沒有定期跑）
3. 成本不一致：backtest 扣 6bp、paper 沒扣 → 應統一
4. position.json 的 entry 欄位「進場/出場共用」→ 語意混淆，應拆開
```

## 失敗處理

- 0 筆檢查擋到 → 先查是「真的錯」還是「檢查太嚴」，不要直接拿掉檢查。
- 加了 lint 一堆錯 → 分批修，先 `ruff check --fix` 自動修，再手動修型別。
- 想要「下次注意」的衝動 → 停，問自己：這能不能變成「跑不過就擋」的檢查？
