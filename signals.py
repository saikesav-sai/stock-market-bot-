# signals.py
import time
from datetime import datetime
from typing import Optional, Tuple

import numpy as np
import pandas as pd
import requests
from config import (CANDLES_LIMIT, DISPLACEMENT_ATR_MULT, INTERVAL,
                    MARKET_TYPE, RVOL_LENGTH, SYMBOL)

BINANCE_KLINES = "https://api.binance.com/api/v3/klines"

def fetch_ohlcv(symbol=SYMBOL, interval=INTERVAL, limit=CANDLES_LIMIT, market_type=None) -> pd.DataFrame:
    """
    Fetch OHLCV data for the given symbol.
    If market_type is not specified, auto-detect based on symbol format.
    """
    # Auto-detect market type if not specified
    if market_type is None:
        if "=F" in symbol:
            market_type = "commodity"
        elif ".NS" in symbol or ".BO" in symbol or symbol.startswith("^") or ".L" in symbol or ".DE" in symbol or ".T" in symbol or ".TO" in symbol or ".AX" in symbol or ".PA" in symbol or ".HK" in symbol or ".SS" in symbol or ".KS" in symbol or ".KQ" in symbol or ".SA" in symbol:
            market_type = "stock"
        else:
            # Check if it looks like a crypto pair (ends with USDT, BUSD, BTC, ETH, etc.)
            crypto_suffixes = ["USDT", "BUSD", "BTC", "ETH", "BNB", "USDC", "DAI"]
            if any(symbol.endswith(suffix) for suffix in crypto_suffixes):
                market_type = "crypto"
            else:
                # Default to using global MARKET_TYPE
                market_type = MARKET_TYPE
    
    if market_type in ["stock", "commodity"]:
        return fetch_stock_data(symbol, interval, limit)
    else:
        return fetch_crypto_data(symbol, interval, limit)

def fetch_crypto_data(symbol, interval, limit) -> pd.DataFrame:
    """Fetch crypto data from Binance"""
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    r = requests.get(BINANCE_KLINES, params=params, timeout=10)
    r.raise_for_status()
    data = r.json()
    df = pd.DataFrame(data, columns=[
        "open_time","open","high","low","close","volume","close_time",
        "quote_av","trades","tb_base_av","tb_quote_av","ignore"
    ])
    df = df[["open_time","open","high","low","close","volume","close_time"]]
    df[["open","high","low","close","volume"]] = df[["open","high","low","close","volume"]].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms")
    df.set_index("open_time", inplace=True)
    return df
    

def fetch_stock_data(symbol, interval, limit) -> pd.DataFrame:
    """Fetch stock/commodity data from Yahoo Finance"""
    import yfinance as yf

    # Map interval format: 1m, 5m, 15m, 1h, 1d
    yf_interval = interval
    
    # Determine period based on interval and limit
    # Yahoo Finance has limitations on historical data for intraday
    interval_to_period = {
        "1m": "7d",    # max 7 days for 1min
        "2m": "60d",   # max 60 days for 2min
        "5m": "60d",
        "15m": "60d",
        "30m": "60d",
        "1h": "730d",  # max 2 years for hourly
        "1d": "max"    # max available for daily
    }
    period = interval_to_period.get(interval, "60d")
    
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval=yf_interval)
    
    if df.empty:
        raise ValueError(f"No data returned for {symbol}")
    
    # Rename columns to match Binance format
    df.columns = [col.lower() for col in df.columns]
    df = df[["open", "high", "low", "close", "volume"]]
    
    # Limit to requested number of candles
    df = df.tail(limit)
    
    # Add close_time (end of candle)
    df["close_time"] = df.index
    
    return df

# Basic indicators
def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length, min_periods=1).mean()

