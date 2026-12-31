"""Dagelijkse run: sectorkoersen ophalen, ranking berekenen, pagina publiceren.

Fase 1: top-down, met per sector een MSCI World-sector-ETF op Xetra (in EUR).
"""
from __future__ import annotations

import datetime as dt
import html
from pathlib import Path

import pandas as pd

from fetch_test import check_holdings
from indicators import D36M, relative_line, snapshot
import backtest_page
import json
import shutil
import time

import dca
import shift

# Per sector kandidaat-tickers (Xetra, EUR); de eerste met genoeg historiek wordt gebruikt.
SECTOR_ETFS = {
    "Informatietechnologie": ["XDWT.DE"],
    "Gezondheidszorg": ["XDWH.DE"],
    "Financials": ["XDWF.DE"],
    "Duurzame consumptie": ["XDWC.DE"],
    "Basisconsumptie": ["XDWS.DE"],
    "Industrie": ["XDWI.DE"],
    "Energie": ["XDW0.DE"],
    "Materialen": ["XDWM.DE"],
    "Nutsbedrijven": ["XDWU.DE"],
    "Communicatiediensten": ["XWTS.DE"],
    "Vastgoed": ["IQQ6.DE"],  # benadering: FTSE EPRA-index, geen MSCI World-sector-ETF gevonden
}
# SPDR MSCI ACWI (Xetra, 0,12% beurstaks); reserves: iShares MSCI ACWI, iShares Core MSCI World
BENCHMARK = ["SPYY.DE", "IUSQ.DE", "EUNL.DE"]
TOP_N, EXIT_RANK = 3, 5


def download(tickers: list[str]) -> pd.DataFrame:
    import yfinance as yf

    data = yf.download(tickers, period="max", auto_adjust=True, progress=False, threads=True)
    close = data["Close"] if "Close" in data else data
    if isinstance(close, pd.Series):
        close = close.to_frame(tickers[0])
    return close


def download_with_retry(tickers: list[str], tries: int = 2) -> pd.DataFrame:
    """Alles in een keer; tickers zonder koersen daarna nog apart opnieuw proberen."""
    close = download(tickers)
    for _ in range(tries):
        gaps = [t for t in tickers if t not in close or close[t].notna().sum() == 0]
        if not gaps:
            break
        time.sleep(5)
        for t in gaps:
            try:
                extra = download([t])
                if t in extra and extra[t].notna().any():
                    close = close.combine_first(extra[[t]])  # vult lege plaatsen, voegt kolom toe
            except Exception as exc:
                print("Opnieuw ophalen mislukt voor", t, exc)
    return close


def pick(close: pd.DataFrame, candidates: list[str]) -> str | None:
    for t in candidates:
        if t in close and close[t].notna().sum() > 260:
            return t
    return None


def pct(x: float) -> str:
    return "–" if pd.isna(x) else f"{x * 100:+.1f}%"


def can_enter(r) -> bool:
    """Instapvoorwaarde: top 3, boven 200-daags gemiddelde, 6 maanden beter dan ACWI."""
    return r.rang <= TOP_N and bool(r.boven_200d) and r.rs_6m > 0


def sparkline(series: pd.Series, w: int = 120, h: int = 32) -> str:
    s = series.dropna()
    lo, hi = s.min(), s.max()
    span = (hi - lo) or 1
    pts = " ".join(f"{i * w / (len(s) - 1):.1f},{h - (v - lo) / span * h:.1f}" for i, v in enumerate(s))
    color = "#1e7b34" if s.iloc[-1] >= s.iloc[0] else "#b3261e"
    base = h - (100 - lo) / span * h
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true">'
            f'<line x1="0" x2="{w}" y1="{base:.1f}" y2="{base:.1f}" stroke="#ccc" stroke-dasharray="2,2"/>'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"/></svg>')


def render(snap: pd.DataFrame, prev_rank: pd.Series, lines: dict, used: dict,
           missing: list[str], holdings: dict, asof: str) -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    cards = []
    for name, r in snap.iterrows():
        prev = prev_rank.get(name)
        if prev is None or pd.isna(prev):
            move = ""
        elif prev > r.rang:
            move = f"▲{int(prev - r.rang)}"
        elif prev < r.rang:
            move = f"▼{int(r.rang - prev)}"
        else:
            move = "="
        in_top = can_enter(r)
        trend = "boven 200d" if r.boven_200d else "onder 200d"
        cards.append(f"""
<div class="card{' top' if in_top else ''}">
 <div class="row"><span class="rank">{r.rang}</span><span class="name">{html.escape(name)}</span>
  <span class="move">{move}</span></div>
 <div class="row small">score {r.score:+.2f} · {r.kwadrant} · <span class="{'up' if r.boven_200d else 'down'}">{trend}</span></div>
 <div class="row small">1m {pct(r.ret_1m)} · 3m {pct(r.ret_3m)} · 6m {pct(r.ret_6m)} · 12m {pct(r.ret_12m)} · 3j {pct(r.ret_3j)}</div>
 <div class="row small">vs ACWI 6m <span class="{'up' if r.rs_6m > 0 else 'down'}">{pct(r.rs_6m)}</span></div>
 <div class="row small">vs ACWI 3j {sparkline(lines[name])} <span class="tick">{used[name]}</span></div>
</div>""")
    top = [n for n, r in snap.iterrows() if can_enter(r)]
    warn = (f"<p class=down>Geen koersen voor: {html.escape(', '.join(missing))}</p>" if missing else "")
    if holdings.get("ok"):
        hold = (f"<p class=small>Index: {holdings['aantal']} aandelen, stand {html.escape(holdings['datum'])}. "
                + " · ".join(f"{html.escape(s)} {w:.1f}%" for s, w in holdings["sectoren"].items()) + "</p>")
    else:
        hold = f"<p class=down>Holdings niet gelezen: {html.escape(holdings.get('fout', '?'))}</p>"
    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Sectoren">
