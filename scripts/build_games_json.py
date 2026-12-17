import json
import os
from datetime import datetime, timedelta, timezone
import requests

TW_TZ = timezone(timedelta(hours=8))
WEEKDAY_ZH = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]

TEAM_ZH = {
    "ATL": "老鷹", "BOS": "塞爾提克", "BKN": "籃網", "CHA": "黃蜂",
    "CHI": "公牛", "CLE": "騎士", "DAL": "獨行俠", "DEN": "金塊",
    "DET": "活塞", "GSW": "勇士", "GS": "勇士", "HOU": "火箭",
    "IND": "溜馬", "LAC": "快艇", "LAL": "湖人", "MEM": "灰熊",
    "MIA": "熱火", "MIL": "公鹿", "MIN": "灰狼", "NOP": "鵜鶘",
    "NO": "鵜鶘", "NYK": "尼克", "NY": "尼克", "OKC": "雷霆",
    "ORL": "魔術", "PHI": "76人", "PHX": "太陽", "POR": "拓荒者",
    "SAC": "國王", "SAS": "馬刺", "SA": "馬刺", "TOR": "暴龍",
    "UTA": "爵士", "UTAH": "爵士", "WAS": "巫師", "WSH": "巫師",
}

POSITION_ZH = {
    "PG": "後", "SG": "後", "G": "後",
    "SF": "前", "PF": "前", "F": "前",
    "C": "中",
    "G-F": "後/前", "F-G": "後/前",
    "F-C": "前/中", "C-F": "前/中",
}

INJURY_STATUS_ZH = {
    "out": "缺陣",
    "doubtful": "高機率缺陣",
    "questionable": "出戰成疑",
    "day-to-day": "賽前決定是否上場",
    "probable": "大概率出戰",
    "suspension": "禁賽",
}

INJURY_PART_ZH = [
    ("achilles", "阿基里斯腱"),
    ("hamstring", "腿筋"),
    ("quadricep", "大腿"),
    ("quad", "大腿"),
    ("thigh", "大腿"),
    ("concussion", "腦震盪"),
    ("shoulder", "肩傷"),
    ("ankle", "腳踝"),
    ("knee", "膝部"),
    ("calf", "小腿"),
    ("groin", "鼠蹊部"),
    ("wrist", "手腕"),
    ("elbow", "手肘"),
    ("finger", "手指"),
    ("thumb", "手指"),
    ("hand", "手部"),
    ("foot", "腳傷"),
    ("toe", "腳趾"),
    ("hip", "臀部"),
    ("back", "背部"),
    ("neck", "頸部"),
    ("rib", "肋骨"),
    ("chest", "胸部"),
    ("abdom", "腹部"),
    ("leg", "腿傷"),
    ("illness", "生病"),
    ("flu", "生病"),
    ("sick", "生病"),
    ("personal", "個人因素"),
    ("rest", "輪休"),
]

SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUMMARY_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
TEAM_SCHEDULE_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team_id}/schedule"
OUTPUT_PATH = "data/latest_games.json"
MAX_ODDS_HISTORY = 20
HEADERS = {"User-Agent": "nba-terminal-v3/1.0"}


def to_zh(abbr: str, fallback: str) -> str:
    return TEAM_ZH.get((abbr or "").upper(), fallback)


def pos_to_zh(pos_abbr: str) -> str:
    key = (pos_abbr or "").strip().upper()
    return POSITION_ZH.get(key, key)


def status_to_zh(status_text: str) -> str:
    key = (status_text or "").strip().lower()
    return INJURY_STATUS_ZH.get(key, status_text or "未知")


def injury_part_to_zh(detail_text: str) -> str:
    raw = (detail_text or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for eng, zh in INJURY_PART_ZH:
        if eng in low:
            return zh
    return raw


def parse_int(val):
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def extract_score_int(val):
    if isinstance(val, dict):
        raw = val.get("value")
        if raw is None:
            raw = val.get("displayValue")
        return parse_int(raw)
    return parse_int(val)


def parse_line_number(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return 0.0 if val == 0 else float(val)
    text = str(val).strip().upper()
    if text in ("", "OFF", "-"):
        return None
    if text in ("PK", "EVEN"):
        return 0.0
    if text[0] in ("O", "U") and len(text) > 1:
        text = text[1:].strip()
    try:
        num = float(text)
        return 0.0 if num == 0 else num
    except ValueError:
        return None


def parse_iso_to_tw(iso_str: str):
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TW_TZ)
    except ValueError:
        return None


def format_return_date_label(date_str: str) -> str:
    if not date_str:
        return ""
    raw = str(date_str).strip()
    date_part = raw[:10]
    parts = date_part.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[1]}/{parts[2]}"
    return raw


