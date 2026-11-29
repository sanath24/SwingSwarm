from datetime import datetime, timedelta, timezone

import pandas as pd

from .config import Settings, get_settings


def stock_snapshot(symbols: list[str], settings: Settings | None = None) -> pd.DataFrame:
    cfg = settings or get_settings()
    if not cfg.alpaca_api_key or not cfg.alpaca_secret_key:
        raise RuntimeError("Add ALPACA_API_KEY and ALPACA_SECRET_KEY to .env to load market data.")
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.enums import DataFeed
    from alpaca.data.timeframe import TimeFrame
    client = StockHistoricalDataClient(cfg.alpaca_api_key, cfg.alpaca_secret_key)
    end = datetime.now(timezone.utc)
    request = StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Day, feed=DataFeed.IEX,
                               start=end - timedelta(days=45), end=end)
    bars = client.get_stock_bars(request).df
    if bars.empty:
        return pd.DataFrame()
    frames = []
    for symbol, frame in bars.groupby(level=0):
        frame = frame.droplevel(0).sort_index()
        if len(frame) < 21: continue
        latest, prior = frame.iloc[-1], frame.iloc[-21]
        frames.append({"symbol": symbol, "price": float(latest.close),
                       "change_20d_pct": float((latest.close / prior.close - 1) * 100),
                       "avg_volume_20d": int(frame.volume.tail(20).mean()),
                       "as_of": str(frame.index[-1])})
    return pd.DataFrame(frames).sort_values("avg_volume_20d", ascending=False) if frames else pd.DataFrame()
