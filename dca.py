"""Inlegstrategie: elke maand hetzelfde bedrag beleggen, nooit verkopen.

Regel (afgesproken op 24 december 2026):
- Elke maand 1 eenheid inleg.
- De inleg gaat gelijk verdeeld naar de beste `m` sectoren over `n` maanden tegenover
  ACWI, als ze het beter deden dan ACWI en de aankoop hen niet boven `cap` van de
  portefeuille brengt (dan schuift de beurt naar de volgende beste).
- Wat niet naar een sector gaat, gaat naar ACWI.
- Kosten `cost_rate` per gekochte euro (beurstaks + spread + makelaarsloon); verkopen gebeurt nooit.
Vergelijking: elke maand hetzelfde bedrag in ACWI, met dezelfde kosten.

Referentie voor web/dca.js; check_shift.mjs controleert dat beide hetzelfde uitkomen.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from shift import N_MAX

EPS = 1e-12


def choose_buys(rel: np.ndarray, values: np.ndarray, total: float, contribution: float,
                m: int, cap: float) -> list[int]:
    """Indexen van de sectoren die deze maand inleg krijgen, beste eerst."""
    order = sorted(range(len(rel)), key=lambda i: (-rel[i], i))
    part = contribution / m
    out = []
    for i in order:
        if len(out) >= m or rel[i] <= 0:
            break
        if (values[i] + part) / (total + contribution) <= cap + EPS:
            out.append(i)
    return out


def run_dca(prices: pd.DataFrame, bench: pd.Series, n: int, m: int, cap: float,
            cost_rate: float, start: int = N_MAX) -> dict:
    P = prices.to_numpy(dtype=float)
    B = bench.reindex(prices.index).to_numpy(dtype=float)
    S = P.shape[1]
    units = np.zeros(S)
    bench_units = 0.0
    costs, invested, twr = 0.0, 0.0, 1.0
    rows_value, rows_twr, rows_inv, rows_units, rows_secval, buys_log = [], [], [], [], [], []
    prev_after = None
    for i in range(start, len(P)):
        values = units * P[i]
        total = values.sum() + bench_units * B[i]
        if prev_after is not None and prev_after > 0:
            twr *= total / prev_after
        rel = (P[i] / P[i - n]) / (B[i] / B[i - n]) - 1
        buys = choose_buys(rel, values, total, 1.0, m, cap)
        net = 1.0 - cost_rate
        for s in buys:
            units[s] += (net / m) / P[i, s]
        bench_units += (net * (m - len(buys)) / m) / B[i]
        costs += cost_rate
        invested += 1.0
        after = (units * P[i]).sum() + bench_units * B[i]
        prev_after = after
        rows_value.append(after)
        rows_twr.append(twr)
        rows_inv.append(invested)
        rows_units.append(units.copy())
        rows_secval.append(units * P[i])
        buys_log.append([prices.columns[s] for s in buys])
    idx = prices.index[start:]
    return {
        "value": pd.Series(rows_value, index=idx),
        "twr": pd.Series(rows_twr, index=idx),
        "invested": pd.Series(rows_inv, index=idx),
        "units": pd.DataFrame(rows_units, index=idx, columns=prices.columns),
        "sector_values": pd.DataFrame(rows_secval, index=idx, columns=prices.columns),
        "acwi_value": pd.Series([v - sv.sum() for v, sv in zip(rows_value, rows_secval)], index=idx),
        "buys": buys_log,
        "costs_paid": costs,
    }


def bench_dca(bench: pd.Series, cost_rate: float, start: int = N_MAX) -> dict:
    """Elke maand 1 eenheid in ACWI."""
    B = bench.to_numpy(dtype=float)
    units, invested, twr, prev_after = 0.0, 0.0, 1.0, None
    vals, twrs, invs = [], [], []
    for i in range(start, len(B)):
        total = units * B[i]
        if prev_after is not None and prev_after > 0:
            twr *= total / prev_after
        units += (1.0 - cost_rate) / B[i]
        invested += 1.0
        prev_after = units * B[i]
        vals.append(prev_after)
        twrs.append(twr)
        invs.append(invested)
    idx = bench.index[start:]
    return {"value": pd.Series(vals, index=idx), "twr": pd.Series(twrs, index=idx),
            "invested": pd.Series(invs, index=idx)}


DCA_COMBOS = [(6, 1, 1.0), (3, 2, 0.4), (12, 3, 0.25), (1, 1, 0.15), (9, 2, 0.6)]


def export_reference(pm: pd.DataFrame, bm: pd.Series, cost_rate: float) -> list[dict]:
    out = []
    for n, m, cap in DCA_COMBOS:
        r = run_dca(pm, bm, n, m, cap, cost_rate)
        out.append({"kind": "dca", "n": n, "m": m, "cap": cap, "cost_rate": cost_rate,
                    "value": [float(x) for x in r["value"]], "twr": [float(x) for x in r["twr"]]})
    b = bench_dca(bm, cost_rate)
    out.append({"kind": "bench_dca", "cost_rate": cost_rate,
                "value": [float(x) for x in b["value"]], "twr": [float(x) for x in b["twr"]]})
    return out