def parse_made_attempted(val):
    if not val:
        return None, None
    parts = str(val).strip().replace("/", "-").split("-")
    if len(parts) != 2:
        return None, None
    return parse_int(parts[0]), parse_int(parts[1])


def calc_pct(made, att):
    if made is None or att is None or att <= 0:
        return None
    return round((made / att) * 100)


def avg_round(total, count):
    if count <= 0:
        return None
    return round(total / count, 1)


def lines_differ(a, b) -> bool:
    if not a or not b:
        return False
    for key in ("home_spread", "away_spread", "over_under"):
        if a.get(key) != b.get(key):
            return True
    return False


def match_side(team_id, team_abbr, home_id, home_abbr, away_id, away_abbr):
    t_id = str(team_id or "")
    if t_id and t_id == str(home_id or ""):
        return "home"
    if t_id and t_id == str(away_id or ""):
        return "away"
    t_zh = to_zh(team_abbr, "")
    if t_zh:
        if t_zh == to_zh(home_abbr, ""):
            return "home"
        if t_zh == to_zh(away_abbr, ""):
            return "away"
    return None


def load_previous_data():
    if not os.path.exists(OUTPUT_PATH):
        return {}, {}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            old_data = json.load(f)
        prev_games = {
            str(g.get("id")): g
            for g in (old_data.get("games") or [])
            if g.get("id") is not None
        }
        prev_teams = old_data.get("teams") if isinstance(old_data.get("teams"), dict) else {}
        return prev_games, prev_teams
    except (OSError, ValueError, TypeError):
        return {}, {}


def fetch_json(session, url: str, params=None, timeout=10):
    try:
        resp = session.get(url, params=params, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError):
        return None


def fetch_scoreboard_events(session, query_dates: list, target_tw_dates: set) -> list:
    events = []
    seen_ids = set()
    success_count = 0

    for d in query_dates:
        data = fetch_json(
            session,
            SCOREBOARD_URL,
            params={"dates": d.strftime("%Y%m%d")},
            timeout=15,
        )
        if data is None:
            continue
        success_count += 1
        for event in data.get("events") or []:
            event_id = str(event.get("id") or "")
            if not event_id or event_id in seen_ids:
                continue
            dt_tw = parse_iso_to_tw(event.get("date"))
            if dt_tw is None or dt_tw.date().isoformat() not in target_tw_dates:
                continue
            seen_ids.add(event_id)
            events.append((event, dt_tw))

    if success_count == 0:
        raise RuntimeError("Failed to fetch ESPN scoreboard for all target dates")

    events.sort(key=lambda item: item[1])
    return events


def extract_records(competitor: dict) -> dict:
    recs = {"overall": "", "home": "", "road": ""}
    for r in competitor.get("records") or []:
        r_type = (r.get("type") or r.get("name") or "").lower()
        summary = r.get("summary") or ""
        if r_type in ("total", "overall"):
            recs["overall"] = summary
        elif r_type == "home":
            recs["home"] = summary
        elif r_type in ("road", "away"):
            recs["road"] = summary
    return recs


def extract_linescores(competitor: dict) -> list:
    scores = []
    for item in competitor.get("linescores") or []:
        raw_val = item.get("value")
        val = parse_int(raw_val) if raw_val is not None else parse_int(item.get("displayValue"))
        if val is not None:
            scores.append(val)
    return scores


