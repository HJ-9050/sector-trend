import numpy as np
import pandas as pd
import pytest

from indicators import quadrant, snapshot


def make_prices(days: int = 300) -> tuple[pd.DataFrame, pd.Series]:
    idx = pd.bdate_range("2025-01-01", periods=days)
    t = np.arange(days)
    prices = pd.DataFrame({
        "Stijger": 100 * 1.002 ** t,       # rustig omhoog
        "Daler": 100 * 0.999 ** t,         # rustig omlaag
        "Vlak": 100 + np.sin(t / 5),       # zijwaarts
    }, index=idx)
    bench = pd.Series(100 * 1.0005 ** t, index=idx)
    return prices, bench


def test_snapshot_ranks_rising_sector_first():
    prices, bench = make_prices()
    snap = snapshot(prices, bench)
    assert list(snap.index) == ["Stijger", "Vlak", "Daler"]
    assert list(snap["rang"]) == [1, 2, 3]


def test_snapshot_trend_filter():
    prices, bench = make_prices()
    snap = snapshot(prices, bench)
    assert bool(snap.loc["Stijger", "boven_200d"]) is True
    assert bool(snap.loc["Daler", "boven_200d"]) is False


def test_snapshot_momentum_12_1_value():
    prices, bench = make_prices()
    snap = snapshot(prices, bench)
    expected = 1.002 ** (252 - 21) - 1
    assert snap.loc["Stijger", "mom_12_1"] == pytest.approx(expected, rel=1e-9)


def test_snapshot_skips_sector_with_too_little_history():
    prices, bench = make_prices()
    prices["Nieuw"] = np.nan
    prices.iloc[-50:, prices.columns.get_loc("Nieuw")] = 100.0
    snap = snapshot(prices, bench)
    assert "Nieuw" not in snap.index


@pytest.mark.parametrize("rs, mom, expected", [
    (101, 101, "leidend"), (101, 99, "verzwakkend"),
    (99, 99, "achterblijvend"), (99, 101, "verbeterend"),
])
def test_quadrant(rs, mom, expected):
    assert quadrant(rs, mom) == expected


def test_snapshot_rs_6m_and_3y():
    prices, bench = make_prices(800)
    snap = snapshot(prices, bench)
    assert snap.loc["Stijger", "rs_6m"] == pytest.approx((1.002 / 1.0005) ** 126 - 1, rel=1e-9)
    assert snap.loc["Daler", "rs_6m"] < 0
    assert snap.loc["Stijger", "ret_3j"] == pytest.approx(1.002 ** 756 - 1, rel=1e-9)


def test_snapshot_3y_missing_when_history_short():
    prices, bench = make_prices(300)
    assert snapshot(prices, bench)["ret_3j"].isna().all()
