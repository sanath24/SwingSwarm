import sys
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from swing_swarm.config import Settings
from swing_swarm.market_data import stock_snapshot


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
    bars = pd.DataFrame({"close": range(100, 100 + count), "volume": [1000] * count}, index=index)
    client = SimpleNamespace(get_stock_bars=lambda request: SimpleNamespace(df=bars))
    alpaca_modules(monkeypatch, client)
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    assert stock_snapshot(["AAPL"], cfg).empty


def test_stock_snapshot_calculates_latest_summary(monkeypatch):
    count = 22
    index = pd.MultiIndex.from_product([["AAPL"], pd.date_range("2026-01-01", periods=count, tz="UTC")])
    bars = pd.DataFrame({"close": range(100, 100 + count), "volume": range(1000, 1000 + count)}, index=index)
    requests = []

    class Client:
        def get_stock_bars(self, request):
            requests.append(request)
            return SimpleNamespace(df=bars)

    alpaca_modules(monkeypatch, Client())
    cfg = Settings(_env_file=None, alpaca_api_key="key", alpaca_secret_key="secret")
    result = stock_snapshot(["AAPL"], cfg)
    assert result.iloc[0]["symbol"] == "AAPL"
    assert result.iloc[0]["price"] == 121
    assert result.iloc[0]["change_20d_pct"] == pytest.approx((121 / 101 - 1) * 100)
    assert result.iloc[0]["avg_volume_20d"] == int(sum(range(1002, 1022)) / 20)
    assert requests and requests[0]["symbol_or_symbols"] == ["AAPL"]
    assert requests[0]["feed"] == "iex"
