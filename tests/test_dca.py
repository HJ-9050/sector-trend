import numpy as np
import pandas as pd
import pytest

from dca import bench_dca, bolero_fee, choose_buys, run_dca

TOB, SPREAD = 0.0012, 0.0005


@pytest.mark.parametrize("order, market, fee", [
    (200, "euronext", 2.5), (250, "euronext", 2.5), (500, "euronext", 5), (1000, "duitsland", 5),
    (2000, "euronext", 7.5), (2000, "duitsland", 15), (3000, "euronext", 15), (12000, "euronext", 30),
    (60000, "euronext", 50), (12000, "duitsland", 60),
])
def test_bolero_fee(order, market, fee):
    assert bolero_fee(order, market) == fee


def test_choose_buys_takes_best_beating_acwi():
    rel = np.array([0.05, -0.1, 0.2, 0.01])
    assert choose_buys(rel, np.zeros(4), total=1, order=1, m=2, cap=1.0) == [2, 0]


def test_choose_buys_skips_sector_at_cap_and_excluded():
    rel = np.array([0.05, -0.1, 0.2, 0.01])
    values = np.array([0.0, 0.0, 4.0, 0.0])
    assert choose_buys(rel, values, total=11.0, order=1.0, m=1, cap=0.4) == [0]
    assert choose_buys(rel, np.zeros(4), 1, 1, m=1, cap=1.0, allowed=[True, True, False, True]) == [0]


def test_choose_buys_empty_when_nothing_beats_acwi():
    assert choose_buys(np.array([-0.1, -0.2]), np.zeros(2), 1, 1, m=2, cap=1.0) == []


def flat_market(months=40):
    idx = pd.date_range("2018-01-31", periods=months, freq="ME")
    p = pd.Series(100 * 1.01 ** np.arange(months), index=idx)
    return pd.DataFrame({"A": p, "B": p, "C": p}), p


def kw(**extra):
    base = dict(amount=500, every=1, market="euronext", tob=TOB, spread=SPREAD, start=12)
    base.update(extra)
    return base


def test_identical_sectors_put_everything_in_acwi():
    prices, bench = flat_market()
    res = run_dca(prices, bench, n=6, m=1, cap=1.0, **kw())
    ref = bench_dca(bench, **kw())
    assert res["value"].iloc[-1] == pytest.approx(ref["value"].iloc[-1])
    assert res["sector_values"].iloc[-1].sum() == 0


def test_fee_and_tax_per_order():
    prices, bench = flat_market()
    ref = bench_dca(bench, **kw())
    months = len(bench) - 12
    assert ref["costs_paid"] == pytest.approx(months * (5 + 500 * (TOB + SPREAD)))
    assert ref["orders"] == months


def test_every_three_months_bundles_orders_and_keeps_cash():
    _, bench = flat_market()
    ref = bench_dca(bench, **kw(every=3))
    months = len(bench) - 12
    assert ref["orders"] == -(-months // 3)
    assert ref["costs_paid"] < bench_dca(bench, **kw())["costs_paid"]
    assert ref["invested"].iloc[-1] == months * 500


def test_twr_equals_index_without_costs():
    _, bench = flat_market()
    ref = bench_dca(bench, **kw(tob=0, spread=0, market="geen"))
    expected = bench.iloc[12:] / bench.iloc[12]
    assert ref["twr"].to_numpy() == pytest.approx(expected.to_numpy())


def winner_market(months=60):
    idx = pd.date_range("2018-01-31", periods=months, freq="ME")
    t = np.arange(months)
    prices = pd.DataFrame({"Win": 100 * 1.03 ** t, "Mid": 100 * 1.01 ** t, "Lag": 100 * 0.995 ** t}, index=idx)
    bench = 100 * 1.01 ** pd.Series(t, index=idx)
    return prices, bench


def test_winner_gets_contributions_until_cap_then_acwi():
    prices, bench = winner_market()
    res = run_dca(prices, bench, n=6, m=1, cap=0.3, **kw())
    buys = res["buys"]
    assert buys[0] == []
    assert ["Win"] in buys and [] in buys[1:]
    assert all(b in ([], ["Win"]) for b in buys)
    assert (res["sector_values"]["Win"] / res["value"]).max() <= 0.3 + 0.03


def test_excluded_sector_is_never_bought():
    prices, bench = winner_market()
    res = run_dca(prices, bench, n=6, m=1, cap=1.0, no_buy=("Win",), **kw())
    assert all("Win" not in b for b in res["buys"])


def test_never_sells():
    prices, bench = winner_market()
    res = run_dca(prices, bench, n=3, m=2, cap=0.5, **kw(every=2))
    assert (res["units"].diff().dropna() >= -1e-12).all().all()


def test_no_lookahead():
    prices, bench = winner_market()
    base = run_dca(prices, bench, n=6, m=2, cap=0.4, **kw())
    bumped = prices.copy()
    bumped.iloc[-1, 2] *= 5
    after = run_dca(bumped, bench, n=6, m=2, cap=0.4, **kw())
    assert base["buys"][:-1] == after["buys"][:-1]
    pd.testing.assert_series_equal(base["value"].iloc[:-1], after["value"].iloc[:-1])
