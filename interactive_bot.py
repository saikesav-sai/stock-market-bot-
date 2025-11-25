"""
Interactive Telegram Bot for Market Signal Alerts
Allows users to start/stop monitoring, select charts, and receive alerts
"""

import asyncio
import json
import os
import threading
import time
from datetime import datetime

from alerts import send_telegram
from config import (AUTHORIZED_USERS, CANDLES_LIMIT, INTERVAL, POLL_INTERVAL,
                    TELEGRAM_BOT_TOKEN)
from signals import compute_signals, fetch_ohlcv, latest_signals
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

STATE_FILE = "last_state.json"
LOG_FILE = "bot.log"

# Predefined chart options
CHART_OPTIONS = {
    "crypto": {
        "BTC/USDT": {"symbol": "BTCUSDT", "market": "crypto", "name": "Bitcoin"},
        "ETH/USDT": {"symbol": "ETHUSDT", "market": "crypto", "name": "Ethereum"},
        "BNB/USDT": {"symbol": "BNBUSDT", "market": "crypto", "name": "Binance Coin"},
        "SOL/USDT": {"symbol": "SOLUSDT", "market": "crypto", "name": "Solana"},
    },
    "stocks": {
        "INFY": {"symbol": "INFY.NS", "market": "stock", "name": "Infosys"},
        "TCS": {"symbol": "TCS.NS", "market": "stock", "name": "TCS"},
        "RELIANCE": {"symbol": "RELIANCE.NS", "market": "stock", "name": "Reliance"},
        "HDFCBANK": {"symbol": "HDFCBANK.NS", "market": "stock", "name": "HDFC Bank"},
        "WIPRO": {"symbol": "WIPRO.NS", "market": "stock", "name": "Wipro"},
    },
    "indices": {
        "NIFTY50": {"symbol": "^NSEI", "market": "stock", "name": "NIFTY 50"},
        "SENSEX": {"symbol": "^BSESN", "market": "stock", "name": "SENSEX"},
        "FTSE100": {"symbol": "^FTSE", "market": "stock", "name": "FTSE 100"},
        "S&P500": {"symbol": "^GSPC", "market": "stock", "name": "S&P 500"},
        "NASDAQ": {"symbol": "^IXIC", "market": "stock", "name": "NASDAQ"},
    },
    "commodities": {
        "GOLD": {"symbol": "GC=F", "market": "commodity", "name": "Gold Futures"},
        "SILVER": {"symbol": "SI=F", "market": "commodity", "name": "Silver Futures"},
        "CRUDE_OIL": {"symbol": "CL=F", "market": "commodity", "name": "Crude Oil (WTI)"},
        "BRENT_OIL": {"symbol": "BZ=F", "market": "commodity", "name": "Brent Crude Oil"},
        "NATURAL_GAS": {"symbol": "NG=F", "market": "commodity", "name": "Natural Gas"},
        "COPPER": {"symbol": "HG=F", "market": "commodity", "name": "Copper Futures"},
        "PLATINUM": {"symbol": "PL=F", "market": "commodity", "name": "Platinum Futures"},
        "PALLADIUM": {"symbol": "PA=F", "market": "commodity", "name": "Palladium Futures"},
    }
}

# Bot state
bot_state = {
    "running": False,
    "current_symbol": None,
    "current_market": None,
    "current_name": None,
    "monitoring_thread": None,
    "awaiting_custom_symbol": False,
}


