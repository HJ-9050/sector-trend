import numpy as np
import pandas as pd
import pytest

from backtest import choose_holdings, metrics, run_backtest


def snap_of(order, below=(), lagging=()):
    """Mini-snapshot in rangvolgorde; `below` onder hun 200d, `lagging` 6 maanden slechter dan ACWI."""
    return pd.DataFrame({"rang": range(1, len(order) + 1),
                         "boven_200d": [s not in below for s in order],
                         "rs_6m": [-0.02 if s in lagging else 0.03 for s in order]}, index=order)


def test_choose_starts_with_top3():
    assert choose_holdings(snap_of(list("ABCDEF")), []) == ["A", "B", "C"]


def test_choose_keeps_holding_within_buffer():
    # C zakt naar rang 5: blijft, want pas eruit buiten top 5
    held = choose_holdings(snap_of(list("ABDEC F".replace(" ", ""))), ["A", "B", "C"])
    assert held == ["A", "B", "C"]


def test_choose_drops_holding_outside_buffer():
    held = choose_holdings(snap_of(list("ABDEFC")), ["A", "B", "C"])
    assert held == ["A", "B", "D"]


def test_choose_drops_holding_below_200d():
    # B valt weg; D (rang 4) komt er niet in, want instappen vraagt een top-3-plaats
    held = choose_holdings(snap_of(list("ABCDEF"), below={"B"}), ["A", "B", "C"])
    assert held == ["A", "C"]


def test_choose_leaves_slot_empty_when_nothing_qualifies():
    held = choose_holdings(snap_of(list("ABCDEF"), below=set("BCDEF")), [])
    assert held == ["A"]


def test_choose_requires_6m_outperformance_to_enter():
    held = choose_holdings(snap_of(list("ABCDEF"), lagging={"B"}), [])
    assert held == ["A", "C"]


def test_choose_keeps_holding_that_lags_acwi_over_6m():
    # verkopen gebeurt niet op de 6-maandenvoorwaarde
    held = choose_holdings(snap_of(list("ABCDEF"), lagging={"B"}), ["A", "B", "C"])
    assert held == ["A", "B", "C"]


def test_metrics_on_known_series():
    idx = pd.date_range("2020-01-31", periods=25, freq="ME")
    eq = pd.Series(1.01 ** np.arange(25), index=idx)
    eq.iloc[12] = eq.iloc[11] * 0.8  # tijdelijke dip van 20%
    m = metrics(eq)
    assert m["cagr"] == pytest.approx(1.01 ** 12 - 1, rel=1e-6)
    assert m["max_drawdown"] == pytest.approx(-0.2, rel=1e-6)


def make_market(days=900):
    idx = pd.bdate_range("2020-01-01", periods=days)
    t = np.arange(days)
    rng = np.random.default_rng(0)
    prices = pd.DataFrame({
        f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0.0002 * i, 0.008, days))) for i in range(6)
    }, index=idx)
    bench = prices.mean(axis=1)
    return prices, bench


def test_backtest_costs_reduce_return():
    prices, bench = make_market()
    free = run_backtest(prices, bench, cost_rate=0.0)
    costly = run_backtest(prices, bench, cost_rate=0.0132)
    assert costly["equity"].iloc[-1] < free["equity"].iloc[-1]
    assert free["turnover_per_year"] > 0


def test_backtest_weights_sum_to_one():
    prices, bench = make_market()
    res = run_backtest(prices, bench, cost_rate=0.001)
    sums = res["weights"].sum(axis=1)
    assert np.allclose(sums, 1.0)


def test_backtest_has_no_lookahead():
    # Een sprong in de laatste maand mag de selectie van die maand niet beïnvloeden.
    prices, bench = make_market()
    base = run_backtest(prices, bench, cost_rate=0.0)["weights"]
    bumped = prices.copy()
    bumped.iloc[-5:, 0] *= 3
    after = run_backtest(bumped, bench, cost_rate=0.0)["weights"]
    pd.testing.assert_frame_equal(base.iloc[:-1], after.iloc[:-1])
