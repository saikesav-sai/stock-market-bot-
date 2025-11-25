# Indian Stock Symbols Reference

## NSE (National Stock Exchange) Stocks
Use format: `SYMBOL.NS`

### Popular Indian Stocks:
- **INFY.NS** - Infosys
- **TCS.NS** - Tata Consultancy Services
- **RELIANCE.NS** - Reliance Industries
- **HDFCBANK.NS** - HDFC Bank
- **WIPRO.NS** - Wipro
- **ITC.NS** - ITC Limited
- **SBIN.NS** - State Bank of India
- **BHARTIARTL.NS** - Bharti Airtel
- **ICICIBANK.NS** - ICICI Bank
- **AXISBANK.NS** - Axis Bank
- **LT.NS** - Larsen & Toubro
- **MARUTI.NS** - Maruti Suzuki
- **HINDUNILVR.NS** - Hindustan Unilever
- **TATAMOTORS.NS** - Tata Motors
- **TATASTEEL.NS** - Tata Steel

## BSE (Bombay Stock Exchange) Stocks
Use format: `SYMBOL.BO`

Example: `INFY.BO`, `TCS.BO`, `RELIANCE.BO`

## Interval Limitations (Yahoo Finance)
- **1m** - Last 7 days only
- **2m, 5m, 15m, 30m** - Last 60 days
- **1h** - Last 2 years
- **1d** - All available history

## Setup Instructions

1. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

2. Update your `.env` file:
   ```
   MARKET_TYPE=stock
   SYMBOL=INFY.NS
   INTERVAL=15m
   ```

3. Run the bot:
   ```
   python bot.py
   ```

## Example Configurations

### Track Infosys on 15-minute chart:
```
MARKET_TYPE=stock
SYMBOL=INFY.NS
INTERVAL=15m
```

### Track TCS on 1-hour chart:
```
MARKET_TYPE=stock
SYMBOL=TCS.NS
INTERVAL=1h
```

### Track Bitcoin (crypto):
```
MARKET_TYPE=crypto
SYMBOL=BTCUSDT
INTERVAL=15m
```
