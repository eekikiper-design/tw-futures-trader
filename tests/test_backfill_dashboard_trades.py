import io
import zipfile

import pytest

from scripts import backfill_dashboard_trades as backfill


def archive(member, *rows):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr(member, "\n".join(rows))
    return output.getvalue()


def test_snapshot_uses_physical_date_exact_contract_and_last_execution():
    txf = archive(
        "Daily_2026_12_18.csv",
        "20261217,TX ,202701 ,174959,38965,2",
        "20261217,TX ,202701 ,174902,38960,2",
        "20261217,TX ,202701 ,175059,38974,2",
        "20261217,TX ,202701 ,175059,38975,2",
        "20261218,TX ,202701 ,174959,99999,2",
        "20261217,TX ,202702 ,174959,99999,2",
        "20261217,TX ,202701/202702 ,174959,99999,2",
    )
    twn = archive(
        "WEBPXTICK_DT-20261217.csv",
        "TWN,F,Z,2026,0,20261217,174950,3329.25,T,1",
        "TWN,F,Z,2026,0,20261217,175052,3330,T,2",
        "MTWN,F,Z,2026,0,20261217,174959,9999,T,1",
        "TWN,F,Z,2026,0,20261217,174959,9999,A,1",
        "TWN,F,Z,2026,0,20261218,174959,9999,T,1",
        "TWN,F,F,2027,0,20261217,174959,9999,T,1",
    )

    result = backfill.snapshot(txf, twn)

    assert result["kind"] == "official_trade_close"
    assert result["minute_label"] == "start"
    assert result["sources"]["txf"]["url"] == backfill.TXF_URL
    assert result["sources"]["twn"]["url"] == backfill.TWN_URL
    bars = result["bars"]
    assert [b["ts"] for b in bars] == [
        "2026-12-17T17:49:00+08:00", "2026-12-17T17:50:00+08:00",
    ]
    assert [(b["txf_close"], b["twn_close"]) for b in bars] == [(38965, 3329.25), (38975, 3330)]
    assert [(b["txf_trade_records"], b["twn_trade_records"]) for b in bars] == [(2, 1), (2, 1)]


def test_missing_trade_pair_does_not_replace_existing_snapshot(monkeypatch, tmp_path):
    txf = archive("Daily_2026_12_18.csv", "20261217,TX,202701,174959,38965,2")
    twn = archive("WEBPXTICK_DT-20261217.csv", "TWN,F,Z,2026,0,20261217,174950,3329.25,T,1")
    target = tmp_path / "dashboard_backfill.json"
    target.write_text("previous", encoding="utf-8")
    monkeypatch.setattr(backfill, "TARGET", target)
    monkeypatch.setattr(backfill, "fetch_archive", {backfill.TXF_URL: txf, backfill.TWN_URL: twn}.__getitem__)

    with pytest.raises(ValueError, match="missing paired exchange trades.*1750"):
        backfill.snapshot(txf, twn)
    assert backfill.main() == 1
    assert target.read_text(encoding="utf-8") == "previous"
