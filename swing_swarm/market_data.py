"""Alpaca broad-universe discovery and technical swing-screening."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import re

import pandas as pd

from .config import Settings, get_settings

UNIVERSE_SAMPLE_SIZE = 250
ELIGIBLE_EXCHANGES = {"NASDAQ", "NYSE", "AMEX"}
EXCLUDED_SECURITY_TERMS = re.compile(
    r"\b(etf|exchange traded|fund|trust|preferred|warrant|unit|rights?|note|debenture|bond|depositary|depository|adr|acquisition company)\b",
    re.IGNORECASE,
)


def _asset_value(asset, key):
    return asset.get(key) if isinstance(asset, dict) else getattr(asset, key, None)


def discover_stock_universe(settings: Settings | None = None, *, as_of: date | None = None,
                            sample_size: int = UNIVERSE_SAMPLE_SIZE, assets=None) -> list[str]:
    """Rotate through Alpaca's tradable active U.S. exchange-listed common-stock universe."""
    cfg = settings or get_settings()
    if not cfg.alpaca_api_key or not cfg.alpaca_secret_key:
        raise RuntimeError("Add ALPACA_API_KEY and ALPACA_SECRET_KEY to .env to discover the stock universe.")
    if assets is None:
        from alpaca.trading.client import TradingClient
        from alpaca.trading.enums import AssetClass, AssetStatus
        from alpaca.trading.requests import GetAssetsRequest
        client = TradingClient(cfg.alpaca_api_key, cfg.alpaca_secret_key, paper=cfg.alpaca_paper)
        assets = client.get_all_assets(GetAssetsRequest(status=AssetStatus.ACTIVE, asset_class=AssetClass.US_EQUITY))
    eligible = []
    for asset in assets:
        symbol = str(_asset_value(asset, "symbol") or "").upper().strip()
        name = str(_asset_value(asset, "name") or "")
        exchange = _asset_value(asset, "exchange")
        exchange = str(getattr(exchange, "value", exchange) or "").upper()
        if not symbol or _asset_value(asset, "tradable") is not True or exchange not in ELIGIBLE_EXCHANGES:
            continue
        if EXCLUDED_SECURITY_TERMS.search(name):
            continue
        eligible.append(symbol)
    # Hash order avoids sorting the sample by ticker (which skews toward familiar names).
    ordered = sorted(set(eligible), key=lambda symbol: hashlib.sha256(symbol.encode()).digest())
    if len(ordered) <= sample_size:
        return ordered
    today = as_of or datetime.now().date()
    week = today.isocalendar()
    week_index = week.year * 53 + week.week
    start = (week_index * sample_size) % len(ordered)
    return (ordered[start:] + ordered[:start])[:sample_size]


def screen_technical_setups(frame: pd.DataFrame) -> pd.DataFrame:
    """Rank trend-continuation candidates; this is price/volume research, not valuation."""
    if frame.empty:
        return frame.copy()
    result = frame.copy()
    result["screen_pass"] = (
        (result["price"] >= 5.0) & (result["avg_dollar_volume_20d"] >= 5_000_000) &
        (result["price"] > result["sma_20"]) & (result["sma_20"] >= result["sma_50"]) &
        (result["sma_50"] > result["sma_50_10d_ago"]) &
        (result["change_20d_pct"] > 0) & (result["change_20d_pct"] <= 20) &
        (result["distance_from_20d_high_pct"] >= -8)
    )
    result["screen_score"] = (result["change_20d_pct"] + 0.35 * result["change_50d_pct"] -
                              0.25 * result["volatility_20d_pct"])
    result["screen_score"] = result["screen_score"].fillna(-1_000_000)
    result["screen_reasons"] = result.apply(_screen_reasons, axis=1)
    result["screen_status"] = result["screen_pass"].map({True: "qualified", False: "riskier fallback"})
    result = result.sort_values(["screen_pass", "screen_score"], ascending=[False, False]).reset_index(drop=True)
    result["screen_rank"] = range(1, len(result) + 1)
    return result


def _screen_reasons(row) -> str:
    reasons = []
    checks = [
        (row["price"] >= 5.0, "price below $5 floor"),
        (row["avg_dollar_volume_20d"] >= 5_000_000, "average dollar volume below $5M"),
        (pd.notna(row["sma_50"]), "less than 50 days of price history"),
        (row["price"] > row["sma_20"], "price at or below 20-day average"),
        (row["sma_20"] >= row["sma_50"], "20-day average below 50-day average"),
        (row["sma_50"] > row["sma_50_10d_ago"], "50-day average not rising"),
        (0 < row["change_20d_pct"] <= 20, "20-day momentum outside preferred range"),
        (row["distance_from_20d_high_pct"] >= -8, "more than 8% below 20-day high"),
    ]
    for passed, reason in checks:
        if not passed:
            reasons.append(reason)
    return "; ".join(reasons) if reasons else "meets preferred screen"


def stock_snapshot(symbols: list[str] | None = None, settings: Settings | None = None) -> pd.DataFrame:
    cfg = settings or get_settings()
    if not cfg.alpaca_api_key or not cfg.alpaca_secret_key:
        raise RuntimeError("Add ALPACA_API_KEY and ALPACA_SECRET_KEY to .env to load market data.")
    if symbols is None:
        symbols = discover_stock_universe(cfg)
    if not symbols:
        return pd.DataFrame()
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.enums import DataFeed
    from alpaca.data.timeframe import TimeFrame
    client = StockHistoricalDataClient(cfg.alpaca_api_key, cfg.alpaca_secret_key)
    end = datetime.now(timezone.utc)
    request = StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Day, feed=DataFeed.IEX,
                               start=end - timedelta(days=120), end=end)
    bars = client.get_stock_bars(request).df
    if bars.empty:
        return pd.DataFrame()
    frames = []
    for symbol, frame in bars.groupby(level=0):
        frame = frame.droplevel(0).sort_index()
        if len(frame) < 21:
            continue
        close = frame.close.astype(float)
        volume = frame.volume.astype(float)
        latest = frame.iloc[-1]
        returns = close.pct_change().dropna().tail(20)
        price = float(latest.close)
        sma_20 = float(close.tail(20).mean())
        sma_50 = float(close.tail(50).mean()) if len(close) >= 50 else float("nan")
        frames.append({"symbol": symbol, "price": price,
                       "change_20d_pct": float((price / close.iloc[-21] - 1) * 100),
                       "change_50d_pct": float((price / close.iloc[-51] - 1) * 100) if len(close) >= 51 else float("nan"),
                       "sma_20": sma_20, "sma_50": sma_50,
                       "sma_50_10d_ago": float(close.iloc[-60:-10].mean()) if len(close) >= 60 else float("nan"),
                       "avg_volume_20d": int(volume.tail(20).mean()),
                       "avg_dollar_volume_20d": float((close.tail(20) * volume.tail(20)).mean()),
                       "volatility_20d_pct": float(returns.std() * (20 ** 0.5) * 100),
                       "distance_from_20d_high_pct": float((price / frame.high.astype(float).tail(20).max() - 1) * 100),
                       "as_of": str(frame.index[-1])})
    if not frames:
        return pd.DataFrame()
    result = screen_technical_setups(pd.DataFrame(frames))
    return result.head(12).reset_index(drop=True)
