import numpy as np
import pandas as pd
import pytest

from dca import bench_dca, choose_buys, run_dca


def test_choose_buys_takes_best_beating_acwi():
    rel = np.array([0.05, -0.1, 0.2, 0.01])
    assert choose_buys(rel, values=np.zeros(4), total=0, contribution=1, m=2, cap=1.0) == [2, 0]


def test_choose_buys_skips_sector_at_cap():
    rel = np.array([0.05, -0.1, 0.2, 0.01])
    values = np.array([0.0, 0.0, 4.0, 0.0])  # sector 2 = 4 van 10
    buys = choose_buys(rel, values, total=10.0, contribution=1.0, m=1, cap=0.4)
    assert buys == [0]  # 2 zou boven 40% komen, dus de volgende beste


def test_choose_buys_empty_when_nothing_beats_acwi():
    assert choose_buys(np.array([-0.1, -0.2]), np.zeros(2), 0, 1, m=2, cap=1.0) == []


def flat_market(months=40):
    idx = pd.date_range("2018-01-31", periods=months, freq="ME")
    p = pd.Series(100 * 1.01 ** np.arange(months), index=idx)
    return pd.DataFrame({"A": p, "B": p, "C": p}), p


def test_identical_sectors_put_everything_in_acwi():
    prices, bench = flat_market()
    res = run_dca(prices, bench, n=6, m=1, cap=1.0, cost_rate=0.0027, start=12)
    ref = bench_dca(bench, cost_rate=0.0027, start=12)
    assert res["value"].iloc[-1] == pytest.approx(ref["value"].iloc[-1])
    assert res["sector_values"].iloc[-1].sum() == 0


def test_bench_dca_time_weighted_return_equals_index_without_costs():
    _, bench = flat_market()
    ref = bench_dca(bench, cost_rate=0.0, start=12)
    expected = bench.iloc[12:] / bench.iloc[12]
    assert ref["twr"].to_numpy() == pytest.approx(expected.to_numpy())
    assert ref["invested"].iloc[-1] == len(bench) - 12


def winner_market(months=60):
    idx = pd.date_range("2018-01-31", periods=months, freq="ME")
    t = np.arange(months)
    prices = pd.DataFrame({"Win": 100 * 1.03 ** t, "Mid": 100 * 1.01 ** t, "Lag": 100 * 0.995 ** t}, index=idx)
    bench = 100 * 1.01 ** pd.Series(t, index=idx)
    return prices, bench


def test_winner_gets_contributions_until_cap_then_acwi():
    prices, bench = winner_market()
    res = run_dca(prices, bench, n=6, m=1, cap=0.3, cost_rate=0.0, start=12)
    buys = res["buys"]
    assert buys[0] == []  # lege portefeuille: 1 sector zou 100% worden, dus ACWI
    assert ["Win"] in buys and [] in buys[1:]  # afwisselend Win en ACWI rond het maximum
    assert all(b in ([], ["Win"]) for b in buys)  # Mid evenaart ACWI, Lag blijft achter
    weight = res["sector_values"]["Win"] / res["value"]
    assert weight.max() <= 0.3 + 0.03  # alleen koersstijging duwt hem er licht boven


def test_never_sells():
    prices, bench = winner_market()
    res = run_dca(prices, bench, n=3, m=2, cap=0.5, cost_rate=0.001, start=12)
    units = res["units"]
    assert (units.diff().dropna() >= -1e-12).all().all()


def test_costs_only_on_purchases_and_equal_per_euro():
    prices, bench = flat_market()
    a = run_dca(prices, bench, n=6, m=1, cap=1.0, cost_rate=0.01, start=12)
    assert a["costs_paid"] == pytest.approx(0.01 * a["invested"].iloc[-1])


def test_no_lookahead():
    prices, bench = winner_market()
    base = run_dca(prices, bench, n=6, m=2, cap=0.4, cost_rate=0.001, start=12)
    bumped = prices.copy()
    bumped.iloc[-1, 2] *= 5
    after = run_dca(bumped, bench, n=6, m=2, cap=0.4, cost_rate=0.001, start=12)
    assert base["buys"][:-1] == after["buys"][:-1]
    pd.testing.assert_series_equal(base["value"].iloc[:-1], after["value"].iloc[:-1])
