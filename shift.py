"""Schuifstrategie: gewicht stap voor stap verschuiven van zwakke naar sterke sectoren.

Regel (afgesproken op 20 december 2026):
- Start: alle sectoren op hun gewicht in ACWI.
- Elke tijdstap (`step` maanden) hoogstens `k` wissels. Per wissel:
  * verkoper = slechtste sector over `n` maanden tegenover ACWI, die achterbleef
    en nog boven zijn minimum (`floor` x ACWI-gewicht) staat;
  * staat de verkoper boven zijn ACWI-gewicht, dan zakt hij naar dat gewicht,
    anders naar zijn minimum;
  * het vrijgekomen gewicht gaat naar de beste sector over `n` maanden die het
    beter deed dan ACWI (de k-de verkoper naar de k-de koper).
- Kosten: `cost_rate` per verhandelde euro, bij verkoop en bij aankoop.

Deze Python-versie is de referentie: shift.js op de pagina moet hetzelfde uitkomen
(check_shift.mjs controleert dat in elke run).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12
N_MAX = 12  # langste terugblik van de slider; bepaalt de gemeenschappelijke start

# Engelse sectornamen uit de iShares-holdings -> namen op de pagina
HOLDINGS_NAMES = {
    "Information Technology": "Informatietechnologie",
    "Health Care": "Gezondheidszorg",
    "Financials": "Financials",
    "Consumer Discretionary": "Duurzame consumptie",
    "Consumer Staples": "Basisconsumptie",
    "Industrials": "Industrie",
    "Energy": "Energie",
    "Materials": "Materialen",
    "Utilities": "Nutsbedrijven",
    "Communication": "Communicatiediensten",
    "Real Estate": "Vastgoed",
}


def to_monthly(daily: pd.DataFrame | pd.Series):
    """Laatste koers van elke maand."""
    return daily.groupby(daily.index.to_period("M")).last().set_axis(
        daily.groupby(daily.index.to_period("M")).tail(1).index)


def acwi_weights(prices: pd.DataFrame, w_now: pd.Series) -> pd.DataFrame:
    """Benaderde sectorgewichten van ACWI in het verleden.

    De huidige gewichten worden teruggerekend met de koers van elke sector
    (alsof de index elke sector gewoon aanhield): a_i(t) ~ w_i(nu) x P_i(t) / P_i(nu).
    """
    w = w_now.reindex(prices.columns).fillna(0.0)
    raw = prices.mul(w / prices.iloc[-1], axis=1)
    return raw.div(raw.sum(axis=1), axis=0)


def apply_swaps(w: np.ndarray, a: np.ndarray, rel: np.ndarray, k: int, floor: float):
    """Voert hoogstens k wissels uit. Geeft (nieuwe gewichten, verhandeld deel) terug."""
    w = w.copy()
    order = np.argsort(rel, kind="stable")
    sellers = [i for i in order if rel[i] < 0 and w[i] > floor * a[i] + EPS]
    buyers = [i for i in order[::-1] if rel[i] > 0]
    traded = 0.0
    for s, b in zip(sellers[:k], buyers[:k]):
        target = a[s] if w[s] > a[s] + EPS else floor * a[s]
        amount = w[s] - target
        w[s] = target
        w[b] += amount
        traded += 2 * amount
    return w, traded


def run_shift(prices: pd.DataFrame, bench: pd.Series, acwi: pd.DataFrame,
              k: int, n: int, step: int, floor: float, cost_rate: float,
              start: int = N_MAX) -> dict:
    """Maandelijkse simulatie vanaf maandindex `start`. Prijzen: maandslotkoersen."""
    P = prices.to_numpy(dtype=float)
    B = bench.reindex(prices.index).to_numpy(dtype=float)
    A = acwi.reindex(prices.index).to_numpy(dtype=float)
    w = A[start].copy()
    value, costs = 1.0, 0.0
    equity, weights, trades = [1.0], [w.copy()], []
    for i in range(start + 1, len(P)):
        growth = w * (P[i] / P[i - 1])
        value *= growth.sum()
        w = growth / growth.sum()
        if (i - start) % step == 0:
            rel = (P[i] / P[i - n]) / (B[i] / B[i - n]) - 1
            w, traded = apply_swaps(w, A[i], rel, k, floor)
            if traded > 0:
                cost = value * traded * cost_rate
                costs += cost
                value -= cost
                trades.append(i)
        equity.append(value)
        weights.append(w.copy())
    idx = prices.index[start:]
    return {
        "start": start,
        "equity": pd.Series(equity, index=idx),
        "weights": pd.DataFrame(weights, index=idx, columns=prices.columns),
        "acwi": acwi.iloc[start:],
        "costs_paid": costs,
        "trade_months": trades,
    }


def prepare(prices_daily: pd.DataFrame, bench_daily: pd.Series, holdings_weights: dict):
    """Maanddata vanaf de eerste maand waarin alle sectoren en de benchmark koersen hebben."""
    pm = to_monthly(prices_daily)
    bm = to_monthly(bench_daily).reindex(pm.index)
    ok = pm.notna().all(axis=1) & bm.notna()
    first = ok.idxmax()
    pm, bm = pm.loc[first:].ffill(), bm.loc[first:].ffill()
    w_now = pd.Series({HOLDINGS_NAMES.get(s, s): v for s, v in holdings_weights.items()})
    w_now = w_now.reindex(pm.columns).fillna(0.0)
    if w_now.sum() <= 0:  # geen holdings: gelijke gewichten als noodoplossing
        w_now[:] = 1.0
    w_now = w_now / w_now.sum()
    return pm, bm, acwi_weights(pm, w_now), w_now


def export_data(pm: pd.DataFrame, bm: pd.Series, acwi: pd.DataFrame, costs: dict, cut: str) -> dict:
    return {
        "dates": [d.strftime("%Y-%m-%d") for d in pm.index],
        "sectors": list(pm.columns),
        "prices": [[float(x) for x in pm[c]] for c in pm.columns],
        "bench": [float(x) for x in bm],
        "acwi": [[float(x) for x in acwi[c]] for c in acwi.columns],
        "start": N_MAX,
        "costs": costs,
        "cut": cut,
    }


REFERENCE_COMBOS = [
    (1, 6, 1, 0.5), (2, 3, 1, 0.0), (3, 12, 3, 0.3), (5, 1, 6, 1.0), (1, 9, 2, 0.0), (4, 6, 1, 0.8),
]


def export_reference(pm, bm, acwi, cost_rate: float) -> list[dict]:
    out = []
    for k, n, step, floor in REFERENCE_COMBOS:
        r = run_shift(pm, bm, acwi, k, n, step, floor, cost_rate)
        out.append({"k": k, "n": n, "step": step, "floor": floor, "cost_rate": cost_rate,
                    "equity": [float(x) for x in r["equity"]], "costs_paid": r["costs_paid"]})
    return out