def atr(df: pd.DataFrame, length=14) -> pd.Series:
    high = df['high']
    low = df['low']
    close = df['close']
    tr1 = high - low
    tr2 = (high - close.shift(1)).abs()
    tr3 = (low - close.shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(length, min_periods=1).mean()

# Pivot detection (confirmed pivot with swingLen)
def pivots(df: pd.DataFrame, swing_len=3) -> Tuple[pd.Series, pd.Series]:
    # Simple non-repainting pivot detection using rolling windows
    high = df['high']
    low = df['low']
    ph = high[(high.shift(swing_len) < high) & (high.shift(-swing_len) < high)]
    pl = low[(low.shift(swing_len) > low) & (low.shift(-swing_len) > low)]
    ph = ph.reindex(df.index)
    pl = pl.reindex(df.index)
    return ph, pl

def compute_signals(df: pd.DataFrame, swing_len=3, rvol_len=RVOL_LENGTH, displacement_atr_mult=DISPLACEMENT_ATR_MULT):
    df = df.copy()
    df["hlc3"] = (df["high"] + df["low"] + df["close"]) / 3.0
    df["vol_ma"] = sma(df["volume"], rvol_len)
    df["rvol"] = df["volume"] / df["vol_ma"].replace(0, np.nan)
    df["atr"] = atr(df, length=14)

    ph, pl = pivots(df, swing_len)
    df["pivot_high"] = ph
    df["pivot_low"] = pl

    # prev confirmed pivot values (last non-null)
    df["prev_high"] = df["pivot_high"].ffill().shift(0)  # keep pivot at its pivot bar
    df["prev_low"] = df["pivot_low"].ffill().shift(0)

    # Market structure break
    df["bos_up"] = (df["close"] > df["prev_high"]) & df["prev_high"].notna()
    df["bos_down"] = (df["close"] < df["prev_low"]) & df["prev_low"].notna()

    # Liquidity Sweeps (wick beyond pivot then close back inside)
    df["liquidity_grab_up"] = (df["high"] > df["prev_high"]) & (df["close"] < df["prev_high"]) & df["prev_high"].notna()
    df["liquidity_grab_down"] = (df["low"] < df["prev_low"]) & (df["close"] > df["prev_low"]) & df["prev_low"].notna()

    # AVWAP anchored to last liquidity sweep
    # We'll compute cumulative streams: loop from oldest to newest, resetting at sweep
    cumulative_pv = []
    cumulative_v = []
    pv = 0.0
    v = 0.0
    for i, row in df.iterrows():
        if row["liquidity_grab_up"] or row["liquidity_grab_down"]:
            pv = 0.0
            v = 0.0
        pv += row["hlc3"] * row["volume"]
        v += row["volume"]
        cumulative_pv.append(pv)
        cumulative_v.append(v)
    df["cumulative_pv"] = cumulative_pv
    df["cumulative_v"] = cumulative_v
    df["avwap"] = df["cumulative_pv"] / df["cumulative_v"].replace(0, np.nan)

    # Displacement (use wick/body logic)
    df["displacement_up"] = (df["bos_up"]) & ((df["close"] - df["low"]) > displacement_atr_mult * df["atr"]) & (df["rvol"] > 1.0)
    df["displacement_down"] = (df["bos_down"]) & ((df["high"] - df["close"]) > displacement_atr_mult * df["atr"]) & (df["rvol"] > 1.0)

    # Edge-triggered FVG and OB detection (we only mark the bar when gap/candle occurs)
    df["bullish_fvg"] = (df["low"].shift(1) > df["high"].shift(2))
    df["bearish_fvg"] = (df["high"].shift(1) < df["low"].shift(2))
    
    df["bullish_fvg_edge"] = df["bullish_fvg"].astype(bool) & (~df["bullish_fvg"].shift(1).astype(bool))
    df["bearish_fvg_edge"] = df["bearish_fvg"].astype(bool) & (~df["bearish_fvg"].shift(1).astype(bool))

    df["bullish_ob_edge"] = (
        df["bos_up"].astype(bool)
        & (df["open"].shift(1) > df["close"].shift(1))
        & (~(df["open"].shift(2) > df["close"].shift(2)))
    )

    df["bearish_ob_edge"] = (
        df["bos_down"].astype(bool)
        & (df["close"].shift(1) > df["open"].shift(1))
        & (~(df["close"].shift(2) > df["open"].shift(2)))
    )

    # Entry rules (last closed candle crossing avwap + displacement)
    df["long_entry"] = (df["close"] > df["avwap"]) & df["displacement_up"] & (~df["close"].shift(1).gt(df["avwap"].shift(1)))
    df["short_entry"] = (df["close"] < df["avwap"]) & df["displacement_down"] & (~df["close"].shift(1).lt(df["avwap"].shift(1)))

    return df

# Helper to get last row and determine new signals only
def latest_signals(df: pd.DataFrame):
    last = df.iloc[-1]
    signals = {}
    signals["long_entry"] = bool(last["long_entry"])
    signals["short_entry"] = bool(last["short_entry"])
    signals["liquidity_grab_up"] = bool(last["liquidity_grab_up"])
    signals["liquidity_grab_down"] = bool(last["liquidity_grab_down"])
    signals["bullish_fvg_edge"] = bool(last["bullish_fvg_edge"])
    signals["bearish_fvg_edge"] = bool(last["bearish_fvg_edge"])
    signals["bullish_ob_edge"] = bool(last["bullish_ob_edge"])
    signals["bearish_ob_edge"] = bool(last["bearish_ob_edge"])
    signals["rvol"] = float(last["rvol"]) if not pd.isna(last["rvol"]) else None
    signals["avwap"] = float(last["avwap"]) if not pd.isna(last["avwap"]) else None
    signals["atr"] = float(last["atr"]) if not pd.isna(last["atr"]) else None
    signals["close"] = float(last["close"]) if not pd.isna(last["close"]) else None
    signals["time"] = str(last.name)
    return signals
