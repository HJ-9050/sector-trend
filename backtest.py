"""Backtest van de sectorrotatie tegenover MSCI ACWI.

Regel (zoals in het plan): op de laatste handelsdag van elke maand
- een sector komt erin als hij in de top 3 staat, boven zijn 200-daags gemiddelde ligt
  en het over de laatste 6 maanden beter deed dan ACWI;
- een gehouden sector blijft zolang hij in de top 5 staat en boven zijn 200-daags gemiddelde ligt;
- elke plaats weegt 1/3; een lege plaats gaat naar de benchmark (ACWI).
Kosten: per verhandelde euro `cost_rate` (beurstaks + spread + makelaarsloon), bij aan- en verkoop.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from indicators import D12M, snapshot

BENCH = "ACWI"


def choose_holdings(snap: pd.DataFrame, prev: list[str], top_n: int = 3, exit_rank: int = 5) -> list[str]:
    ok = snap[snap["boven_200d"].astype(bool)]
    keep = [s for s in prev if s in ok.index and ok.loc[s, "rang"] <= exit_rank]
    for s in ok.sort_values("rang").index:
        if len(keep) >= top_n:
            break
        if s not in keep and ok.loc[s, "rang"] <= top_n and ok.loc[s, "rs_6m"] > 0:
            keep.append(s)
    return sorted(keep, key=lambda s: snap.loc[s, "rang"])


def metrics(equity: pd.Series) -> dict:
    """Kerncijfers van een maandelijkse waardereeks."""
    rets = equity.pct_change().dropna()
    years = len(rets) / 12
    return {
        "cagr": (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1,
        "vol": rets.std(ddof=0) * np.sqrt(12),
        "max_drawdown": (equity / equity.cummax() - 1).min(),
    }


def run_backtest(prices: pd.DataFrame, bench: pd.Series, cost_rate: float,
                 top_n: int = 3, exit_rank: int = 5, min_sectors: int = 6) -> dict:
    prices = prices.sort_index().ffill()
    bench = bench.reindex(prices.index).ffill()
    month_ends = prices.groupby(prices.index.to_period("M")).tail(1).index

    assets = list(prices.columns) + [BENCH]
    all_px = prices.assign(**{BENCH: bench})
    rows, equity, dates = [], [1.0], []
    held: list[str] = []
    w_prev = pd.Series(0.0, index=assets)
    value, traded = 1.0, 0.0

    for t0, t1 in zip(month_ends[:-1], month_ends[1:]):
        hist = prices.loc[:t0]
        if (hist.notna().sum() > D12M).sum() < min_sectors:
            continue
        held = choose_holdings(snapshot(hist, bench.loc[:t0]), held, top_n, exit_rank)
        w = pd.Series(0.0, index=assets)
        for s in held:
            w[s] = 1 / top_n
        w[BENCH] = 1 - w.sum()
        turnover = (w - w_prev).abs().sum() if dates else 1.0  # start = alles kopen
        traded += turnover
        value *= 1 - turnover * cost_rate
        period = (all_px.loc[t1] / all_px.loc[t0] - 1).fillna(0.0)
        growth = (w * (1 + period))
        value *= growth.sum()
        w_prev = growth / growth.sum()  # gewichten na koersbewegingen
        rows.append(w.rename(t0))
        dates.append(t1)
        equity.append(value)

    if not dates:
        raise ValueError("Te weinig historiek voor een backtest")
    start = rows[0].name
    eq = pd.Series(equity, index=[start] + dates)
    years = (len(eq) - 1) / 12
    return {
        "equity": eq,
        "weights": pd.DataFrame(rows),
        "turnover_per_year": (traded - 1.0) / years,  # zonder de eerste aankoop
    }


def benchmark_equity(bench: pd.Series, index: pd.Index) -> pd.Series:
    b = bench.reindex(index, method="ffill")
    return b / b.iloc[0]


def equal_weight_equity(prices: pd.DataFrame, index: pd.Index) -> pd.Series:
    """Alle beschikbare sectoren gelijk gewogen, maandelijks herschikt (zonder kosten)."""
    px = prices.reindex(index, method="ffill")
    rets = px.pct_change().iloc[1:].mean(axis=1, skipna=True).fillna(0.0)
    return pd.concat([pd.Series([1.0], index=index[:1]), (1 + rets).cumprod()])


def split(equity: pd.Series, cut: str) -> tuple[pd.Series, pd.Series]:
    """Kalibratieperiode (t/m `cut`) en testperiode (vanaf `cut`)."""
    a = equity.loc[:cut]
    b = equity.loc[a.index[-1]:]
    return a, b
