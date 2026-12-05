"""Fase 0 - testjob voor de sector-trendtool.

Controleert of Yahoo Finance koersen geeft voor elke belangrijke beurs in de
MSCI ACWI, of de wisselkoers EUR/USD binnenkomt en of de holdings-lijst van
iShares MSCI ACWI leesbaar is. Schrijft het resultaat naar site/index.html
(een mobielvriendelijke pagina voor GitHub Pages).
"""
from __future__ import annotations

import datetime as dt
import html
import io
from pathlib import Path

import pandas as pd

PRODUCT_URL = (
    "https://www.ishares.com/us/products/239600/ishares-msci-acwi-etf"
    "?siteEntryPassthrough=true"
)
HOLDINGS_URL = (
    "https://www.ishares.com/us/products/239600/ishares-msci-acwi-etf/"
    "1467271812596.ajax?fileType=csv&fileName=ACWI_holdings&dataType=fund"
    "&siteEntryPassthrough=true"
)

# Een of twee grote aandelen per beurs, plus benchmark, sector-ETF en valuta.
TEST_TICKERS = {
    "VS": ["AAPL", "MSFT"],
    "Nederland": ["ASML.AS"],
    "België": ["ABI.BR"],
    "Duitsland": ["SAP.DE"],
    "Frankrijk": ["MC.PA"],
    "Verenigd Koninkrijk": ["SHEL.L"],
    "Zwitserland": ["NESN.SW"],
    "Denemarken": ["NOVO-B.CO"],
    "Japan": ["7203.T"],
    "Hongkong": ["0700.HK"],
    "China (A-aandelen)": ["600519.SS"],
    "Taiwan": ["2330.TW"],
    "Zuid-Korea": ["005930.KS"],
    "India": ["RELIANCE.NS"],
    "Australië": ["BHP.AX"],
    "Canada": ["RY.TO"],
    "Brazilië": ["VALE3.SA"],
    "Benchmark": ["ACWI", "SSAC.L"],
    "Sector-ETF": ["XDWT.DE"],
    "Valuta": ["EURUSD=X"],
}


def parse_holdings(text: str) -> pd.DataFrame:
    """Lees de iShares holdings-CSV en houd alleen de aandelen over."""
    lines = [line.lstrip("﻿") for line in text.splitlines()]
    start = next((i for i, line in enumerate(lines)
                  if line.replace('"', "").startswith("Ticker,")), None)
    if start is None:
        raise ValueError("Geen holdings-tabel gevonden (formaat gewijzigd of toegang geweigerd)")
    body = []
    for line in lines[start:]:
        if not line.strip().strip("\xa0"):
            break
        body.append(line)
    df = pd.read_csv(io.StringIO("\n".join(body)))
    df = df[df["Asset Class"] == "Equity"].copy()
    df["Weight (%)"] = pd.to_numeric(df["Weight (%)"].astype(str).str.replace(",", ""), errors="coerce")
    return df.reset_index(drop=True)


def check_prices() -> list[dict]:
    import yfinance as yf

    rows = []
    for market, tickers in TEST_TICKERS.items():
        for ticker in tickers:
            try:
                hist = yf.Ticker(ticker).history(period="1y", auto_adjust=True)
                ok = not hist.empty
                rows.append({
                    "markt": market,
                    "ticker": ticker,
                    "ok": ok,
                    "dagen": len(hist),
                    "laatste": hist.index[-1].date().isoformat() if ok else "-",
                    "slot": round(float(hist["Close"].iloc[-1]), 2) if ok else None,
                })
            except Exception as exc:  # een mislukte ticker mag de test niet stoppen
                rows.append({"markt": market, "ticker": ticker, "ok": False,
                             "dagen": 0, "laatste": "-", "slot": None, "fout": str(exc)[:80]})
    return rows


LOCAL_HOLDINGS = Path("data/ACWI_holdings.csv")


def holdings_as_of(text: str) -> str:
    """Datum uit de regel 'Fund Holdings as of' van de iShares-CSV."""
    for line in text.splitlines()[:15]:
        if line.lstrip("﻿").startswith("Fund Holdings as of"):
            return line.split(",", 1)[1].strip().strip('"')
    return "onbekend"


