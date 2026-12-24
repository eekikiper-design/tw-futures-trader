"""保證金口數邏輯測試（LIVE 口數，與 PAPER 分開）。"""
import pytest

from tw_futures.margin_sizing import size_position, unit_margin


def test_unit_margin_includes_safety_buffer():
    # 1 TXF(40萬) + 1 TWN(50萬) + 8 MTWN(5萬) = 130萬；50% 緩衝 → 195萬
    assert unit_margin(400_000, 500_000, 50_000, 0.5) == 1_950_000


def test_size_position_one_and_two_units():
    # 用顯式保證金（與預設值脫鉤）：1 TXF(40萬) + 1 TWN(50萬) + 8 MTWN(5萬) = 130萬；50% 緩衝 → 195萬/單位
    args = dict(txf_margin=400_000, twn_margin=500_000, mtwn_margin=50_000)
    r1 = size_position(1_956_000, **args)
    assert r1.units == 1
    assert (r1.txf_qty, r1.twn_qty, r1.mtwn_qty) == (1, 1, 8)
    # 390 萬 → 2 單位
    r2 = size_position(3_900_000, **args)
    assert r2.units == 2
    assert (r2.txf_qty, r2.twn_qty, r2.mtwn_qty) == (2, 2, 16)


def test_default_margins_reflect_2026_12_official():
    # 2026-12-22 官方：TXF 70.1萬、TWN US$12,210×33.13≈40.45萬、MTWN US$1,210×33.13≈4.01萬
    um = unit_margin(701_000, 404_517, 40_087, 0.5)
    assert um == pytest.approx(2_139_319.5, abs=1)


def test_insufficient_margin_gives_zero_units():
    r = size_position(1_000_000)  # 少於每單位（預設 2026-12 數字下 ≈214 萬）→ 0 單位
    assert r.units == 0 and r.txf_qty == 0


def test_lower_buffer_allows_more_units():
    # 35% 緩衝（壓力下限）→ 每單位 175.5 萬，195 萬 → 1 單位（仍只 1）
    r = size_position(1_956_000, txf_margin=400_000, twn_margin=500_000,
                      mtwn_margin=50_000, safety_buffer=0.35)
    assert r.unit_margin == 1_755_000
    assert r.units == 1