def fetch_team_schedule_summary(session, team_id: str, team_abbr: str, team_name_zh: str):
    if not team_id:
        return None
    data = fetch_json(
        session,
        TEAM_SCHEDULE_URL.format(team_id=team_id),
        params={"seasontype": 2},
        timeout=12,
    )
    if data is None:
        return None

    completed = []
    for event in data.get("events") or []:
        season_type = event.get("seasonType") or {}
        st_num = parse_int(season_type.get("type"))
        if st_num is not None and st_num != 2:
            continue

        comp = (event.get("competitions") or [{}])[0]
        status_type = (comp.get("status") or {}).get("type") or {}
        state = (status_type.get("state") or "").lower()
        if status_type.get("completed") is not True and state != "post":
            continue

        competitors = comp.get("competitors") or []
        me = next(
            (c for c in competitors if str((c.get("team") or {}).get("id") or "") == str(team_id)),
            None,
        )
        opp = next(
            (c for c in competitors if str((c.get("team") or {}).get("id") or "") != str(team_id)),
            None,
        )
        if not me or not opp:
            continue

        my_pts = extract_score_int(me.get("score"))
        opp_pts = extract_score_int(opp.get("score"))
        if my_pts is None or opp_pts is None:
            continue

        if my_pts > opp_pts:
            won = True
        elif opp_pts > my_pts:
            won = False
        else:
            won = bool(me.get("winner"))

        opp_team_obj = opp.get("team") or {}
        opp_id = str(opp_team_obj.get("id") or "")
        opp_abbr = opp_team_obj.get("abbreviation") or ""
        opp_name_zh = to_zh(opp_abbr, opp_team_obj.get("displayName") or "對手")
        dt_tw = parse_iso_to_tw(event.get("date"))
        tw_date = dt_tw.date().isoformat() if dt_tw else ""

        completed.append({
            "sort_key": event.get("date") or "",
            "id": str(event.get("id") or ""),
            "tw_date": tw_date,
            "opp_id": opp_id,
            "opp_abbr": opp_abbr,
            "opp_team": opp_name_zh,
            "home_away": (me.get("homeAway") or "").lower(),
            "pts": my_pts,
            "opp_pts": opp_pts,
            "result": "W" if won else "L",
        })

    completed.sort(key=lambda g: g["sort_key"])

    total_games = len(completed)
    wins = sum(1 for g in completed if g["result"] == "W")
    losses = total_games - wins
    home_games = [g for g in completed if g["home_away"] == "home"]
    road_games = [g for g in completed if g["home_away"] == "away"]
    home_w = sum(1 for g in home_games if g["result"] == "W")
    home_l = len(home_games) - home_w
    road_w = sum(1 for g in road_games if g["result"] == "W")
    road_l = len(road_games) - road_w

    streak = ""
    if completed:
        last_res = completed[-1]["result"]
        streak_len = 0
        for g in reversed(completed):
            if g["result"] == last_res:
                streak_len += 1
            else:
                break
        streak = f"{streak_len}連勝" if last_res == "W" else f"{streak_len}連敗"

    last10 = completed[-10:]
    l10_w = sum(1 for g in last10 if g["result"] == "W")
    l10_l = len(last10) - l10_w

    last_game = completed[-1] if completed else None
    games_desc = [
        {k: v for k, v in g.items() if k != "sort_key"}
        for g in reversed(completed)
    ]

    return {
        "id": str(team_id),
        "abbr": team_abbr,
        "name": team_name_zh,
        "overall": f"{wins}-{losses}",
        "home": f"{home_w}-{home_l}",
        "road": f"{road_w}-{road_l}",
        "streak": streak,
        "last_10": f"{l10_w}-{l10_l}",
        "avg_pts": avg_round(sum(g["pts"] for g in completed), total_games),
        "avg_opp_pts": avg_round(sum(g["opp_pts"] for g in completed), total_games),
        "last10_avg_pts": avg_round(sum(g["pts"] for g in last10), len(last10)),
        "last10_avg_opp_pts": avg_round(sum(g["opp_pts"] for g in last10), len(last10)),
        "last_game_id": last_game["id"] if last_game else "",
        "last_game_date": last_game["tw_date"] if last_game else "",
        "games": games_desc,
    }