def summarize(text: str, bron: str) -> dict:
    df = parse_holdings(text)
    sectors = df.groupby("Sector")["Weight (%)"].sum().sort_values(ascending=False)
    return {"ok": True, "aantal": len(df), "sectoren": sectors.round(2).to_dict(),
            "bron": bron, "datum": holdings_as_of(text)}


def check_holdings() -> dict:
    """Eerst het bestand dat je zelf uploadt; anders een downloadpoging."""
    if LOCAL_HOLDINGS.exists():
        try:
            text = LOCAL_HOLDINGS.read_bytes().decode("utf-8-sig", errors="replace")
            return summarize(text, f"bestand {LOCAL_HOLDINGS}")
        except Exception as exc:
            return {"ok": False, "fout": f"{LOCAL_HOLDINGS} niet leesbaar: {exc}"[:600]}
    return download_holdings()


def download_holdings() -> dict:
    import requests

    headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
        "Accept": "text/csv,text/plain,*/*",
    }
    resp = None
    try:
        session = requests.Session()
        session.headers.update(headers)
        # Eerst de productpagina bezoeken: zet de cookies die iShares verwacht
        # en slaat de keuzepagina voor het type belegger over.
        session.get(PRODUCT_URL, timeout=60)
        resp = session.get(HOLDINGS_URL, timeout=60)
        resp.raise_for_status()
        return summarize(resp.content.decode("utf-8-sig", errors="replace"), "download iShares")
    except Exception as exc:
        info = ""
        if resp is not None:
            info = (f" | HTTP {resp.status_code}, type {resp.headers.get('Content-Type', '?')}, "
                    f"url {resp.url[:80]}, begin: {resp.text[:300]!r}")
        print("Holdings-diagnose:" + info)
        return {"ok": False, "fout": (str(exc) + info)[:600]}


def render(prices: list[dict], holdings: dict) -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    good = sum(r["ok"] for r in prices)
    price_rows = "".join(
        f"<tr class={'ok' if r['ok'] else 'bad'}><td>{html.escape(r['markt'])}</td>"
        f"<td>{html.escape(r['ticker'])}</td><td>{'✓' if r['ok'] else '✗'}</td>"
        f"<td>{r['dagen']}</td><td>{r['laatste']}</td></tr>"
        for r in prices
    )
    if holdings["ok"]:
        sector_rows = "".join(f"<tr><td>{html.escape(s)}</td><td>{w:.1f}%</td></tr>"
                              for s, w in holdings["sectoren"].items())
        holdings_html = (f"<p>✓ {holdings['aantal']} aandelen ingelezen uit {html.escape(holdings['bron'])}, "
                         f"stand van {html.escape(holdings['datum'])}.</p>"
                         f"<table><tr><th>Sector</th><th>Gewicht</th></tr>{sector_rows}</table>")
    else:
        holdings_html = f"<p class=bad>✗ Holdings niet gelezen: {html.escape(holdings['fout'])}</p>"
    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sector-trend · test</title>
<style>
body{{font-family:-apple-system,system-ui,sans-serif;margin:16px;color:#1a1a1a;background:#fafaf7}}
h1{{font-size:1.3rem}} h2{{font-size:1.05rem;margin-top:1.6em}}
table{{border-collapse:collapse;width:100%;font-size:.9rem}}
td,th{{padding:6px 4px;border-bottom:1px solid #e3e3dc;text-align:left}}
.bad{{color:#b3261e}} .ok td:nth-child(3){{color:#1e7b34}} small{{color:#666}}
</style></head><body>
<h1>Sector-trend — testjob fase 0</h1>
<small>Bijgewerkt {stamp}</small>
<h2>Koersen Yahoo: {good} van {len(prices)} gelukt</h2>
<table><tr><th>Markt</th><th>Ticker</th><th></th><th>Dagen</th><th>Laatste</th></tr>{price_rows}</table>
<h2>Holdings iShares MSCI ACWI</h2>
{holdings_html}
</body></html>"""


def main() -> None:
    prices = check_prices()
    holdings = check_holdings()
    out = Path("site")
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(render(prices, holdings), encoding="utf-8")
    failed = [r["ticker"] for r in prices if not r["ok"]]
    print(f"Koersen: {len(prices) - len(failed)}/{len(prices)} gelukt. Mislukt: {failed or 'geen'}")
    print(f"Holdings: {'ok, ' + str(holdings['aantal']) + ' aandelen' if holdings['ok'] else holdings['fout']}")


if __name__ == "__main__":
    main()
