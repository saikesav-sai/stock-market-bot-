import requests
from config import TELEGRAM_BOT_TOKEN, AUTHORIZED_USERSS

TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

def send_telegram(text, parse_mode="Markdown"):
    """Send message to all configured chat IDs"""
    if not AUTHORIZED_USERSS:
        print("No chat IDs configured")
        return False
    
    success_count = 0
    fail_count = 0
    
    # print(f"[ALERT] Sending message to {len(AUTHORIZED_USERSS)} chat(s)")
    
    for chat_id in AUTHORIZED_USERSS:
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode
        }
        try:
            r = requests.post(TELEGRAM_API, json=payload, timeout=10)
            r.raise_for_status()
            # print(f"[ALERT] ✓ Sent to chat_id: {chat_id}")
            success_count += 1
        except Exception as e:
            print(f"[ALERT] ✗ Failed for chat_id {chat_id}: {e}")
            fail_count += 1
    
    # print(f"[ALERT] Summary: {success_count} sent, {fail_count} failed")
    # Return True if at least one message was sent successfully
    return success_count > 0
