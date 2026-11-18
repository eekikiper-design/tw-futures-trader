import tw_futures.limits as limits


def test_position_limit_contracts(tmp_path):
    p = tmp_path / "position_limit_equity.csv"
    p.write_text("Contract,Tier,StockName,StockCode,StockFuturesFlag,StockOptionsFlag,Individual,institution_proprietary,MarketMaker\nCA,1,南亞,1303,Y,Y,8000,24000,60000\n", encoding="utf-8")
    limits._LOADED = False
    limits._CACHE = {}
    assert limits.position_limit_contracts("1303", 2000, path=p) == 4


def test_missing_file_none(tmp_path):
    limits._LOADED = False
    limits._CACHE = {}
    assert limits.position_limit_contracts("9999", 2000, path=tmp_path / "missing.csv") is None