def log(msg):
    from datetime import timedelta, timezone

    # IST is UTC+5:30
    ist = timezone(timedelta(hours=5, minutes=30))
    ts = datetime.now(ist).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "+0530"
    line = f"[{ts}] {msg}"
    # print(line, flush=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def is_authorized(user_id: int) -> bool:
    """Check if user is authorized to use the bot"""
    if not AUTHORIZED_USERS:
        # If no users specified, allow all (backwards compatibility)
        return True
    return str(user_id) in AUTHORIZED_USERS


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def format_signal_text(sig, symbol_name):
    t = sig.get("time")
    lines = [f"*{symbol_name}* — signal at `{t}`"]
    if sig.get("long_entry"):
        lines.append("🚀 *LONG ENTRY*")
        avwap = sig.get('avwap')
        if avwap:
            lines.append(f"AVWAP: `{avwap:.6f}`")
    if sig.get("short_entry"):
        lines.append("💣 *SHORT ENTRY*")
        avwap = sig.get('avwap')
        if avwap:
            lines.append(f"AVWAP: `{avwap:.6f}`")
    if sig.get("liquidity_grab_up"):
        lines.append("⚠️ Liquidity Sweep above prev high")
    if sig.get("liquidity_grab_down"):
        lines.append("⚠️ Liquidity Sweep below prev low")
    if sig.get("bullish_fvg_edge"):
        lines.append("🟣 Bullish FVG formed")
    if sig.get("bearish_fvg_edge"):
        lines.append("🟣 Bearish FVG formed")
    if sig.get("bullish_ob_edge"):
        lines.append("🟤 Bullish Order Block")
    if sig.get("bearish_ob_edge"):
        lines.append("🟤 Bearish Order Block")
    if sig.get("rvol") is not None:
        lines.append(f"RVOL: `{sig.get('rvol'):.2f}`")
    return "\n".join(lines)


