# Model Routing Policy

> 日期：2026-11-17 ｜ 版本：1.04.0

## 1. 目前可用路由

```text
deepseek-account/deepseek-flash   # 排程 agent 預設
deepseek-account/deepseek-v4-pro  # 對話框可切換 + subagent 可指定
```

現況：

- 本互動 session 已切換為 **deepseek-v4-pro**
- subagent 可指定 `provider=deepseek-account, model=deepseek-v4-pro`
- 排程 agent 仍用 default `deepseek-flash`
- 我仍不未經同意修改 profile

## 2. 何時應該用 Pro

只在「高判斷價值、低重複性」的工作使用：

| 情境 | 用 Pro？ | 理由 |
|---|---|---|
| 架構/解耦/ADR 設計 | ✅ | 邊界與取捨需要長上下文 |
| 獨立 Red Team 審查 | ✅ | 要找 leakage、過擬合、邏輯漏洞 |
| 跨文件研究綜整 | ✅ | 多份 findings/KG/決策 |
| Live go/no-go、資安、法遵 | ✅ | 高風險、不可逆 |
| 跨層 debugging | ✅ | 需要推理多個模組 |
| 每日 Data/Ops/Risk 檢查 | ❌ | 確定性腳本，flash 足夠 |
| Paper Signal | ❌ | 固定 pipeline |
| 文件格式/簡單整理 | ❌ | flash 足夠 |
| 大量重複實驗 | ❌ | 成本/延遲不划算 |

## 3. 建議路由模式

```text
Lead / routine        → deepseek-flash
Research Executor     → deepseek-flash
Red Team Reviewer     → deepseek-v4-pro（若可用）
Architecture Review   → deepseek-v4-pro（若可用）
Live/Security Review  → deepseek-v4-pro（若可用）
```

Pro 只做「審查/設計/判斷」，不取代 deterministic scripts。

## 4. 啟用方式

需要：

1. 在 DSH profile 的 provider/model route 加入 `deepseek-v4-pro`
2. 確認 `list_subagent_models` 看得到
3. 用 subagent 的 `provider` / `model` override 指定
4. Lead 彙整結果

不要在未授權時假裝使用 Pro。

## 5. 成本與延遲護欄

- Pro 只用於 review/architecture，不用於每日排程
- 每次 Pro 呼叫要有明確輸出契約
- 不因 Pro 較強就重跑已完成的 deterministic 實驗
- 若 Pro 不可用，標記「未升級審查」，不要靜默降級

## 6. 目前狀態

```text
V4-Pro: available（dialog + subagent）
Current interactive session: deepseek-v4-pro
Scheduled agents default: deepseek-flash
Policy: enabled
```

## 7. 下一步

若要啟用：

- V4-Pro 用於互動式 review / architecture / live 決策
- 排程 Data/Ops/Risk/Paper 維持 flash
- Red Team 若要升級，可用 subagent 指定 v4-pro
