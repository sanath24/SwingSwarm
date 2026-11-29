import sys
from datetime import date
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from swing_swarm.config import Settings
from swing_swarm.market_data import discover_stock_universe, screen_technical_setups, stock_snapshot


def alpaca_modules(monkeypatch, client):
    names = ["alpaca", "alpaca.data", "alpaca.data.historical", "alpaca.data.requests", "alpaca.data.timeframe", "alpaca.data.enums"]
    modules = {name: ModuleType(name) for name in names}
    for name in names[:2]:
        modules[name].__path__ = []
    modules["alpaca.data.historical"].StockHistoricalDataClient = lambda key, secret: client
    modules["alpaca.data.requests"].StockBarsRequest = lambda **kwargs: kwargs
    modules["alpaca.data.timeframe"].TimeFrame = SimpleNamespace(Day="day")
    modules["alpaca.data.enums"].DataFeed = SimpleNamespace(IEX="iex")
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)


def test_stock_snapshot_rejects_missing_credentials():
    cfg = Settings(_env_file=None, alpaca_api_key="", alpaca_secret_key="")
    with pytest.raises(RuntimeError, match="ALPACA_API_KEY"):
        stock_snapshot(["AAPL"], cfg)


def test_stock_snapshot_returns_empty_for_no_bars(monkeypatch):
    client = SimpleNamespace(get_stock_bars=lambda request: SimpleNamespace(df=pd.DataFrame()))
    alpaca_modules(monkeypatch, client)
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    assert stock_snapshot(["AAPL"], cfg).empty


@pytest.mark.parametrize("count", [0, 20])
def test_stock_snapshot_skips_symbols_with_fewer_than_21_bars(monkeypatch, count):
    index = pd.MultiIndex.from_product([["AAPL"], pd.date_range("2026-01-01", periods=count, tz="UTC")])
    bars = pd.DataFrame({"close": range(100, 100 + count), "high": range(101, 101 + count),
                         "volume": [1000] * count}, index=index)
    client = SimpleNamespace(get_stock_bars=lambda request: SimpleNamespace(df=bars))
    alpaca_modules(monkeypatch, client)
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    assert stock_snapshot(["AAPL"], cfg).empty


def test_stock_snapshot_calculates_latest_summary(monkeypatch):
    count = 60
    index = pd.MultiIndex.from_product([["AAPL"], pd.date_range("2026-01-01", periods=count, tz="UTC")])
    bars = pd.DataFrame({"close": range(100, 100 + count), "high": range(101, 101 + count),
                         "volume": [1_000_000] * count}, index=index)
    requests = []

    class Client:
        def get_stock_bars(self, request):
            requests.append(request)
            return SimpleNamespace(df=bars)

    alpaca_modules(monkeypatch, Client())
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    result = stock_snapshot(["AAPL"], cfg)
    assert result.iloc[0]["symbol"] == "AAPL"
    assert result.iloc[0]["price"] == 159
    assert result.iloc[0]["change_20d_pct"] == pytest.approx((159 / 139 - 1) * 100)
    assert result.iloc[0]["avg_volume_20d"] == 1_000_000
    assert result.iloc[0]["screen_pass"]
    assert requests and requests[0]["symbol_or_symbols"] == ["AAPL"]
    assert requests[0]["feed"] == "iex"


def test_stock_snapshot_returns_lower_quality_fallback_when_screen_has_no_qualified_setups(monkeypatch):
    count = 25
    index = pd.MultiIndex.from_product([["XYZ"], pd.date_range("2026-01-01", periods=count, tz="UTC")])
    bars = pd.DataFrame({"close": range(100, 100 + count), "high": range(101, 101 + count),
                         "volume": [1000] * count}, index=index)
    client = SimpleNamespace(get_stock_bars=lambda request: SimpleNamespace(df=bars))
    alpaca_modules(monkeypatch, client)
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    result = stock_snapshot(["XYZ"], cfg)
    assert len(result) == 1
    assert result.iloc[0]["screen_status"] == "riskier fallback"
    assert "less than 50 days" in result.iloc[0]["screen_reasons"]


def test_universe_excludes_etfs_otc_and_nontradable_then_rotates_sample():
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    assets = [
        {"symbol": f"AAA{i}", "name": "Example Class A Common Stock", "exchange": "NASDAQ", "tradable": True}
        for i in range(8)
    ] + [
        {"symbol": "FUND", "name": "Example ETF Fund", "exchange": "NYSE", "tradable": True},
        {"symbol": "OTC", "name": "Example Common Stock", "exchange": "OTC", "tradable": True},
        {"symbol": "HOLD", "name": "Example Common Stock", "exchange": "NYSE", "tradable": False},
    ]
    first = discover_stock_universe(cfg, as_of=date(2026, 1, 4), sample_size=3, assets=assets)
    next_week = discover_stock_universe(cfg, as_of=date(2026, 1, 11), sample_size=3, assets=assets)
    assert len(first) == 3 and len(next_week) == 3
    assert set(first).issubset({f"AAA{i}" for i in range(8)})
    assert first != next_week


def test_technical_screen_prioritizes_liquid_uptrend_and_rejects_weak_setups():
    rows = pd.DataFrame([
        {"symbol": "GOOD", "price": 100, "avg_dollar_volume_20d": 10_000_000, "sma_20": 98,
         "sma_50": 95, "sma_50_10d_ago": 93, "change_20d_pct": 5, "change_50d_pct": 9,
         "distance_from_20d_high_pct": -2, "volatility_20d_pct": 6},
        {"symbol": "WEAK", "price": 10, "avg_dollar_volume_20d": 1_000_000, "sma_20": 11,
         "sma_50": 12, "sma_50_10d_ago": 13, "change_20d_pct": -3, "change_50d_pct": -5,
         "distance_from_20d_high_pct": -20, "volatility_20d_pct": 10},
    ])
    result = screen_technical_setups(rows)
    assert result.iloc[0]["symbol"] == "GOOD"
    assert result.iloc[0]["screen_pass"]
    assert not result.iloc[1]["screen_pass"]
    assert result.iloc[1]["screen_status"] == "riskier fallback"
    assert "volume below" in result.iloc[1]["screen_reasons"]