def compute_head_to_head(away_data, home_data, away_id, home_id, away_team_zh, home_team_zh) -> dict:
    away_wins = 0
    home_wins = 0
    h2h_games = []

    source_games = (away_data or {}).get("games") or []
    if source_games and home_id:
        for g in source_games:
            if str(g.get("opp_id") or "") != str(home_id):
                continue
            if g.get("result") == "W":
                away_wins += 1
                winner = away_team_zh
            else:
                home_wins += 1
                winner = home_team_zh

            if g.get("home_away") == "home":
                g_home_team, g_home_score = away_team_zh, g.get("pts")
                g_away_team, g_away_score = home_team_zh, g.get("opp_pts")
            else:
                g_away_team, g_away_score = away_team_zh, g.get("pts")
                g_home_team, g_home_score = home_team_zh, g.get("opp_pts")

            h2h_games.append({
                "id": g.get("id"),
                "tw_date": g.get("tw_date"),
                "away_team": g_away_team,
                "away_score": g_away_score,
                "home_team": g_home_team,
                "home_score": g_home_score,
                "winner_team": winner,
            })

    return {
        "away_wins": away_wins,
        "home_wins": home_wins,
        "away_record": f"{away_wins}-{home_wins}",
        "home_record": f"{home_wins}-{away_wins}",
        "games": h2h_games,
    }


def build_team_comp_block(scoreboard_recs: dict, team_data) -> dict:
    td = team_data or {}
    return {
        "overall": scoreboard_recs.get("overall") or td.get("overall", ""),
        "home": scoreboard_recs.get("home") or td.get("home", ""),
        "road": scoreboard_recs.get("road") or td.get("road", ""),
        "streak": td.get("streak", ""),
        "last_10": td.get("last_10", ""),
        "avg_pts": td.get("avg_pts"),
        "avg_opp_pts": td.get("avg_opp_pts"),
        "last10_avg_pts": td.get("last10_avg_pts"),
        "last10_avg_opp_pts": td.get("last10_avg_opp_pts"),
    }


def extract_odds_snapshot(comp: dict, summary, home_abbr: str, away_abbr: str):
    candidates = []
    for item in ((summary or {}).get("pickcenter") or []):
        if isinstance(item, dict):
            candidates.append(item)
    for item in (comp.get("odds") or []):
        if isinstance(item, dict):
            candidates.append(item)

    if not candidates:
        return None, None

    raw = next(
        (
            c for c in candidates
            if c.get("details")
            or c.get("spread") is not None
            or c.get("overUnder") is not None
            or c.get("pointSpread")
            or c.get("total")
        ),
        candidates[0],
    )

    provider = ((raw.get("provider") or {}).get("name") or "").strip()
    details = (raw.get("details") or "").strip()

    point_spread = raw.get("pointSpread") or {}
    home_ps = point_spread.get("home") or {}
    away_ps = point_spread.get("away") or {}
    home_odds_obj = raw.get("homeTeamOdds") or {}
    away_odds_obj = raw.get("awayTeamOdds") or {}

    home_spread = parse_line_number((home_ps.get("close") or {}).get("line"))
    away_spread = parse_line_number((away_ps.get("close") or {}).get("line"))
    home_spread_odds = (home_ps.get("close") or {}).get("odds")
    away_spread_odds = (away_ps.get("close") or {}).get("odds")

    open_home_spread = parse_line_number((home_ps.get("open") or {}).get("line"))
    open_away_spread = parse_line_number((away_ps.get("open") or {}).get("line"))

    # 若巢狀 pointSpread 缺值，改由舊式 spread 與 details 換算主客讓分
    if home_spread is None or away_spread is None:
        raw_spread = parse_line_number(raw.get("spread"))
        if raw_spread is not None:
            abs_spread = abs(raw_spread)
            if abs_spread == 0:
                home_spread = 0.0
                away_spread = 0.0
            elif home_odds_obj.get("favorite") is True:
                home_spread = -abs_spread
                away_spread = abs_spread
            elif away_odds_obj.get("favorite") is True:
                home_spread = abs_spread
                away_spread = -abs_spread
            elif details:
                fav_token = details.split()[0].upper()
                fav_zh = to_zh(fav_token, "")
                if fav_zh and fav_zh == to_zh(home_abbr, ""):
                    home_spread = -abs_spread
                    away_spread = abs_spread
                elif fav_zh and fav_zh == to_zh(away_abbr, ""):
                    home_spread = abs_spread
                    away_spread = -abs_spread
                else:
                    home_spread = raw_spread
                    away_spread = -raw_spread
            else:
                home_spread = raw_spread
                away_spread = -raw_spread

    if home_spread is None and details.upper() in ("EVEN", "PK"):
        home_spread = 0.0
        away_spread = 0.0

    if home_spread_odds is None:
        home_spread_odds = home_odds_obj.get("spreadOdds")
    if away_spread_odds is None:
        away_spread_odds = away_odds_obj.get("spreadOdds")

    total_obj = raw.get("total") or {}
    over_obj = total_obj.get("over") or {}
    under_obj = total_obj.get("under") or {}

    over_under = parse_line_number(raw.get("overUnder"))
    if over_under is None:
        over_under = parse_line_number((over_obj.get("close") or {}).get("line"))
    open_over_under = parse_line_number((over_obj.get("open") or {}).get("line"))

    current_snapshot = {
        "provider": provider,
        "details": details,
        "home_spread": home_spread,
        "away_spread": away_spread,
        "home_spread_odds": home_spread_odds,
        "away_spread_odds": away_spread_odds,
        "over_under": over_under,
        "over_odds": (over_obj.get("close") or {}).get("odds"),
        "under_odds": (under_obj.get("close") or {}).get("odds"),
    }

    api_opening = None
    if (
        open_home_spread is not None
        or open_away_spread is not None
        or open_over_under is not None
    ):
        api_opening = {
            "provider": provider,
            "home_spread": open_home_spread,
            "away_spread": open_away_spread,
            "over_under": open_over_under,
        }

    is_empty = (
        current_snapshot["home_spread"] is None
        and current_snapshot["away_spread"] is None
        and current_snapshot["over_under"] is None
        and not current_snapshot["details"]
    )
    if is_empty:
        return None, api_opening

    return current_snapshot, api_opening


