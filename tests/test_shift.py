import numpy as np
import pandas as pd
import pytest

from shift import acwi_weights, apply_swaps, run_shift

A = np.array([0.5, 0.3, 0.2])


def test_swap_from_neutral_goes_to_floor():
    w, traded = apply_swaps(A.copy(), A, np.array([-0.1, 0.2, 0.05]), k=1, floor=0.5)
    assert w == pytest.approx([0.25, 0.55, 0.2])
    assert traded == pytest.approx(0.5)  # 0,25 verkocht + 0,25 gekocht


def test_swap_from_overweight_goes_back_to_neutral_first():
    w, _ = apply_swaps(np.array([0.6, 0.2, 0.2]), A, np.array([-0.1, 0.2, 0.0]), k=1, floor=0.5)
    assert w == pytest.approx([0.5, 0.3, 0.2])


def test_seller_at_floor_is_skipped_for_next_laggard():
    w, _ = apply_swaps(np.array([0.25, 0.55, 0.2]), A, np.array([-0.2, 0.1, -0.05]), k=1, floor=0.5)
    assert w == pytest.approx([0.25, 0.65, 0.1])


def test_two_swaps_pair_worst_with_best():
    a = np.array([0.4, 0.3, 0.2, 0.1])
    rel = np.array([-0.3, -0.1, 0.2, 0.4])
    w, _ = apply_swaps(a.copy(), a, rel, k=2, floor=0.0)
    # slechtste (0) naar beste (3), tweede slechtste (1) naar tweede beste (2)
    assert w == pytest.approx([0.0, 0.0, 0.5, 0.5])


def test_no_swap_without_a_sector_beating_acwi():
    w, traded = apply_swaps(A.copy(), A, np.array([-0.1, -0.2, -0.05]), k=3, floor=0.0)
    assert w == pytest.approx(A)
    assert traded == 0


def test_floor_100_only_unwinds_overweight():
    w, traded = apply_swaps(A.copy(), A, np.array([-0.1, 0.2, 0.05]), k=1, floor=1.0)
    assert w == pytest.approx(A)
    assert traded == 0


def market(months=72, seed=0):
    idx = pd.date_range("2018-01-31", periods=months, freq="ME")
    rng = np.random.default_rng(seed)
    prices = pd.DataFrame({f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0.004 * i, 0.04, months)))
                           for i in range(5)}, index=idx)
    w_now = pd.Series([0.4, 0.25, 0.15, 0.12, 0.08], index=prices.columns)
    bench = (acwi_weights(prices, w_now).iloc[0] / prices.iloc[0] * prices).sum(axis=1)
    return prices, bench, w_now


def test_acwi_weights_end_at_today_and_follow_prices():
    prices, _, w_now = market()
    a = acwi_weights(prices, w_now)
    assert np.allclose(a.sum(axis=1), 1)
    assert a.iloc[-1].to_numpy() == pytest.approx(w_now.to_numpy())
    # buy-and-hold: gewicht x koersrendement blijft evenredig
    ratio = (a.iloc[0] / prices.iloc[0]) / (a.iloc[-1] / prices.iloc[-1])
    assert np.allclose(ratio / ratio.iloc[0], 1)


def test_identical_sectors_never_trade_and_track_benchmark():
    idx = pd.date_range("2018-01-31", periods=40, freq="ME")
    p = pd.Series(100 * 1.01 ** np.arange(40), index=idx)
    prices = pd.DataFrame({"A": p, "B": p, "C": p})
    a = acwi_weights(prices, pd.Series([0.5, 0.3, 0.2], index=prices.columns))
    res = run_shift(prices, p, a,
                    k=2, n=6, step=1, floor=0.0, cost_rate=0.01)
    assert res["costs_paid"] == 0
    assert res["equity"].iloc[-1] == pytest.approx(p.iloc[-1] / p.iloc[res["start"]])


def test_weights_sum_to_one():
    # Het minimum geldt bij verkopen (zie apply_swaps-tests); tussen twee stappen kan
    # een gewicht door koersbewegingen nog onder het minimum zakken.
    prices, bench, w_now = market()
    res = run_shift(prices, bench, acwi_weights(prices, w_now), k=2, n=3, step=1, floor=0.3, cost_rate=0.0027)
    assert np.allclose(res["weights"].sum(axis=1), 1)
    assert (res["weights"] >= 0).all().all()


def test_costs_reduce_value():
    prices, bench, w_now = market()
    free = run_shift(prices, bench, acwi_weights(prices, w_now), k=1, n=6, step=1, floor=0.0, cost_rate=0.0)
    paid = run_shift(prices, bench, acwi_weights(prices, w_now), k=1, n=6, step=1, floor=0.0, cost_rate=0.0147)
    assert paid["equity"].iloc[-1] < free["equity"].iloc[-1]
    assert paid["costs_paid"] > 0


def test_step_length_limits_trading_months():
    prices, bench, w_now = market()
    res = run_shift(prices, bench, acwi_weights(prices, w_now), k=1, n=6, step=3, floor=0.0, cost_rate=0.0)
    w = res["weights"]
    changed = (w.diff().abs().sum(axis=1) > 1e-12)
    # alleen drift tussen stappen; echte wissels enkel op stapmaanden
    trades = res["trade_months"]
    assert all((i - res["start"]) % 3 == 0 for i in trades)
    assert changed.any()


def test_no_lookahead():
    # De ACWI-gewichten liggen vast (zelfde invoer); een koerssprong in de laatste maand
    # mag niets veranderen aan waarde of gewichten daarvoor.
    prices, bench, w_now = market()
    a = acwi_weights(prices, w_now)
    base = run_shift(prices, bench, a, k=2, n=3, step=1, floor=0.2, cost_rate=0.001)
    bumped = prices.copy()
    bumped.iloc[-1, 0] *= 5
    after = run_shift(bumped, bench, a, k=2, n=3, step=1, floor=0.2, cost_rate=0.001)
    pd.testing.assert_series_equal(base["equity"].iloc[:-1], after["equity"].iloc[:-1])
    pd.testing.assert_frame_equal(base["weights"].iloc[:-1], after["weights"].iloc[:-1])
