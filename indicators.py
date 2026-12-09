"""Momentum- en trendindicatoren per sector.

Alle functies werken op dagkoersen: een DataFrame met een kolom per sector
en een Series voor de benchmark (MSCI ACWI), op dezelfde datums.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

D1M, D3M, D6M, D12M, D36M = 21, 63, 126, 252, 756  # handelsdagen

# Onderdelen van de samengestelde score, met gewicht (gelijk tot de backtest anders zegt).
SCORE_WEIGHTS = {
    "mom_12_1": 1.0,
    "ret_6m": 1.0,
    "ret_3m": 1.0,
    "rs_3m": 1.0,
    "riskadj_6m": 1.0,
}


def quadrant(rs_ratio: float, rs_mom: float) -> str:
    if rs_ratio >= 100:
        return "leidend" if rs_mom >= 100 else "verzwakkend"
    return "verbeterend" if rs_mom >= 100 else "achterblijvend"


def _zscore(col: pd.Series) -> pd.Series:
    sd = col.std(ddof=0)
    return (col - col.mean()) / sd if sd > 0 else col * 0.0


def snapshot(prices: pd.DataFrame, bench: pd.Series) -> pd.DataFrame:
    """Indicatoren en rang per sector op de laatste datum, beste eerst.

    Sectoren met minder dan een jaar (252 dagen) koershistoriek vallen weg.
    """
    prices = prices.sort_index().ffill()
    bench = bench.reindex(prices.index).ffill()
    enough = prices.notna().sum() > D12M
    prices = prices.loc[:, enough]

    last = prices.iloc[-1]
    ratio = prices.div(bench, axis=0)
    rs_ratio = 100 * ratio / ratio.rolling(D6M).mean()
    rs_mom = 100 * rs_ratio / rs_ratio.shift(D1M)
    daily = prices.pct_change()
    vol_6m = daily.iloc[-D6M:].std() * np.sqrt(D6M)

    out = pd.DataFrame({
        "koers": last,
        "ret_1m": last / prices.iloc[-1 - D1M] - 1,
        "ret_3m": last / prices.iloc[-1 - D3M] - 1,
        "ret_6m": last / prices.iloc[-1 - D6M] - 1,
        "ret_12m": last / prices.iloc[-1 - D12M] - 1,
        "mom_12_1": prices.iloc[-1 - D1M] / prices.iloc[-1 - D12M] - 1,
        "ret_3j": (last / prices.iloc[-1 - D36M] - 1) if len(prices) > D36M else np.nan,
        "rs_3m": ratio.iloc[-1] / ratio.iloc[-1 - D3M] - 1,
        "rs_6m": ratio.iloc[-1] / ratio.iloc[-1 - D6M] - 1,
        "boven_200d": last > prices.iloc[-200:].mean(),
        "sma50_boven_200": prices.iloc[-50:].mean() > prices.iloc[-200:].mean(),
        "rs_ratio": rs_ratio.iloc[-1],
        "rs_mom": rs_mom.iloc[-1],
    })
    out["riskadj_6m"] = out["ret_6m"] / vol_6m
    out["score"] = sum(w * _zscore(out[k]) for k, w in SCORE_WEIGHTS.items()) / sum(SCORE_WEIGHTS.values())
    out["kwadrant"] = [quadrant(r, m) for r, m in zip(out["rs_ratio"], out["rs_mom"])]
    out = out.sort_values("score", ascending=False)
    out["rang"] = range(1, len(out) + 1)
    return out


def relative_line(prices: pd.Series, bench: pd.Series, days: int = D12M) -> pd.Series:
    """Sector tegenover benchmark over de laatste `days` dagen, start = 100."""
    ratio = (prices / bench.reindex(prices.index)).dropna().iloc[-days:]
    return 100 * ratio / ratio.iloc[0]