def merge_odds_state(prev_game: dict, current_snap, api_opening, state: str, now_iso: str) -> dict:
    prev_odds = (prev_game or {}).get("odds") or {}
    prev_opening = prev_odds.get("opening")
    prev_current = prev_odds.get("current")
    prev_closing = prev_odds.get("pregame_closing")
    history = list(prev_odds.get("history") or [])
    last_moved_at = prev_odds.get("last_moved_at")

    opening = prev_opening
    if not opening:
        if api_opening:
            opening = {**api_opening, "recorded_at": now_iso}
        elif current_snap:
            opening = {
                "provider": current_snap.get("provider", ""),
                "home_spread": current_snap.get("home_spread"),
                "away_spread": current_snap.get("away_spread"),
                "over_under": current_snap.get("over_under"),
                "recorded_at": now_iso,
            }

    if current_snap is not None:
        if not history:
            history.append({
                "at": now_iso,
                "phase": state,
                "home_spread": current_snap.get("home_spread"),
                "away_spread": current_snap.get("away_spread"),
                "over_under": current_snap.get("over_under"),
            })
            last_moved_at = now_iso
        elif prev_current is not None and lines_differ(prev_current, current_snap):
            history.append({
                "at": now_iso,
                "phase": state,
                "home_spread": current_snap.get("home_spread"),
                "away_spread": current_snap.get("away_spread"),
                "over_under": current_snap.get("over_under"),
            })
            history = history[-MAX_ODDS_HISTORY:]
            last_moved_at = now_iso
        effective_current = current_snap
    else:
        effective_current = prev_current

    pregame_closing = prev_closing
    if state == "pre" and effective_current is not None:
        pregame_closing = {**effective_current, "recorded_at": now_iso}
    elif pregame_closing is None and effective_current is not None:
        pregame_closing = {**effective_current, "recorded_at": now_iso}

    return {
        "opening": opening,
        "current": effective_current,
        "pregame_closing": pregame_closing,
        "has_fresh_odds": current_snap is not None,
        "changed_from_opening": lines_differ(opening, effective_current),
        "last_moved_at": last_moved_at,
        "history": history,
    }


