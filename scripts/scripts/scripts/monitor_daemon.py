import os
import time
import requests

ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "").strip()
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "300"))


def send_tg(text: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": CHAT_ID, "text": text}, timeout=15)
        print("TG status:", r.status_code)
    except Exception as e:
        print("TG error:", e)


def check_nba_odds() -> int:
    if not ODDS_API_KEY:
        print("Missing ODDS_API_KEY")
        return 0
    url = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds/"
    params = {
        "apiKey": ODDS_API_KEY,
        "regions": "us",
        "markets": "spreads,totals",
        "oddsFormat": "american",
    }
    r = requests.get(url, params=params, timeout=20)
    print("Odds API status:", r.status_code, "Remaining:", r.headers.get("x-requests-remaining"))
    r.raise_for_status()
    data = r.json()
    return len(data) if isinstance(data, list) else 0


def main() -> None:
    print("NBA monitor daemon started.")
    send_tg("✅ NBA 終端 v3 背景監控已啟動")
    while True:
        try:
            count = check_nba_odds()
            print(f"Fetched {count} NBA games.")
        except Exception as e:
            print("Loop error:", e)
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
