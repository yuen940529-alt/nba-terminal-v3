import json
import os
from datetime import datetime, timezone
import requests

TEAM_ZH = {
    "ATL": "老鷹", "BOS": "塞爾提克", "BKN": "籃網", "CHA": "黃蜂",
    "CHI": "公牛", "CLE": "騎士", "DAL": "獨行俠", "DEN": "金塊",
    "DET": "活塞", "GSW": "勇士", "HOU": "火箭", "IND": "溜馬",
    "LAC": "快艇", "LAL": "湖人", "MEM": "灰熊", "MIA": "熱火",
    "MIL": "公鹿", "MIN": "灰狼", "NOP": "鵜鶘", "NYK": "尼克",
    "OKC": "雷霆", "ORL": "魔術", "PHI": "76人", "PHX": "太陽",
    "POR": "拓荒者", "SAC": "國王", "SAS": "馬刺", "TOR": "暴龍",
    "UTA": "爵士", "WAS": "巫師",
}

SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"


def to_zh(abbr: str, fallback: str) -> str:
    return TEAM_ZH.get((abbr or "").upper(), fallback)


def main():
    resp = requests.get(SCOREBOARD_URL, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    games = []
    for event in data.get("events", []):
        comp = (event.get("competitions") or [{}])[0]
        competitors = comp.get("competitors") or []
        home = next((c for c in competitors if c.get("homeAway") == "home"), {})
        away = next((c for c in competitors if c.get("homeAway") == "away"), {})

        away_abbr = away.get("team", {}).get("abbreviation", "")
        home_abbr = home.get("team", {}).get("abbreviation", "")

        games.append({
            "id": event.get("id"),
            "date": event.get("date"),
            "status": comp.get("status", {}).get("type", {}).get("description", ""),
            "away_team": to_zh(away_abbr, away.get("team", {}).get("displayName", "客隊")),
            "away_score": away.get("score"),
            "home_team": to_zh(home_abbr, home.get("team", {}).get("displayName", "主隊")),
            "home_score": home.get("score"),
        })

    os.makedirs("data", exist_ok=True)
    output = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "games": games,
    }
    with open("data/latest_games.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
