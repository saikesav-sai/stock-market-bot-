# bot.py
# curl -X GET "https://api.telegram.org/bot8251679572:AAH0-6LyLzJDiIZWv_Ll8hLDw7fiVtCQA8E/sendMessage?chat_id=839651938&text=Hello+Sai,+your+bot+is+working!"

import json
import os
import time
from datetime import datetime

from alerts import send_telegram
from config import CANDLES_LIMIT, INTERVAL, POLL_INTERVAL, SYMBOL
from signals import compute_signals, fetch_ohlcv, latest_signals

STATE_FILE = "last_state.json"
LOG_FILE = "bot.log"

def log(msg):
    from datetime import timedelta, timezone

    # IST is UTC+5:30
    ist = timezone(timedelta(hours=5, minutes=30))
    ts = datetime.now(ist).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "+0530"
    line = f"[{ts}] {msg}"
    # print(line, flush=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

def format_signal_text(sig):
    t = sig.get("time")
    lines = [f"*{SYMBOL}* — signal at `{t}`"]
    if sig.get("long_entry"):
        lines.append("🚀 *LONG ENTRY*")
        lines.append(f"AVWAP: `{sig.get('avwap'):.6f}`")
    if sig.get("short_entry"):
        lines.append("💣 *SHORT ENTRY*")
        lines.append(f"AVWAP: `{sig.get('avwap'):.6f}`")
    if sig.get("liquidity_grab_up"):
        lines.append("⚠️ Liquidity Sweep above prev high (sweep high)")
    if sig.get("liquidity_grab_down"):
        lines.append("⚠️ Liquidity Sweep below prev low (sweep low)")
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

def main():
    log("Starting market-bot (standard)")
    state = load_state()
    last_notified = state.get("last_notified", {})
    while True:
        try:
            df = fetch_ohlcv(SYMBOL, INTERVAL, CANDLES_LIMIT)
            df = compute_signals(df)
            sig = latest_signals(df)
            
            # Debug logging
            close_val = sig.get('close')
            avwap_val = sig.get('avwap')
            rvol_val = sig.get('rvol')
            close_str = f"{close_val:.2f}" if close_val is not None else "N/A"
            avwap_str = f"{avwap_val:.2f}" if avwap_val is not None else "N/A"
            rvol_str = f"{rvol_val:.2f}" if rvol_val is not None else "N/A"
            log(f"Price: {close_str} | AVWAP: {avwap_str} | RVOL: {rvol_str}")
            log(f"Signals - Long: {sig.get('long_entry')} | Short: {sig.get('short_entry')} | Liq Up: {sig.get('liquidity_grab_up')} | Liq Down: {sig.get('liquidity_grab_down')}")
            
            # create a short key to identify unique event: time + signal flags
            key = f"{sig.get('time')}|L{int(sig.get('long_entry'))}|S{int(sig.get('short_entry'))}|LU{int(sig.get('liquidity_grab_up'))}|LD{int(sig.get('liquidity_grab_down'))}"
            if key != last_notified.get(SYMBOL):
                # Send notification only if some event present
                if any([sig.get("long_entry"), sig.get("short_entry"),
                        sig.get("liquidity_grab_up"), sig.get("liquidity_grab_down"),
                        sig.get("bullish_fvg_edge"), sig.get("bearish_fvg_edge"),
                        sig.get("bullish_ob_edge"), sig.get("bearish_ob_edge")]):
                    text = format_signal_text(sig)
                    ok = send_telegram(text)
                    if ok:
                        log("Sent Telegram: " + text.replace("\n", " | "))
                        last_notified[SYMBOL] = key
                        state["last_notified"] = last_notified
                        save_state(state)
                    else:
                        log("Telegram send failed, will retry next poll.")
                else:
                    # no interesting signals; update last_notified to avoid repeat on candle close
                    last_notified[SYMBOL] = key
                    state["last_notified"] = last_notified
                    save_state(state)
            else:
                # already notified for this key
                pass
        except Exception as e:
            log("Exception in main loop: " + str(e))
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
