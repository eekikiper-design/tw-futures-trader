# Release Checklist

> 日期：2026-11-18

## 每次進版

```bash
make release
# 或
./scripts/release.sh
```

## 腳本做的事

1. 讀 `tw_futures.__version__`
2. 更新 README 頂端版本
3. 更新 `data/manifest.json`
4. 跑 `make validate`（config/data/gap/settlement/baseline/stress）
5. commit → tag → push → `gh release create --generate-notes`

## 手動流程（無 gh 時）

1. 改 `src/tw_futures/__init__.py` 與 `pyproject.toml` 版本
2. 更新 README 頂端版本 + changelog
3. `make validate`
4. commit + tag + push
5. GitHub 建 release

## 注意

- 不要在 release 前遺漏 README 頂端版本
- `data/manifest.json` 由 `build_data_manifest.py` 產生
- secret 不入 git；`.env*` 已忽略
