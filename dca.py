"""Inlegstrategie: elke maand hetzelfde bedrag opzijzetten, nooit verkopen.

Regel (afgesproken op 24 december 2026, kosten Bolero toegevoegd op 31 december 2026):
- Elke maand `amount` euro. Om de `every` maanden wordt het opgespaarde bedrag in één keer belegd;
  daartussen staat het als cash (zonder rente).
- Het orderbedrag gaat gelijk verdeeld naar de beste `m` sectoren over `n` maanden tegenover
  ACWI, als ze het beter deden dan ACWI, gekocht mogen worden (`no_buy`) en de aankoop hen niet
  boven `cap` van de portefeuille brengt (dan schuift de beurt naar de volgende beste).
- Wat niet naar een sector gaat, gaat naar ACWI.
- Kosten per order: makelaarsloon volgens de tarieven van Bolero (januari 2026) voor de gekozen
  beurs, plus beurstaks `tob` en spread `spread` op het orderbedrag. Verkopen gebeurt nooit.
Vergelijking: dezelfde inleg in ACWI, in hetzelfde ritme en met dezelfde kosten.

Referentie voor web/dca.js; check_shift.mjs controleert dat beide hetzelfde uitkomen.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from shift import N_MAX

EPS = 1e-12
TOB = 0.0012       # Xtrackers MSCI World-sector-ETF's (1C) en SPDR MSCI ACWI: niet in België geregistreerd
SPREAD = 0.0005    # aanname voor het verschil tussen bied- en laatprijs


def bolero_fee(order: float, market: str) -> float:
    """Makelaarsloon per order bij Bolero (tarieven vanaf januari 2026, incl. btw).

    Tot 70.000 euro; daarboven wordt hier hetzelfde maximum aangehouden.
    'geen' = zonder makelaarsloon (voor tests en vergelijking).
    """
    if market == "geen" or order <= 0:
        return 0.0
    if order <= 250:
        return 2.5
    if order <= 1000:
        return 5.0
    if order <= 2500:
        return 7.5 if market == "euronext" else 15.0
    per, cap = (15.0, 50.0) if market == "euronext" else (30.0, 60.0)
    return min(cap, per * math.ceil(order / 10000))


def choose_buys(rel: np.ndarray, values: np.ndarray, total: float, order: float,
                m: int, cap: float, allowed=None) -> list[int]:
    """Indexen van de sectoren die dit order krijgen, beste eerst.

    `total` is de portefeuillewaarde inclusief het cashbedrag van dit order.
    """
    order_idx = sorted(range(len(rel)), key=lambda i: (-rel[i], i))
    part = order / m
    out = []
    for i in order_idx:
        if len(out) >= m or rel[i] <= 0:
            break
        if allowed is not None and not allowed[i]:
            continue
        if (values[i] + part) / total <= cap + EPS:
            out.append(i)
    return out


def _buy(order: float, market: str, tob: float, spread: float) -> tuple[float, float]:
    """Netto belegd bedrag en kosten van één order."""
    cost = bolero_fee(order, market) + order * (tob + spread)
    return order - cost, cost


def run_dca(prices: pd.DataFrame, bench: pd.Series, n: int, m: int, cap: float,
            amount: float, every: int, market: str, tob: float = TOB, spread: float = SPREAD,
            no_buy=(), start: int = N_MAX) -> dict:
    P = prices.to_numpy(dtype=float)
    B = bench.reindex(prices.index).to_numpy(dtype=float)
    allowed = [c not in no_buy for c in prices.columns]
    units = np.zeros(P.shape[1])
    bench_units, cash = 0.0, 0.0
    costs, invested, twr, orders = 0.0, 0.0, 1.0, 0
    prev_after = None
    rows = {"value": [], "twr": [], "inv": [], "units": [], "sec": []}
    buys_log = []
    for i in range(start, len(P)):
        values = units * P[i]
        total = values.sum() + bench_units * B[i] + cash
        if prev_after is not None and prev_after > 0:
            twr *= total / prev_after
        cash += amount
        invested += amount
        total += amount
        buys = []
        if (i - start) % every == 0:
            order = cash
            rel = (P[i] / P[i - n]) / (B[i] / B[i - n]) - 1
            buys = choose_buys(rel, values, total, order, m, cap, allowed)
            part = order / m
            for s in buys:
                net, cost = _buy(part, market, tob, spread)
                units[s] += net / P[i, s]
                costs += cost
                orders += 1
            rest = order - part * len(buys)
            if rest > EPS:
                net, cost = _buy(rest, market, tob, spread)
                bench_units += net / B[i]
                costs += cost
                orders += 1
            cash = 0.0
        after = (units * P[i]).sum() + bench_units * B[i] + cash
        prev_after = after
        rows["value"].append(after)
        rows["twr"].append(twr)
        rows["inv"].append(invested)
        rows["units"].append(units.copy())
        rows["sec"].append(units * P[i])
        buys_log.append([prices.columns[s] for s in buys])
    idx = prices.index[start:]
    return {
        "value": pd.Series(rows["value"], index=idx),
        "twr": pd.Series(rows["twr"], index=idx),
        "invested": pd.Series(rows["inv"], index=idx),
        "units": pd.DataFrame(rows["units"], index=idx, columns=prices.columns),
        "sector_values": pd.DataFrame(rows["sec"], index=idx, columns=prices.columns),
        "buys": buys_log,
        "costs_paid": costs,
        "orders": orders,
    }


def bench_dca(bench: pd.Series, amount: float, every: int, market: str, tob: float = TOB,
              spread: float = SPREAD, start: int = N_MAX) -> dict:
    """Dezelfde inleg in ACWI, in hetzelfde ritme en met dezelfde kosten."""
    B = bench.to_numpy(dtype=float)
    units, cash, invested, twr, costs, orders, prev_after = 0.0, 0.0, 0.0, 1.0, 0.0, 0, None
    vals, twrs, invs = [], [], []
    for i in range(start, len(B)):
        total = units * B[i] + cash
        if prev_after is not None and prev_after > 0:
            twr *= total / prev_after
        cash += amount
        invested += amount
        if (i - start) % every == 0:
            net, cost = _buy(cash, market, tob, spread)
            units += net / B[i]
            costs += cost
            orders += 1
            cash = 0.0
        prev_after = units * B[i] + cash
        vals.append(prev_after)
        twrs.append(twr)
        invs.append(invested)
    idx = bench.index[start:]
    return {"value": pd.Series(vals, index=idx), "twr": pd.Series(twrs, index=idx),
            "invested": pd.Series(invs, index=idx), "costs_paid": costs, "orders": orders}


NO_BUY = ("Vastgoed",)  # uitkerende benadering; roerende voorheffing op dividenden
DCA_COMBOS = [  # n, m, cap, bedrag, ritme, beurs
    (6, 1, 1.0, 500, 1, "euronext"), (3, 2, 0.4, 300, 2, "duitsland"), (12, 3, 0.25, 1000, 3, "euronext"),
    (1, 1, 0.15, 250, 1, "duitsland"), (9, 2, 0.6, 2000, 6, "euronext"),
]


def export_reference(pm: pd.DataFrame, bm: pd.Series) -> list[dict]:
    out = []
    for n, m, cap, amount, every, market in DCA_COMBOS:
        r = run_dca(pm, bm, n, m, cap, amount, every, market, no_buy=NO_BUY)
        b = bench_dca(bm, amount, every, market)
        out.append({"n": n, "m": m, "cap": cap, "amount": amount, "every": every, "market": market,
                    "value": [float(x) for x in r["value"]], "twr": [float(x) for x in r["twr"]],
                    "costs_paid": r["costs_paid"],
                    "bench_value": [float(x) for x in b["value"]], "bench_twr": [float(x) for x in b["twr"]]})
    return out
