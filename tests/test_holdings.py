from fetch_test import parse_holdings

SAMPLE = '''iShares MSCI ACWI ETF
Fund Holdings as of,"Dec 04, 2026"
Inception Date,"Mar 26, 2008"
Shares Outstanding,"100,000,000.00"
\xa0
Ticker,Name,Sector,Asset Class,Market Value,Weight (%),Notional Value,Quantity,Price,Location,Exchange,Currency,FX Rate,Market Currency,Accrual Date
"NVDA","NVIDIA CORP","Information Technology","Equity","1,000.00","4.50","1,000.00","10.00","100.00","United States","NASDAQ","USD","1.00","USD","-"
"ASML","ASML HOLDING NV","Information Technology","Equity","500.00","0.60","500.00","1.00","500.00","Netherlands","Euronext Amsterdam","EUR","1.08","EUR","-"
"USD","USD CASH","Cash and/or Derivatives","Cash","10.00","0.01","10.00","10.00","1.00","United States","-","USD","1.00","USD","-"
\xa0
"The content contained herein is owned or licensed by BlackRock"
'''


def test_parse_holdings_keeps_only_equities():
    df = parse_holdings(SAMPLE)
    assert list(df["Ticker"]) == ["NVDA", "ASML"]


def test_parse_holdings_weights_are_numbers():
    df = parse_holdings(SAMPLE)
    assert df["Weight (%)"].tolist() == [4.5, 0.6]
    assert set(df["Sector"]) == {"Information Technology"}


def test_parse_holdings_rejects_unexpected_format():
    import pytest
    with pytest.raises(ValueError):
        parse_holdings("<html>Access denied</html>")
