# Research Reviews

## 2026-11-16 B1/B2

- 審查者：self-review（尚未獨立 subagent）
- [x] 事前假設與門檻
- [x] 單一變數（MA 與 TSMOM 分開）
- [x] shift 1 日
- [x] OOS 只跑一次
- [x] 成本/roll
- [ ] leave-one-market-out
- [ ] 10 bps 成本
- [ ] PBO/DSR
- 判定：B1 NO-GO；B2 NEEDS-MORE

## 2026-11-16 B2=42 robustness

- 審查者：self-review
- [x] 成本 2/5/10
- [x] leave-one-market-out
- [x] 分年
- [ ] PBO/DSR
- 判定：NO-GO
- 理由：未達 +0.15、TX/TF 依賴

## 2026-11-16 A1 inverse-vol

- 審查者：self-review
- [x] 單一變數（權重）
- [x] OOS 一次
- [x] 成本 2/5/10
- [x] leave-one-out
- [ ] PBO/DSR
- 判定：NEEDS-MORE

## 2026-11-16 B6 spot confirmation

- 審查者：self-review
- [x] 單一 filter 變數
- [x] OOS 一次
- [x] threshold 鄰近
- [ ] 成本 5/10 bps
- [ ] PBO/DSR
- 判定：NO-GO
- 理由：非單調、報酬下降、現貨資料非全市場

## 2026-11-16 C2 ATR stop

- 審查者：self-review
- [x] 單一 overlay
- [x] OOS 一次
- [ ] 成本 5/10
- [ ] PBO/DSR
- 判定：REJECT
- 理由：Sharpe 下降、MDD 變大

## 2026-11-16 D1 Donchian exit

- 審查者：self-review
- [x] 預先註冊值 10/30/40
- [x] OOS 一次
- [x] 成本 5/10
- [x] leave-one-out（exit5）
- [ ] PBO/DSR
- 判定：CONDITIONAL / NEEDS-MORE
- 風險：exit5 是事後探索值、無平原

## 2026-11-16 D1 exit5 PBO/DSR

- 審查者：self-review
- [x] walk-forward 四折
- [x] PBO/DSR
- [ ] 獨立 Red Team
- [ ] pre-registered replication
- 判定：CONDITIONAL
- 風險：exit5 是事後探索值；PBO 可能因高度相關而偏樂觀
