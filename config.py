# config.py
import os

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
AUTHORIZED_USERS = os.getenv("AUTHORIZED_USERS")
# Parse chat IDs as comma-separated list for multiple recipients
AUTHORIZED_USERSS = [cid.strip() for cid in AUTHORIZED_USERS.split(",") if cid.strip()] if AUTHORIZED_USERS else []
# Comma-separated list of authorized Telegram user IDs
AUTHORIZED_USERS = os.getenv("AUTHORIZED_USERS", "").split(",")
AUTHORIZED_USERS = [uid.strip() for uid in AUTHORIZED_USERS if uid.strip()]
MARKET_TYPE = os.getenv("MARKET_TYPE", "crypto")  # "crypto", "stock", or "commodity"
SYMBOL = os.getenv("SYMBOL", "BTCUSDT")
INTERVAL = os.getenv("INTERVAL", "1m")
CANDLES_LIMIT = int(os.getenv("CANDLES_LIMIT", "500"))
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "30"))
RVOL_LENGTH = int(os.getenv("RVOL_LENGTH", "20"))
DISPLACEMENT_ATR_MULT = float(os.getenv("DISPLACEMENT_ATR_MULT", "1.5"))
