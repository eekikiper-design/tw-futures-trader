from datetime import date

from tw_futures.intel.catalog import (
    DataCatalog,
    build_entries_from_swagger,
    local_entries,
)


def test_build_entries_from_swagger_and_classify():
    swagger = {
        "paths": {
            "/exchangeReport/MI_INDEX": {
                "get": {
                    "tags": ["證券交易"],
                    "summary": "每日收盤行情-大盤統計資訊",
                    "responses": {
                        "200": {
                            "schema": {
                                "properties": {
                                    "指數": {"type": "string", "description": "名稱"},
                                    "收盤指數": {"type": "string", "description": "收盤"},
                                }
                            }
                        }
                    },
                }
            },
            "/indicesReport/MI_5MINS_HIST": {
                "get": {
                    "tags": ["指數"],
                    "summary": "發行量加權股價指數歷史資料",
                }
            },
        }
    }
    entries = build_entries_from_swagger(swagger, today=date(2026, 11, 15))
    by_id = {e.dataset_id: e for e in entries}
    assert by_id["exchangeReport.MI_INDEX"].history_mode == "snapshot"
    assert by_id["indicesReport.MI_5MINS_HIST"].history_mode == "history"
    assert len(by_id["exchangeReport.MI_INDEX"].fields) == 2


def test_local_entries_include_t86():
    ids = {e.dataset_id for e in local_entries()}
    assert "twse.t86" in ids
    assert "local.bars" in ids


def test_catalog_search_and_show(tmp_path):
    swagger = {
        "paths": {
            "/fund/MI_QFIIS_cat": {
                "get": {
                    "tags": ["證券交易"],
                    "summary": "集中市場外資及陸資投資類股持股比率表",
                }
            }
        }
    }
    entries = build_entries_from_swagger(swagger) + local_entries()
    catalog = DataCatalog(tmp_path)
    catalog.write(entries)
    results = catalog.search("外資")
    assert any(r["dataset_id"] == "fund.MI_QFIIS_cat" for r in results)
    entry = catalog.show("twse.t86")
    assert entry is not None
    assert entry["history_mode"] == "date-query"