<title>Sector-trend</title>
<style>
body{{font-family:-apple-system,system-ui,sans-serif;margin:14px;color:#1a1a1a;background:#fafaf7}}
h1{{font-size:1.25rem;margin:0}} h2{{font-size:1rem;margin:1.4em 0 .4em}}
.card{{background:#fff;border:1px solid #e3e3dc;border-radius:10px;padding:10px 12px;margin:8px 0}}
.card.top{{border:2px solid #1e7b34}}
.row{{display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
.rank{{font-weight:700;font-size:1.1rem;width:1.6em}} .name{{font-weight:600;flex:1}}
.move{{font-size:.85rem;color:#555}} .small{{font-size:.82rem;color:#444;margin-top:4px}}
.up{{color:#1e7b34}} .down{{color:#b3261e}} .tick{{color:#999;font-size:.75rem}}
.signal{{background:#eef6ef;border-radius:10px;padding:10px 12px}}
</style></head><body>
<h1>Sector-trend MSCI</h1>
<div class="small">Koersen t/m {asof} · bijgewerkt {stamp}</div>
<h2>Signaal</h2>
<div class="signal small">Komen nu in aanmerking om te kopen: <b>{html.escape(', '.join(top) or 'geen')}</b>.
Regel: kopen bij top {TOP_N}, boven het 200-daags gemiddelde én over 6 maanden beter dan ACWI; verkopen buiten top {EXIT_RANK} of onder het 200-daags gemiddelde; herschikken maandelijks.
Pijltjes tonen de verandering tegenover 5 handelsdagen geleden.</div>
{warn}
<h2>Ranking</h2>
{''.join(cards)}
<p class=small><a href="backtest.html">Backtest van deze regel →</a><br>
<a href="shift.html">Schuifstrategie met sliders →</a><br>
<a href="dca.html">Maandelijks beleggen: welke ETF deze maand →</a></p>
<h2>Index</h2>
{hold}
<p class=small>Informatie, geen beleggingsadvies. Vastgoed is een benadering (FTSE EPRA).</p>
</body></html>"""


def write_shift(prices: pd.DataFrame, bench: pd.Series, holdings: dict, out: Path) -> None:
    """Data en pagina voor de schuifstrategie (rekent in de browser)."""
    weights = holdings.get("sectoren", {}) if holdings.get("ok") else {}
    pm, bm, acwi, _ = shift.prepare(prices, bench, weights)
    costs = {"0,12%": 0.0012 + backtest_page.OTHER_COSTS, "1,32%": 0.0132 + backtest_page.OTHER_COSTS}
    data = shift.export_data(pm, bm, acwi, costs, backtest_page.CUT)
    data["no_buy"] = list(dca.NO_BUY)
    (out / "data.json").write_text(json.dumps(data))
    (out / "reference.json").write_text(json.dumps(shift.export_reference(pm, bm, acwi, costs["1,32%"])))
    (out / "reference_dca.json").write_text(json.dumps(dca.export_reference(pm, bm)))
    for f in ("shift.html", "shift.js", "dca.html", "dca.js"):
        shutil.copy(Path("web") / f, out / f)


def main() -> None:
    all_tickers = sorted({t for c in SECTOR_ETFS.values() for t in c} | set(BENCHMARK))
    close = download_with_retry(all_tickers)
    bench_t = pick(close, BENCHMARK)
    if bench_t is None:
        raise SystemExit("Geen benchmarkkoersen; run gestopt.")
    used, missing = {}, []
    for sector, cands in SECTOR_ETFS.items():
        t = pick(close, cands)
        if t:
            used[sector] = t
        else:
            missing.append(sector)
    prices = pd.DataFrame({s: close[t] for s, t in used.items()})
    bench = close[bench_t]
    valid = bench.notna()
    prices, bench = prices[valid], bench[valid]

    snap = snapshot(prices, bench)
    prev = snapshot(prices.iloc[:-5], bench.iloc[:-5])["rang"]
    lines = {s: relative_line(prices[s], bench, D36M) for s in snap.index}
    asof = prices.index[-1].date().isoformat()

    out = Path("site")
    out.mkdir(exist_ok=True)
    holdings = check_holdings()
    (out / "index.html").write_text(
        render(snap, prev, lines, used, missing, holdings, asof), encoding="utf-8")
    write_shift(prices, bench, holdings, out)
    snap.round(4).to_csv(out / "ranking.csv")
    try:
        result = backtest_page.run_all(prices, bench)
        (out / "backtest.html").write_text(backtest_page.render(result), encoding="utf-8")
    except Exception as exc:  # de ranking moet ook verschijnen als de backtest faalt
        (out / "backtest.html").write_text(f"<p>Backtest mislukt: {html.escape(str(exc))}</p>", encoding="utf-8")
        print("Backtest mislukt:", exc)
    print(snap[["rang", "score", "kwadrant", "boven_200d", "ret_3m", "ret_12m", "rs_6m", "ret_3j"]].round(3).to_string())
    if missing:
        print("Geen koersen voor:", ", ".join(missing))


if __name__ == "__main__":
    main()