def monitoring_loop():
    """Background thread that monitors the selected chart"""
    log("Monitoring thread started")
    state = load_state()
    last_notified = state.get("last_notified", {})
    
    while bot_state["running"]:
        try:
            symbol = bot_state["current_symbol"]
            market_type = bot_state.get("current_market")
            if not symbol:
                time.sleep(5)
                continue
                
            df = fetch_ohlcv(symbol, INTERVAL, CANDLES_LIMIT, market_type=market_type)
            df = compute_signals(df)
            sig = latest_signals(df)
            
            # Debug logging
            close_val = sig.get('close')
            avwap_val = sig.get('avwap')
            rvol_val = sig.get('rvol')
            close_str = f"{close_val:.2f}" if close_val is not None else "N/A"
            avwap_str = f"{avwap_val:.2f}" if avwap_val is not None else "N/A"
            rvol_str = f"{rvol_val:.2f}" if rvol_val is not None else "N/A"
            # log(f"[{bot_state['current_name']}] Price: {close_str} | AVWAP: {avwap_str} | RVOL: {rvol_str}")
            
            # Create unique key for this signal
            key = f"{sig.get('time')}|L{int(sig.get('long_entry'))}|S{int(sig.get('short_entry'))}|LU{int(sig.get('liquidity_grab_up'))}|LD{int(sig.get('liquidity_grab_down'))}"
            
            if key != last_notified.get(symbol):
                # Check if any signal is present
                if any([sig.get("long_entry"), sig.get("short_entry"),
                        sig.get("liquidity_grab_up"), sig.get("liquidity_grab_down"),
                        sig.get("bullish_fvg_edge"), sig.get("bearish_fvg_edge"),
                        sig.get("bullish_ob_edge"), sig.get("bearish_ob_edge")]):
                    text = format_signal_text(sig, bot_state["current_name"])
                    ok = send_telegram(text)
                    if ok:
                        log("Sent Telegram alert: " + text.replace("\n", " | "))
                        last_notified[symbol] = key
                        state["last_notified"] = last_notified
                        save_state(state)
                    else:
                        log("Telegram send failed, will retry next poll.")
                else:
                    # Update state to avoid re-checking
                    last_notified[symbol] = key
                    state["last_notified"] = last_notified
                    save_state(state)
                    
        except Exception as e:
            log(f"Exception in monitoring loop: {e}")
            
        time.sleep(POLL_INTERVAL)
    
    log("Monitoring thread stopped")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message with main menu"""
    user_id = update.effective_user.id
    username = update.effective_user.username or update.effective_user.first_name
    
    log(f"Start command from user {username} (ID: {user_id})")
    
    if not is_authorized(user_id):
        await update.message.reply_text(
            "🚫 *Access Denied*\n\n"
            "You are not authorized to use this bot.\n\n"
            f"Your User ID: `{user_id}`\n\n"
            "Contact the bot owner to request access.",
            parse_mode="Markdown"
        )
        log(f"Unauthorized access attempt by user {username} (ID: {user_id})")
        return
    
    keyboard = [
        [InlineKeyboardButton("📊 Select Chart", callback_data="select_chart")],
        [InlineKeyboardButton("▶️ Start Monitoring", callback_data="start_monitoring")],
        [InlineKeyboardButton("⏸️ Stop Monitoring", callback_data="stop_monitoring")],
        [InlineKeyboardButton("ℹ️ Status", callback_data="status")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "🤖 *Market Signal Bot*\n\n"
        "Select a chart and start monitoring to receive real-time trading signals!\n\n"
        "Features:\n"
        "• Liquidity sweeps detection\n"
        "• Fair Value Gaps (FVG)\n"
        "• Order Blocks\n"
        "• AVWAP-based entries\n"
        "• Volume analysis",
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle button clicks"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if not is_authorized(user_id):
        await query.answer("🚫 Unauthorized access", show_alert=True)
        return
    
    await query.answer()
    
    if query.data == "select_chart":
        keyboard = [
            [InlineKeyboardButton("💰 Cryptocurrencies", callback_data="cat_crypto")],
            [InlineKeyboardButton("🇮🇳 Indian Stocks", callback_data="cat_stocks")],
            [InlineKeyboardButton("📈 Indices", callback_data="cat_indices")],
            [InlineKeyboardButton("🥇 Commodities", callback_data="cat_commodities")],
            [InlineKeyboardButton("✏️ Enter Custom Symbol", callback_data="custom_symbol")],
            [InlineKeyboardButton("« Back", callback_data="main_menu")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "📊 *Select Chart Category*",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    
    elif query.data == "custom_symbol":
        bot_state["awaiting_custom_symbol"] = True
        keyboard = [
            [InlineKeyboardButton("📚 Country Codes Help", callback_data="help_country_codes")],
            [InlineKeyboardButton("« Cancel", callback_data="select_chart")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "✏️ *Enter Custom Symbol*\n\n"
            "Remember to use Yahoo Finance format for stocks!\n\n"
            "Examples:\n"
            "• Crypto: `BTCUSDT`, `ETHUSDT`\n"
            "• 🇮🇳 India NSE: `INFY.NS`, `TCS.NS`\n"
            "• 🇮🇳 India BSE: `INFY.BO`\n"
            "• 🇺🇸 US Stocks: `AAPL`, `TSLA`, `MSFT`\n"
            "• 🇬🇧 UK Stocks: `SHEL.L`, `BP.L`\n"
            "• Indices: `^NSEI`, `^FTSE`, `^GSPC`\n"
            "• Commodities: `GC=F`, `CL=F`, `SI=F`\n\n"
            "Click 'Country Codes Help' to see all countries!\n\n"
            "Send the symbol as a text message:",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    
    elif query.data == "help_country_codes":
        keyboard = [[InlineKeyboardButton("« Back", callback_data="custom_symbol")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        help_text = (
            "📚 *Stock Exchange Suffixes*\n\n"
            "🇮🇳 *India*\n"
            "• `.NS` - NSE (National)\n"
            "• `.BO` - BSE (Bombay)\n\n"
            "🇺🇸 *United States*\n"
            "• No suffix (e.g., `AAPL`)\n\n"
            "🇬🇧 *United Kingdom*\n"
            "• `.L` - London Stock Exchange\n\n"
            "🇩🇪 *Germany*\n"
            "• `.DE` - Frankfurt (XETRA)\n\n"
            "🇯🇵 *Japan*\n"
            "• `.T` - Tokyo Stock Exchange\n\n"
            "🇨🇦 *Canada*\n"
            "• `.TO` - Toronto Stock Exchange\n\n"
            "🇦🇺 *Australia*\n"
            "• `.AX` - Australian Securities Exchange\n\n"
            "🇫🇷 *France*\n"
            "• `.PA` - Paris (Euronext)\n\n"
            "🇨🇳 *China/Hong Kong*\n"
            "• `.HK` - Hong Kong Stock Exchange\n"
            "• `.SS` - Shanghai Stock Exchange\n\n"
            "🇰🇷 *South Korea*\n"
            "• `.KS` - Korea Stock Exchange\n"
            "• `.KQ` - KOSDAQ\n\n"
            "🇧🇷 *Brazil*\n"
            "• `.SA` - São Paulo Stock Exchange\n\n"
            "💰 *Crypto*\n"
            "• No suffix (e.g., `BTCUSDT`)\n\n"
            "📈 *Indices*\n"
            "• `^` prefix (e.g., `^NSEI`, `^DJI`)\n\n"
            "🥇 *Commodities*\n"
            "• `=F` suffix for futures\n"
            "• Examples: `GC=F` (Gold), `CL=F` (Crude Oil), `SI=F` (Silver)"
        )
        await query.edit_message_text(
            help_text,
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    
    elif query.data.startswith("cat_"):
        category = query.data[4:]
        charts = CHART_OPTIONS.get(category, {})
        keyboard = []
        for key, info in charts.items():
            keyboard.append([InlineKeyboardButton(f"{info['name']}", callback_data=f"chart_{category}_{key}")])
            # print(f"Added button for {info['name']} with callback chart_{category}_{key}")
        keyboard.append([InlineKeyboardButton("« Back", callback_data="select_chart")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            f"Select a chart from *{category.replace('_', ' ').title()}*:",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    
    elif query.data.startswith("chart_"):
        parts = query.data.split("_", 2)
        category = parts[1]
        chart_key = parts[2]
        chart_info = CHART_OPTIONS[category][chart_key]
        
        bot_state["current_symbol"] = chart_info["symbol"]
        bot_state["current_market"] = chart_info["market"]
        bot_state["current_name"] = chart_info["name"]
        
        await query.edit_message_text(
            f"✅ Selected: *{chart_info['name']}* ({chart_info['symbol']})\n\n"
            f"Use the menu to start monitoring.",
            parse_mode="Markdown"
        )
        await show_main_menu(query)
    
    elif query.data == "start_monitoring":
        if not bot_state["current_symbol"]:
            await query.edit_message_text(
                "⚠️ Please select a chart first!",
                parse_mode="Markdown"
            )
            await show_main_menu(query)
        elif bot_state["running"]:
            await query.edit_message_text(
                f"ℹ️ Already monitoring *{bot_state['current_name']}*",
                parse_mode="Markdown"
            )
            await show_main_menu(query)
        else:
            # Check if thread is still alive from previous run
            if bot_state["monitoring_thread"] and bot_state["monitoring_thread"].is_alive():
                await query.edit_message_text(
                    f"⚠️ Monitoring thread already running. Please stop it first.",
                    parse_mode="Markdown"
                )
                await show_main_menu(query)
                return
            
            bot_state["running"] = True
            thread = threading.Thread(target=monitoring_loop, daemon=True)
            thread.start()
            bot_state["monitoring_thread"] = thread
            
            log(f"Started monitoring thread for {bot_state['current_name']}")
            
            await query.edit_message_text(
                f"▶️ Started monitoring *{bot_state['current_name']}*\n"
                f"Symbol: `{bot_state['current_symbol']}`\n"
                f"Interval: `{INTERVAL}`\n\n"
                f"You'll receive alerts when signals are detected!",
                parse_mode="Markdown"
            )
            await show_main_menu(query)
    
    elif query.data == "stop_monitoring":
        if bot_state["running"]:
            bot_state["running"] = False
            await query.edit_message_text(
                f"⏸️ Stopped monitoring *{bot_state['current_name']}*",
                parse_mode="Markdown"
            )
        else:
            await query.edit_message_text(
                "ℹ️ Monitoring is not active.",
                parse_mode="Markdown"
            )
        await show_main_menu(query)
    
    elif query.data == "status":
        if bot_state["running"]:
            status_text = (
                f"✅ *Status: Active*\n\n"
                f"Chart: *{bot_state['current_name']}*\n"
                f"Symbol: `{bot_state['current_symbol']}`\n"
                f"Market: `{bot_state['current_market']}`\n"
                f"Interval: `{INTERVAL}`\n"
                f"Poll Interval: `{POLL_INTERVAL}s`"
            )
        else:
            status_text = "⏸️ *Status: Stopped*\n\nNo active monitoring."
            if bot_state["current_symbol"]:
                status_text += f"\n\nLast selected: *{bot_state['current_name']}*"
        
        await query.edit_message_text(status_text, parse_mode="Markdown")
        await show_main_menu(query)
    
    elif query.data == "main_menu":
        await show_main_menu(query)


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages for custom symbol input"""
    user_id = update.effective_user.id
    
    if not is_authorized(user_id):
        await update.message.reply_text(
            "🚫 You are not authorized to use this bot.",
            parse_mode="Markdown"
        )
        return
    
    if not bot_state["awaiting_custom_symbol"]:
        return
    
    symbol = update.message.text.strip().upper()
    bot_state["awaiting_custom_symbol"] = False
    
    # Detect market type based on symbol format
    if "=F" in symbol:
        market_type = "commodity"
    elif ".NS" in symbol or ".BO" in symbol or symbol.startswith("^") or ".L" in symbol or ".DE" in symbol or ".T" in symbol or ".TO" in symbol or ".AX" in symbol or ".PA" in symbol or ".HK" in symbol or ".SS" in symbol or ".KS" in symbol or ".KQ" in symbol or ".SA" in symbol:
        market_type = "stock"
    elif any(symbol.endswith(suffix) for suffix in ["USDT", "BUSD", "BTC", "ETH", "BNB", "USDC", "DAI"]):
        market_type = "crypto"
    else:
        # Default to crypto for plain symbols
        market_type = "crypto"
    
    # Try to validate by fetching a small amount of data
    try:
        test_df = fetch_ohlcv(symbol, INTERVAL, 10, market_type=market_type)
        if test_df.empty:
            raise ValueError("No data returned")
        
        bot_state["current_symbol"] = symbol
        bot_state["current_market"] = market_type
        bot_state["current_name"] = symbol
        
        keyboard = [
            [InlineKeyboardButton("📊 Select Chart", callback_data="select_chart")],
            [InlineKeyboardButton("▶️ Start Monitoring", callback_data="start_monitoring")],
            [InlineKeyboardButton("⏸️ Stop Monitoring", callback_data="stop_monitoring")],
            [InlineKeyboardButton("ℹ️ Status", callback_data="status")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"✅ Symbol validated: *{symbol}*\n"
            f"Market Type: `{market_type}`\n\n"
            f"Use the menu to start monitoring.",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    except Exception as e:
        keyboard = [[InlineKeyboardButton("« Back to Chart Selection", callback_data="select_chart")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            f"❌ Invalid symbol: *{symbol}*\n\n"
            f"Error: `{str(e)}`\n\n"
            f"Please try again with a valid symbol.",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )


async def show_main_menu(query):
    """Display the main menu"""
    keyboard = [
        [InlineKeyboardButton("📊 Select Chart", callback_data="select_chart")],
        [InlineKeyboardButton("▶️ Start Monitoring", callback_data="start_monitoring")],
        [InlineKeyboardButton("⏸️ Stop Monitoring", callback_data="stop_monitoring")],
        [InlineKeyboardButton("ℹ️ Status", callback_data="status")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await query.message.reply_text(
            "🤖 *Main Menu*",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    except:
        pass


def main():
    """Start the interactive bot"""
    log("Starting Interactive Market Bot")
    
    # Create the Application
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    
    # Register handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    # Start the Bot
    log("Bot is running. Press Ctrl+C to stop.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
