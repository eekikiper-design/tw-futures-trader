# ADR 0001：Modular Monolith + Ports/Adapters

- 狀態：Accepted
- 日期：2026-11-16

## 背景
專案是單機 Python；目前 scripts/src 邊界模糊、資料格式不一致、config 分散。

## 決策
採 modular monolith；用 ports/adapters 分離：
- domain 純模型
- ports 介面
- adapters data/broker/storage
- research/portfolio/execution/presentation/ops 分層

不採微服務，避免維運成本。

## 後果
- 需要逐步把 scripts 共用邏輯搬回 src
- 需要 canonical data contracts
- 需要 read model 供 dashboard
- 可保持單機部署與測試速度
