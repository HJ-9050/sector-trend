"""Backtestpagina: scenario's met kosten, kalibratie- en testperiode, waardegrafiek."""
from __future__ import annotations

import datetime as dt
import html

import pandas as pd

from backtest import benchmark_equity, equal_weight_equity, metrics, run_backtest, split

OTHER_COSTS = 0.0015  # spread + makelaarsloon per verhandelde euro (aanname)
SCENARIOS = {
    "Rotatie, beurstaks 0,12%": 0.0012 + OTHER_COSTS,
    "Rotatie, beurstaks 1,32%": 0.0132 + OTHER_COSTS,
}
CUT = "2021-12-31"           # kalibratie t/m 2021, test vanaf 2022
MAX_EXTRA_DRAWDOWN = 0.05    # drempel: maximaal 5 procentpunt diepere daling dan ACWI
COLORS = ["#1e7b34", "#d08700", "#1a1a1a", "#7a7a7a"]


def run_all(prices: pd.DataFrame, bench: pd.Series) -> dict:
    curves, turnover = {}, None
    for name, rate in SCENARIOS.items():
        res = run_backtest(prices, bench, cost_rate=rate)
        curves[name] = res["equity"]
        turnover = res["turnover_per_year"]
    idx = next(iter(curves.values())).index
    curves["MSCI ACWI (kopen en houden)"] = benchmark_equity(bench, idx)
    curves["Alle sectoren gelijk gewogen (zonder kosten)"] = equal_weight_equity(prices, idx)
    return {"curves": curves, "turnover": turnover,
            "last_weights": res["weights"].iloc[-1]}


def _row(name: str, eq: pd.Series) -> str:
    m = metrics(eq)
    return (f"<tr><td>{html.escape(name)}</td><td>{m['cagr'] * 100:+.1f}%</td>"
            f"<td>{m['vol'] * 100:.1f}%</td><td>{m['max_drawdown'] * 100:.1f}%</td></tr>")


def _table(curves: dict, part: int | None) -> str:
    rows = []
    for name, eq in curves.items():
        seg = eq if part is None else split(eq, CUT)[part]
        rows.append(_row(name, seg))
    return ("<table><tr><th></th><th>Rendement/jaar</th><th>Volatiliteit</th><th>Max. daling</th></tr>"
            + "".join(rows) + "</table>")


def _chart(curves: dict, w: int = 340, h: int = 200) -> str:
    allv = pd.concat(curves.values())
    lo, hi = allv.min(), allv.max()
    idx = next(iter(curves.values())).index
    n = len(idx) - 1
    cut_x = idx.searchsorted(pd.Timestamp(CUT)) / n * w
    lines = []
    for (name, eq), color in zip(curves.items(), COLORS):
        pts = " ".join(f"{i / n * w:.1f},{h - (v - lo) / (hi - lo) * h:.1f}" for i, v in enumerate(eq.values))
        lines.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"/>')
    legend = "".join(f'<span style="color:{c}">■</span> {html.escape(n)}<br>'
                     for n, c in zip(curves, COLORS))
    return (f'<svg width="100%" viewBox="0 0 {w} {h + 14}">'
            f'<line x1="{cut_x:.1f}" x2="{cut_x:.1f}" y1="0" y2="{h}" stroke="#bbb" stroke-dasharray="3,3"/>'
            f'<text x="{cut_x + 3:.1f}" y="{h + 12}" font-size="10" fill="#777">test vanaf 2022</text>'
            f'<text x="0" y="{h + 12}" font-size="10" fill="#777">{idx[0]:%b %Y}</text>'
            + "".join(lines) + f'</svg><div class="small">{legend}Start = 1; waarde na kosten.</div>')


def verdict(curves: dict) -> str:
    names = list(curves)
    out = []
    for strat in names[:2]:
        s = metrics(split(curves[strat], CUT)[1])
        b = metrics(split(curves[names[2]], CUT)[1])
        ok = s["cagr"] > b["cagr"] and s["max_drawdown"] >= b["max_drawdown"] - MAX_EXTRA_DRAWDOWN
        out.append(f"<li><b>{html.escape(strat)}:</b> {'haalt' if ok else 'haalt niet'} de drempel in de testperiode "
                   f"({s['cagr'] * 100:+.1f}% tegenover {b['cagr'] * 100:+.1f}% per jaar; max. daling "
                   f"{s['max_drawdown'] * 100:.1f}% tegenover {b['max_drawdown'] * 100:.1f}%).</li>")
    return "<ul class=small>" + "".join(out) + "</ul>"


def render(result: dict) -> str:
    curves = result["curves"]
    first = next(iter(curves.values())).index
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sector-trend · backtest</title>
<style>
body{{font-family:-apple-system,system-ui,sans-serif;margin:14px;color:#1a1a1a;background:#fafaf7}}
h1{{font-size:1.25rem;margin:0}} h2{{font-size:1rem;margin:1.4em 0 .4em}}
table{{border-collapse:collapse;width:100%;font-size:.8rem}}
td,th{{padding:5px 3px;border-bottom:1px solid #e3e3dc;text-align:right}}
td:first-child,th:first-child{{text-align:left}} .small{{font-size:.82rem;color:#444}}
a{{color:#1e5bb8}}
</style></head><body>
<a href="./" class=small>← ranking</a>
<h1>Backtest sectorrotatie</h1>
<div class=small>{first[0]:%B %Y} – {first[-1]:%B %Y} · bijgewerkt {stamp}</div>
<h2>Drempel om live te gaan</h2>
<div class=small>Na kosten beter dan ACWI in de testperiode (2022–nu), met hooguit {MAX_EXTRA_DRAWDOWN * 100:.0f} procentpunt diepere maximale daling.</div>
{verdict(curves)}
<h2>Waarde van 1 euro</h2>
{_chart(curves)}
<h2>Testperiode 2022–nu</h2>
{_table(curves, 1)}
<h2>Kalibratieperiode t/m 2021</h2>
{_table(curves, 0)}
<h2>Hele periode</h2>
{_table(curves, None)}
<h2>Aannames</h2>
<ul class=small>
<li>Maandelijks herschikken op de laatste handelsdag; kopen bij top 3, boven 200-daags gemiddelde én over 6 maanden beter dan ACWI; verkopen buiten top 5 of onder 200-daags gemiddelde; lege plaatsen naar ACWI.</li>
<li>Koersen van de Xtrackers MSCI World-sector-ETF's en SPDR MSCI ACWI op Xetra (EUR, kapitaliserend: dividenden en fondskosten zitten in de koers).</li>
<li>Kosten per verhandelde euro: beurstaks (0,12%, want deze ETF's zijn niet bij de FSMA geregistreerd; 1,32% als vergelijking) plus {OTHER_COSTS * 100:.2f}% voor spread en makelaarsloon. Omloop: {result['turnover'] * 100:.0f}% van de portefeuille per jaar.</li>
<li>Geen belasting op meerwaarden of dividenden meegerekend. Vastgoed is een benadering (FTSE EPRA). De sector-ETF's bestaan pas sinds 2016, dus de periode is kort en bevat weinig marktcycli.</li>
<li>Gewichten van de indicatoren zijn gelijk en niet geoptimaliseerd. Historische resultaten zeggen niets zeker over de toekomst; dit is geen beleggingsadvies.</li>
</ul>
</body></html>"""