def extract_team_stats(summary, home_id, home_abbr, away_id, away_abbr) -> dict:
    result = {"home": None, "away": None}
    teams = (((summary or {}).get("boxscore") or {}).get("teams") or [])
    for entry in teams:
        t_info = entry.get("team") or {}
        side = match_side(t_info.get("id"), t_info.get("abbreviation"), home_id, home_abbr, away_id, away_abbr)
        if not side:
            continue
        stat_map = {
            s.get("name"): s.get("displayValue")
            for s in (entry.get("statistics") or [])
            if s.get("name")
        }
        fg_made, fg_att = parse_made_attempted(stat_map.get("fieldGoalsMade-fieldGoalsAttempted"))
        three_made, three_att = parse_made_attempted(stat_map.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
        ft_made, ft_att = parse_made_attempted(stat_map.get("freeThrowsMade-freeThrowsAttempted"))

        two_made = None
        two_att = None
        if fg_made is not None and three_made is not None and fg_made >= three_made:
            two_made = fg_made - three_made
        if fg_att is not None and three_att is not None and fg_att >= three_att:
            two_att = fg_att - three_att

        result[side] = {
            "two_pt": f"{two_made}/{two_att}" if two_made is not None and two_att is not None else None,
            "two_pt_pct": calc_pct(two_made, two_att),
            "three_pt": f"{three_made}/{three_att}" if three_made is not None and three_att is not None else None,
            "three_pt_pct": calc_pct(three_made, three_att),
            "ft": f"{ft_made}/{ft_att}" if ft_made is not None and ft_att is not None else None,
            "ft_pct": calc_pct(ft_made, ft_att),
            "rebounds": parse_int(stat_map.get("totalRebounds")),
            "off_rebounds": parse_int(stat_map.get("offensiveRebounds")),
            "def_rebounds": parse_int(stat_map.get("defensiveRebounds")),
            "turnovers": parse_int(stat_map.get("turnovers")),
            "assists": parse_int(stat_map.get("assists")),
        }
    return result


def extract_last_play(summary, home_id, home_abbr, away_id, away_abbr):
    plays = (summary or {}).get("plays") or []
    if not plays:
        return None
    last = plays[-1]
    t_info = last.get("team") or {}
    side = match_side(t_info.get("id"), t_info.get("abbreviation"), home_id, home_abbr, away_id, away_abbr)
    return {
        "period": parse_int((last.get("period") or {}).get("number")),
        "clock": (last.get("clock") or {}).get("displayValue") or "",
        "text": last.get("text") or "",
        "side": side,
    }


def extract_injuries(summary, home_id, home_abbr, away_id, away_abbr):
    result = {"home": [], "away": []}
    latest_date = ""
    for team_entry in ((summary or {}).get("injuries") or []):
        t_info = team_entry.get("team") or {}
        side = match_side(t_info.get("id"), t_info.get("abbreviation"), home_id, home_abbr, away_id, away_abbr)
        if not side:
            continue
        for inj in (team_entry.get("injuries") or []):
            athlete = inj.get("athlete") or {}
            details = inj.get("details") or {}
            raw_status = inj.get("status") or ""
            pos_abbr = ((athlete.get("position") or {}).get("abbreviation") or "").strip()
            detail_raw = details.get("type") or ""
            return_date = details.get("returnDate") or ""
            inj_date = inj.get("date") or ""
            if inj_date and inj_date > latest_date:
                latest_date = inj_date

            result[side].append({
                "id": str(athlete.get("id") or ""),
                "name": athlete.get("displayName") or athlete.get("shortName") or "",
                "short_name": athlete.get("shortName") or athlete.get("displayName") or "",
                "position": pos_abbr,
                "position_zh": pos_to_zh(pos_abbr),
                "status": raw_status,
                "status_zh": status_to_zh(raw_status),
                "detail": detail_raw,
                "detail_zh": injury_part_to_zh(detail_raw),
                "return_date": return_date,
                "return_date_label": format_return_date_label(return_date),
                "updated_at": inj_date,
            })
    return result, latest_date


def extract_starters_for_team(summary, target_team_id, target_team_abbr) -> list:
    starters = []
    seen = set()
    players_blocks = (((summary or {}).get("boxscore") or {}).get("players") or [])
    for entry in players_blocks:
        t_info = entry.get("team") or {}
        t_id = str(t_info.get("id") or "")
        t_abbr = t_info.get("abbreviation") or ""
        matched = False
        if target_team_id and t_id and t_id == str(target_team_id):
            matched = True
        elif target_team_abbr and t_abbr and to_zh(t_abbr, "") == to_zh(target_team_abbr, ""):
            matched = True
        if not matched:
            continue

        for stats_block in (entry.get("statistics") or []):
            labels = [str(x).upper() for x in (stats_block.get("names") or stats_block.get("labels") or [])]
            pts_idx = labels.index("PTS") if "PTS" in labels else None
            for a_entry in (stats_block.get("athletes") or []):
                if a_entry.get("starter") is not True:
                    continue
                athlete = a_entry.get("athlete") or {}
                a_id = str(athlete.get("id") or "")
                name = athlete.get("displayName") or athlete.get("shortName") or ""
                dedup_key = a_id or name.lower()
                if not name or dedup_key in seen:
                    continue
                seen.add(dedup_key)

                stats_vals = a_entry.get("stats") or []
                last_pts = (
                    parse_int(stats_vals[pts_idx])
                    if pts_idx is not None and pts_idx < len(stats_vals)
                    else None
                )
                pos_abbr = ((athlete.get("position") or {}).get("abbreviation") or "").strip()

                starters.append({
                    "id": a_id,
                    "name": name,
                    "short_name": athlete.get("shortName") or name,
                    "position": pos_abbr,
                    "position_zh": pos_to_zh(pos_abbr),
                    "ppg": None,
                    "last_game_pts": last_pts,
                    "injury_status_zh": "",
                })
    return starters


def annotate_starter_injuries(starters: list, side_injuries: list) -> list:
    by_id = {inj["id"]: inj["status_zh"] for inj in side_injuries if inj.get("id")}
    by_name = {inj["name"].lower(): inj["status_zh"] for inj in side_injuries if inj.get("name")}
    annotated = []
    for p in starters:
        status_zh = ""
        if p.get("id") and p["id"] in by_id:
            status_zh = by_id[p["id"]]
        elif p.get("name") and p["name"].lower() in by_name:
            status_zh = by_name[p["name"].lower()]
        annotated.append({**p, "injury_status_zh": status_zh})
    return annotated


def build_starters(get_summary, current_summary, tw_date, home_id, home_abbr, away_id, away_abbr, home_team_data, away_team_data, injuries) -> dict:
    def resolve_side(team_id, team_abbr, team_data, side_key):
        official = extract_starters_for_team(current_summary, team_id, team_abbr)
        if len(official) >= 5:
            return annotate_starter_injuries(official, injuries[side_key]), "official", tw_date

        last_gid = (team_data or {}).get("last_game_id") or ""
        last_date = (team_data or {}).get("last_game_date") or ""
        if last_gid:
            last_summary = get_summary(last_gid)
            ref_starters = extract_starters_for_team(last_summary, team_id, team_abbr)
            if ref_starters:
                return annotate_starter_injuries(ref_starters, injuries[side_key]), "last_game", last_date

        if official:
            return annotate_starter_injuries(official, injuries[side_key]), "official", tw_date
        return [], "none", ""

    home_list, home_src, home_ref_date = resolve_side(home_id, home_abbr, home_team_data, "home")
    away_list, away_src, away_ref_date = resolve_side(away_id, away_abbr, away_team_data, "away")

    return {
        "confirmed": (
            home_src == "official" and len(home_list) >= 5
            and away_src == "official" and len(away_list) >= 5
        ),
        "home_source": home_src,
        "away_source": away_src,
        "home_ref_date": home_ref_date,
        "away_ref_date": away_ref_date,
        "home": home_list,
        "away": away_list,
    }


def main():
    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    today_tw = now_utc.astimezone(TW_TZ).date()
    yesterday_tw = today_tw - timedelta(days=1)
    tomorrow_tw = today_tw + timedelta(days=1)
    target_tw_dates = {
        yesterday_tw.isoformat(),
        today_tw.isoformat(),
        tomorrow_tw.isoformat(),
    }
    query_dates = [
        today_tw - timedelta(days=2),
        yesterday_tw,
        today_tw,
        tomorrow_tw,
    ]

    prev_games, prev_teams = load_previous_data()
    summary_cache = {}
    teams_output = {}

    with requests.Session() as session:
        def get_summary(event_id: str):
            eid = str(event_id or "")
            if not eid:
                return None
            if eid not in summary_cache:
                summary_cache[eid] = fetch_json(
                    session,
                    SUMMARY_URL,
                    params={"event": eid},
                    timeout=10,
                )
            return summary_cache[eid]

        def get_team_data(team_id: str, team_abbr: str, team_name_zh: str):
            tid = str(team_id or "")
            if not tid:
                return None
            if tid not in teams_output:
                fresh = fetch_team_schedule_summary(session, tid, team_abbr, team_name_zh)
                teams_output[tid] = fresh if fresh is not None else prev_teams.get(tid)
            return teams_output[tid]

        events_with_tw = fetch_scoreboard_events(session, query_dates, target_tw_dates)

        games = []
        for event, dt_tw in events_with_tw:
            event_id = str(event.get("id") or "")
            tw_date = dt_tw.date().isoformat()
            tw_time = dt_tw.strftime("%H:%M")
            tw_weekday = WEEKDAY_ZH[dt_tw.weekday()]

            comp = (event.get("competitions") or [{}])[0]
            competitors = comp.get("competitors") or []
            home = next((c for c in competitors if c.get("homeAway") == "home"), {})
            away = next((c for c in competitors if c.get("homeAway") == "away"), {})

            home_team_obj = home.get("team") or {}
            away_team_obj = away.get("team") or {}
            home_id = str(home_team_obj.get("id") or "")
            away_id = str(away_team_obj.get("id") or "")
            home_abbr = home_team_obj.get("abbreviation", "")
            away_abbr = away_team_obj.get("abbreviation", "")
            home_team_zh = to_zh(home_abbr, home_team_obj.get("displayName", "主隊"))
            away_team_zh = to_zh(away_abbr, away_team_obj.get("displayName", "客隊"))

            status_obj = comp.get("status") or {}
            status_type = status_obj.get("type") or {}
            state = (status_type.get("state") or "pre").lower()

            summary = get_summary(event_id)
            home_team_data = get_team_data(home_id, home_abbr, home_team_zh)
            away_team_data = get_team_data(away_id, away_abbr, away_team_zh)

            home_recs = extract_records(home)
            away_recs = extract_records(away)
            home_comp = build_team_comp_block(home_recs, home_team_data)
            away_comp = build_team_comp_block(away_recs, away_team_data)

            current_snap, api_opening = extract_odds_snapshot(comp, summary, home_abbr, away_abbr)
            odds_data = merge_odds_state(prev_games.get(event_id), current_snap, api_opening, state, now_iso)

            injuries, injuries_updated_at = extract_injuries(summary, home_id, home_abbr, away_id, away_abbr)
            starters = build_starters(
                get_summary, summary, tw_date,
                home_id, home_abbr, away_id, away_abbr,
                home_team_data, away_team_data, injuries,
            )

            games.append({
                # 保留原有欄位，相容現有 index.html
                "id": event.get("id"),
                "date": event.get("date"),
                "status": status_type.get("description", ""),
                "away_team": away_team_zh,
                "away_score": away.get("score"),
                "home_team": home_team_zh,
                "home_score": home.get("score"),
                # 擴充欄位
                "league": "NBA",
                "tw_date": tw_date,
                "tw_time": tw_time,
                "tw_weekday": tw_weekday,
                "status_state": state,
                "status_detail": status_type.get("shortDetail", ""),
                "period": parse_int(status_obj.get("period")),
                "clock": status_obj.get("displayClock", ""),
                "away_id": away_id,
                "home_id": home_id,
                "away_abbr": away_abbr,
                "home_abbr": home_abbr,
                "away_linescores": extract_linescores(away),
                "home_linescores": extract_linescores(home),
                "away_records": {
                    "overall": away_comp["overall"],
                    "home": away_comp["home"],
                    "road": away_comp["road"],
                },
                "home_records": {
                    "overall": home_comp["overall"],
                    "home": home_comp["home"],
                    "road": home_comp["road"],
                },
                "team_comparison": {
                    "away": away_comp,
                    "home": home_comp,
                },
                "head_to_head": compute_head_to_head(
                    away_team_data, home_team_data,
                    away_id, home_id,
                    away_team_zh, home_team_zh,
                ),
                "odds": odds_data,
                "team_stats": extract_team_stats(summary, home_id, home_abbr, away_id, away_abbr),
                "starters": starters,
                "injuries": injuries,
                "injuries_updated_at": injuries_updated_at,
                "last_play": extract_last_play(summary, home_id, home_abbr, away_id, away_abbr),
            })

    os.makedirs("data", exist_ok=True)
    output = {
        "updated_at": now_iso,
        "timezone": "Asia/Taipei",
        "date_range": {
            "yesterday": yesterday_tw.isoformat(),
            "today": today_tw.isoformat(),
            "tomorrow": tomorrow_tw.isoformat(),
        },
        "games": games,
        "teams": {k: v for k, v in teams_output.items() if v is not None},
    }
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
