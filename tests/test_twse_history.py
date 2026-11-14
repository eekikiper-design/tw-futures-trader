from datetime import date

import pandas as pd

from tw_futures.intel import T86HistoryDownloader
from tw_futures.intel.twse import InstitutionalFlow, TwseRateLimited
from tw_futures.research import SectorConfig, SectorMember, SectorRegistry


def registry():
    return SectorRegistry([
        SectorConfig(
            sector_id="semi",
            name="半導體",
            leaders=["2330"],
            members=[SectorMember("2330", "台積電"), SectorMember("2454", "聯發科")],
            twse_index="半導體類指數",
        )
    ])


class FakeClient:
    def __init__(self):
        self.calls = []
        self.fail_days = set()

    def institutional(self, day):
        self.calls.append(day)
        if day in self.fail_days:
            raise RuntimeError("holiday")
        return [
            InstitutionalFlow(day, "2330", "台積電", 100, 20, 5, 125),
            InstitutionalFlow(day, "2454", "聯發科", 50, -10, 0, 40),
            InstitutionalFlow(day, "9999", "非成分", 1, 1, 1, 3),
        ]


def close_series():
    idx = pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04"])
    return {
        "2330": pd.Series([1000.0, 1010.0, 1020.0], index=idx),
        "2454": pd.Series([1200.0, 1210.0, 1220.0], index=idx),
    }


def test_download_is_resumable(tmp_path):
    client = FakeClient()
    downloader = T86HistoryDownloader(client, registry(), tmp_path, sleep_sec=0)
    summary = downloader.download(date(2026, 11, 2), date(2026, 11, 4))
    assert summary.downloaded == ["2026-11-02", "2026-11-03", "2026-11-04"]
    assert len(client.calls) == 3
    assert (tmp_path / "t86" / "2026-11-02.csv").exists()

    summary2 = downloader.download(date(2026, 11, 2), date(2026, 11, 4))
    assert summary2.skipped == ["2026-11-02", "2026-11-03", "2026-11-04"]
    assert len(client.calls) == 3


def test_consolidate_and_sector_flows(tmp_path):
    downloader = T86HistoryDownloader(FakeClient(), registry(), tmp_path, sleep_sec=0)
    downloader.download(date(2026, 11, 2), date(2026, 11, 4))
    all_path = downloader.consolidate()
    frame = pd.read_csv(all_path)
    assert len(frame) == 6  # 3 days x 2 sector members
    assert "9999" not in set(frame.symbol)

    flows_path = downloader.build_sector_flows(close_series())
    flows = pd.read_csv(flows_path)
    assert len(flows) == 3
    row = flows[flows.date == "2026-11-02"].iloc[0]
    assert row.total_net_shares == 165
    assert row.net_value == 125 * 1000 + 40 * 1200


def test_failed_day_is_recorded_and_continues(tmp_path):
    client = FakeClient()
    client.fail_days.add(date(2026, 11, 3))
    downloader = T86HistoryDownloader(client, registry(), tmp_path, sleep_sec=0)
    summary = downloader.download(date(2026, 11, 2), date(2026, 11, 4))
    assert "2026-11-03" in summary.failed
    assert "2026-11-04" in summary.downloaded


def test_waf_rate_limit_stops_batch(tmp_path):
    class WafClient:
        def __init__(self):
            self.calls = 0

        def institutional(self, day):
            self.calls += 1
            raise TwseRateLimited("WAF blocked")

    client = WafClient()
    downloader = T86HistoryDownloader(client, registry(), tmp_path, sleep_sec=0)
    summary = downloader.download(date(2026, 11, 2), date(2026, 11, 6))
    assert summary.stopped_reason
    assert client.calls == 1
    assert len(summary.failed) == 1
