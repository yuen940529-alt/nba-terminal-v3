import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
import requests

TW_TZ = timezone(timedelta(hours=8))
WEEKDAY_ZH = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "data")
LATEST_PATH = os.path.join(DATA_DIR, "latest_games.json")
BACKTEST_PATH = os.path.join(DATA_DIR, "backtest_log.json")

# 與 index.html v2_novig 完全對齊的模型常數
MODEL_VER = "v2_novig"
HOME_COURT = 2.4
SPREAD_SIGMA = 11.5
TOTAL_SIGMA = 16.5
INV_PHI0 = 2.506628  # sqrt(2 * pi)

TEAM_ZH = {
    "ATL": "老鷹", "BOS": "塞爾提克", "BKN": "籃網", "BRK": "籃網",
    "CHA": "黃蜂", "CHO": "黃蜂", "CHI": "公牛", "CLE": "騎士",
    "DAL": "獨行俠", "DEN": "金塊", "DET": "活塞", "GSW": "勇士", "GS": "勇士",
    "HOU": "火箭", "IND": "溜馬", "LAC": "快艇", "LAL": "湖人",
    "MEM": "灰熊", "MIA": "熱火", "MIL": "公鹿", "MIN": "灰狼",
    "NOP": "鵜鶘", "NO": "鵜鶘", "NYK": "尼克", "NY": "尼克",
    "OKC": "雷霆", "ORL": "魔術", "PHI": "76人", "PHX": "太陽", "PHO": "太陽",
    "POR": "拓荒者", "SAC": "國王", "SAS": "馬刺", "SA": "馬刺",
    "TOR": "暴龍", "UTA": "爵士", "UTAH": "爵士", "WAS": "巫師", "WSH": "巫師",
}

ABBR_ALIAS = {
    "BRK": "BKN", "CHO": "CHA", "GS": "GSW", "NO": "NOP",
    "NY": "NYK", "PHO": "PHX", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS",
}

INJ_STATUS_ZH = {
    "Out": "缺陣",
    "Doubtful": "極可能缺陣",
    "Questionable": "賽前決定(GTD)",
    "Day-To-Day": "每日觀察",
    "Probable": "極可能上場",
    "Suspension": "禁賽",
}

INJ_TERMS = [
    ("load management", "負荷管理"), ("achilles", "阿基里斯腱"), ("hamstring", "大腿後側"),
    ("concussion", "腦震盪"), ("quadriceps", "股四頭肌"), ("quad", "股四頭肌"),
    ("shoulder", "肩膀"), ("personal", "個人因素"), ("illness", "生病"), ("rest", "輪休"),
    ("knee", "膝蓋"), ("ankle", "腳踝"), ("back", "背部"), ("calf", "小腿"),
    ("wrist", "手腕"), ("thumb", "拇指"), ("finger", "手指"), ("hand", "手部"),
    ("hip", "臀部"), ("groin", "鼠蹊部"), ("foot", "腳部"), ("heel", "腳跟"),
    ("toe", "腳趾"), ("elbow", "手肘"), ("rib", "肋骨"), ("neck", "頸部"),
    ("sprain", "扭傷"), ("strain", "拉傷"), ("soreness", "痠痛"), ("fracture", "骨折"),
    ("contusion", "挫傷"), ("surgery", "手術"), ("injury", "傷勢"),
]

try:
    from zoneinfo import ZoneInfo
    _ET_ZONE = ZoneInfo("America/New_York")
except Exception:
    _ET_ZONE = None


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def norm_abbr(abbr):
    k = str(abbr or "").strip().upper()
    return ABBR_ALIAS.get(k, k)


def to_et_date_key(dt_utc):
    if _ET_ZONE is not None:
        return dt_utc.astimezone(_ET_ZONE).strftime("%Y-%m-%d")
    year = dt_utc.year
    mar1 = datetime(year, 3, 1, tzinfo=timezone.utc)
    dst_start_day = 1 + ((6 - mar1.weekday()) % 7) + 7
    dst_start = datetime(year, 3, dst_start_day, 7, 0, tzinfo=timezone.utc)
    nov1 = datetime(year, 11, 1, tzinfo=timezone.utc)
    dst_end_day = 1 + ((6 - nov1.weekday()) % 7)
    dst_end = datetime(year, 11, dst_end_day, 6, 0, tzinfo=timezone.utc)
    offset = -4 if dst_start <= dt_utc < dst_end else -5
    return dt_utc.astimezone(timezone(timedelta(hours=offset))).strftime("%Y-%m-%d")


def parse_iso_utc(iso_str):
    if not iso_str:
        return None
    try:
        return datetime.fromisoformat(str(iso_str).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def team_zh(abbr, fallback=""):
    k = str(abbr or "").upper()
    return TEAM_ZH.get(k) or fallback or k or "球隊"


def dig(obj, *keys, default=None):
    cur = obj
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        elif isinstance(cur, list) and isinstance(k, int) and 0 <= k < len(cur):
            cur = cur[k]
        else:
            return default
        if cur is None:
            return default
    return cur


def parse_num(v):
    if v is None or v == "":
        return None
    if isinstance(v, dict):
        v = v.get("value", v.get("displayValue"))
        if v is None or v == "":
            return None
    s = str(v).strip().upper()
    if s in ("PK", "EVEN", "EV"):
        return 0.0
    try:
        n = float(s)
        return n if math.isfinite(n) else None
    except Exception:
        return None


def parse_odds_num(v):
    if v is None or v == "":
        return None
    s = str(v).strip().upper()
    if s in ("EVEN", "EV", "PK"):
        return 100.0
    return parse_num(s)


def american_to_hk(odds):
    n = parse_odds_num(odds)
    if n is None or n == 0:
        return None
    if abs(n) <= 5:
        return round(n, 2)
    if n < 0:
        return round(100.0 / abs(n), 2)
    return round(n / 100.0, 2)


def day_diff(a_key, b_key):
    a = datetime.strptime(a_key, "%Y-%m-%d").date()
    b = datetime.strptime(b_key, "%Y-%m-%d").date()
    return (b - a).days


def tr_injury_text(text):
    if not text:
        return ""
    out = str(text)
    for en, zh in INJ_TERMS:
        out = re.sub(en, zh, out, flags=re.IGNORECASE)
    return out


# ===== 台灣信用版換算、去抽水公允盤與鏡像結算引擎 =====
def format_mag_to_credit(mag):
    if mag is None or not math.isfinite(mag):
        return "--"
    m = max(0.0, abs(float(mag)))
    if m < 0.01:
        return "平手"
    frac = m - math.floor(m)
    if abs(frac - 0.5) < 0.02:
        return f"{int(math.floor(m))}.5"
    base = int(round(m))
    adj_pct = int(round((base - m) * 200))
    if adj_pct == 0:
        return "平手" if base == 0 else f"{base}平"
    return f"{base}{'+' if adj_pct > 0 else '-'}{abs(adj_pct)}"


def format_total_to_credit(val):
    if val is None or not math.isfinite(val):
        return "--"
    v = float(val)
    frac = v - math.floor(v)
    if abs(frac - 0.5) < 0.02:
        return f"{int(math.floor(v))}.5"
    base = int(round(v))
    adj_pct = int(round((base - v) * 200))
    if adj_pct == 0:
        return f"{base}平"
    return f"{base}{'+' if adj_pct > 0 else '-'}{abs(adj_pct)}"


def format_mag_to_credit_approx(mag):
    if mag is None or not math.isfinite(mag):
        return "--"
    return format_mag_to_credit(round(max(0.0, abs(float(mag))) * 8.0) / 8.0)


def format_total_to_credit_approx(val):
    if val is None or not math.isfinite(val):
        return "--"
    return format_total_to_credit(round(max(0.0, abs(float(val))) * 8.0) / 8.0)


def compute_no_vig_spread(home_spread, home_hk, away_hk):
    if home_spread is None or not math.isfinite(home_spread):
        return {"valid": False}
    if (
        home_hk is None
        or away_hk is None
        or not math.isfinite(home_hk)
        or not math.isfinite(away_hk)
        or home_hk <= 0
        or away_hk <= 0
    ):
        return {"valid": False}
    p_h_raw = 1.0 / (1.0 + home_hk)
    p_a_raw = 1.0 / (1.0 + away_hk)
    total_p = p_h_raw + p_a_raw
    vig_pct = round((total_p - 1.0) * 100.0, 1)
    p_h = p_h_raw / total_p
    shift = clamp(INV_PHI0 * SPREAD_SIGMA * (p_h - 0.5), -1.5, 1.5)
    fair_home_spread = round(home_spread - shift, 3)
    fair_fav_side = "home" if fair_home_spread < -0.062 else ("away" if fair_home_spread > 0.062 else "pk")
    fair_display = "平手" if fair_fav_side == "pk" else format_mag_to_credit_approx(abs(fair_home_spread))
    return {
        "valid": True,
        "pH": round(p_h, 4),
        "pA": round(1.0 - p_h, 4),
        "vigPct": vig_pct,
        "shift": round(shift, 3),
        "fairHomeSpread": fair_home_spread,
        "fairFavSide": fair_fav_side,
        "fairDisplay": fair_display,
    }


def compute_no_vig_total(total, over_hk, under_hk):
    if total is None or not math.isfinite(total):
        return {"valid": False}
    if (
        over_hk is None
        or under_hk is None
        or not math.isfinite(over_hk)
        or not math.isfinite(under_hk)
        or over_hk <= 0
        or under_hk <= 0
    ):
        return {"valid": False}
    p_o_raw = 1.0 / (1.0 + over_hk)
    p_u_raw = 1.0 / (1.0 + under_hk)
    total_p = p_o_raw + p_u_raw
    vig_pct = round((total_p - 1.0) * 100.0, 1)
    p_o = p_o_raw / total_p
    shift = clamp(INV_PHI0 * TOTAL_SIGMA * (p_o - 0.5), -2.0, 2.0)
    fair_total = round(total + shift, 2)
    return {
        "valid": True,
        "pO": round(p_o, 4),
        "pU": round(1.0 - p_o, 4),
        "vigPct": vig_pct,
        "shift": round(shift, 2),
        "fairTotal": fair_total,
        "fairDisplay": format_total_to_credit_approx(fair_total),
    }


def parse_credit_line(raw, is_total=False):
    if raw is None:
        return {"valid": False}
    s = str(raw).strip()
    s = s.replace("＋", "+").replace("－", "-").replace("–", "-").replace("—", "-").replace("．", ".")
    s = re.sub(r"\s+", "", s)
    if not s:
        return {"valid": False}
    if not is_total and s.upper() in ("平手", "平", "PK", "EVEN", "0"):
        return {"valid": True, "base": 0, "adjPct": 0, "isHalf": False, "eff": 0.0, "display": "平手"}
    s = s.replace("平手", "").replace("平", "")
    if not s:
        return {"valid": False}
    m = re.match(r"^(\d+)([+-])(\d{1,3})$", s)
    if m:
        base = int(m.group(1))
        sign = 1 if m.group(2) == "+" else -1
        pct = int(m.group(3))
        if pct > 100:
            return {"valid": False}
        adj_pct = sign * pct
        eff = base - (adj_pct / 200.0)
        if pct == 0:
            display = "平手" if (base == 0 and not is_total) else f"{base}平"
        else:
            display = f"{base}{'+' if sign > 0 else '-'}{pct}"
        return {"valid": True, "base": base, "adjPct": adj_pct, "isHalf": False, "eff": eff, "display": display}
    try:
        n = float(s)
    except Exception:
        return {"valid": False}
    if not math.isfinite(n) or n < 0:
        return {"valid": False}
    frac = n - math.floor(n)
    if abs(frac - 0.5) < 0.02:
        return {"valid": True, "base": n, "adjPct": 0, "isHalf": True, "eff": n, "display": f"{int(math.floor(n))}.5"}
    base = int(round(n))
    adj_pct = int(round((base - n) * 200))
    if base == 0 and not is_total:
        display = "平手"
    elif adj_pct == 0:
        display = f"{base}平"
    else:
        display = f"{base}{'+' if adj_pct > 0 else '-'}{abs(adj_pct)}"
    return {"valid": True, "base": base, "adjPct": adj_pct, "isHalf": False, "eff": n, "display": display}


def eval_credit_spread(home_score, away_score, fav_side, parsed_line, is_fav_pick, pick_is_home, hk_odds):
    if not parsed_line or not parsed_line.get("valid"):
        return None
    hk = hk_odds if (hk_odds is not None and hk_odds > 0) else 0.91

    if parsed_line["eff"] == 0 or fav_side == "pk":
        if home_score == away_score:
            code, factor, label = "P", 0.0, "和局退本"
        elif (home_score > away_score) == bool(pick_is_home):
            code, factor, label = "W", 1.0, "全贏"
        else:
            code, factor, label = "L", -1.0, "全輸"
    else:
        margin = (home_score - away_score) if fav_side == "home" else (away_score - home_score)
        if parsed_line["isHalf"]:
            fav_won = margin > parsed_line["eff"]
            won = (fav_won == bool(is_fav_pick))
            code, factor, label = ("W", 1.0, "全贏") if won else ("L", -1.0, "全輸")
        else:
            base = parsed_line["base"]
            if margin > base:
                code, factor, label = ("W", 1.0, "全贏") if is_fav_pick else ("L", -1.0, "全輸")
            elif margin < base:
                code, factor, label = ("L", -1.0, "全輸") if is_fav_pick else ("W", 1.0, "全贏")
            else:
                pct_signed = parsed_line["adjPct"] if is_fav_pick else -parsed_line["adjPct"]
                if pct_signed == 0:
                    code, factor, label = "P", 0.0, "和局退本"
                elif pct_signed > 0:
                    code, factor, label = "HW", pct_signed / 100.0, f"贏 {pct_signed}%"
                else:
                    code, factor, label = "HL", pct_signed / 100.0, f"輸 {abs(pct_signed)}%"

    profit = round(factor * hk, 3) if factor > 0 else round(factor, 3)
    return {"code": code, "label": label, "factor": factor, "profit": profit}


# ===== HTTP 工具與 JSON 讀寫 =====
def make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.espn.com/",
    })
    return s


def fetch_json(session, url, error_log, label, timeout=12):
    last_err = ""
    for attempt in range(2):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            last_err = f"{label}:HTTP_{r.status_code}"
            if r.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(0.8)
                continue
            break
        except Exception as e:
            last_err = f"{label}:{type(e).__name__}"
            if attempt == 0:
                time.sleep(0.8)
                continue
    if last_err and len(error_log) < 15:
        error_log.append(last_err)
    return None


def load_json_file(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json_file(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ===== ESPN 資料解析 =====
def parse_espn_odds(odds_obj, home_abbr, away_abbr):
    if not odds_obj or not isinstance(odds_obj, dict):
        return None
    provider = dig(odds_obj, "provider", "name", default="ESPN")
    home_spread = parse_num(odds_obj.get("spread"))
    details = str(odds_obj.get("details") or "").strip()
    if re.match(r"^(EVEN|PK)$", details, flags=re.IGNORECASE):
        home_spread = 0.0
    else:
        m = re.match(r"^([A-Z]{2,4})\s+([+-]?\d+(?:\.\d+)?)$", details)
        if m:
            abbr, val = norm_abbr(m.group(1)), float(m.group(2))
            if abbr == norm_abbr(home_abbr):
                home_spread = val
            elif abbr == norm_abbr(away_abbr):
                home_spread = -val

    open_home = parse_num(dig(odds_obj, "pointSpread", "home", "open", "line"))
    if open_home is None:
        open_home = parse_num(odds_obj.get("openSpread"))
    close_home = parse_num(dig(odds_obj, "pointSpread", "home", "close", "line"))
    if close_home is not None:
        home_spread = close_home

    total = parse_num(odds_obj.get("overUnder"))
    if total is None:
        total = parse_num(dig(odds_obj, "total", "over", "close", "line"))
    open_total = parse_num(dig(odds_obj, "total", "over", "open", "line"))
    if open_total is None:
        open_total = parse_num(odds_obj.get("openTotal"))

    home_odds_am = parse_odds_num(dig(odds_obj, "homeTeamOdds", "spreadOdds"))
    if home_odds_am is None:
        home_odds_am = parse_odds_num(dig(odds_obj, "pointSpread", "home", "close", "odds"))
    away_odds_am = parse_odds_num(dig(odds_obj, "awayTeamOdds", "spreadOdds"))
    if away_odds_am is None:
        away_odds_am = parse_odds_num(dig(odds_obj, "pointSpread", "away", "close", "odds"))
    over_odds_am = parse_odds_num(odds_obj.get("overOdds"))
    if over_odds_am is None:
        over_odds_am = parse_odds_num(dig(odds_obj, "total", "over", "close", "odds"))
    under_odds_am = parse_odds_num(odds_obj.get("underOdds"))
    if under_odds_am is None:
        under_odds_am = parse_odds_num(dig(odds_obj, "total", "under", "close", "odds"))

    return {
        "odds_provider": provider,
        "home_spread": home_spread,
        "open_home_spread": open_home,
        "total": total,
        "open_total": open_total,
        "home_spread_odds": home_odds_am,
        "away_spread_odds": away_odds_am,
        "over_odds": over_odds_am,
        "under_odds": under_odds_am,
        "home_hk": american_to_hk(home_odds_am),
        "away_hk": american_to_hk(away_odds_am),
        "over_hk": american_to_hk(over_odds_am),
        "under_hk": american_to_hk(under_odds_am),
    }


def choose_best_odds(odds_list, home_abbr, away_abbr):
    parsed = []
    for item in odds_list or []:
        p = parse_espn_odds(item, home_abbr, away_abbr)
        if p:
            parsed.append(p)
    if not parsed:
        return None
    dk_with_spread = [
        p for p in parsed
        if p.get("home_spread") is not None and re.search(r"draft\s*king", str(p.get("odds_provider", "")), re.I)
    ]
    if dk_with_spread:
        return dk_with_spread[0]
    any_with_spread = [p for p in parsed if p.get("home_spread") is not None]
    if any_with_spread:
        return any_with_spread[0]
    return parsed[0]


def merge_odds_dicts(primary, secondary):
    out = dict(primary or {})
    sec = secondary or {}
    for k, v in sec.items():
        if out.get(k) is None and v is not None:
            out[k] = v
    return out


def extract_record(comp_team, rec_type):
    for r in comp_team.get("records") or []:
        if r.get("type") == rec_type:
            return r.get("summary") or ""
    return ""


def normalize_event(ev):
    comp = dig(ev, "competitions", 0)
    if not comp:
        return None
    competitors = comp.get("competitors") or []
    if len(competitors) < 2:
        return None
    home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
    away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

    dt_utc = parse_iso_utc(ev.get("date"))
    if dt_utc is None:
        return None
    dt_tw = dt_utc.astimezone(TW_TZ)
    tw_date_key = dt_tw.strftime("%Y-%m-%d")
    et_date_key = to_et_date_key(dt_utc)

    st_type = dig(ev, "status", "type") or dig(comp, "status", "type") or {}
    home_abbr = dig(home_c, "team", "abbreviation", default="")
    away_abbr = dig(away_c, "team", "abbreviation", default="")
    odds = choose_best_odds(comp.get("odds") or [], home_abbr, away_abbr)

    return {
        "id": str(ev.get("id")),
        "league": "NBA",
        "start_time_iso": dt_utc.isoformat(),
        "date_ms": int(dt_utc.timestamp() * 1000),
        "tw_date_key": tw_date_key,
        "et_date_key": et_date_key,
        "start_time_tw": dt_tw.strftime("%H:%M"),
        "tw_mmdd": dt_tw.strftime("%m/%d"),
        "tw_weekday": WEEKDAY_ZH[dt_tw.weekday()],
        "state": st_type.get("state") or "pre",
        "status_text": st_type.get("shortDetail") or "",
        "period": dig(ev, "status", "period", default=0),
        "clock": dig(ev, "status", "displayClock", default=""),
        "home_id": str(dig(home_c, "team", "id", default="")),
        "home_abbr": home_abbr,
        "home_zh": team_zh(home_abbr, dig(home_c, "team", "shortDisplayName", default="")),
        "home_score": int(parse_num(home_c.get("score")) or 0),
        "home_linescores": [int(parse_num(x.get("value")) or 0) for x in (home_c.get("linescores") or [])],
        "home_record": extract_record(home_c, "total"),
        "home_home_record": extract_record(home_c, "home"),
        "away_id": str(dig(away_c, "team", "id", default="")),
        "away_abbr": away_abbr,
        "away_zh": team_zh(away_abbr, dig(away_c, "team", "shortDisplayName", default="")),
        "away_score": int(parse_num(away_c.get("score")) or 0),
        "away_linescores": [int(parse_num(x.get("value")) or 0) for x in (away_c.get("linescores") or [])],
        "away_record": extract_record(away_c, "total"),
        "away_road_record": extract_record(away_c, "road"),
        "odds": odds,
    }


def compute_team_stats(raw_events, team_id, target_et_date):
    if not raw_events:
        return None
    completed = []
    for ev in raw_events:
        comp = dig(ev, "competitions", 0)
        if not comp:
            continue
        st = dig(comp, "status", "type") or dig(ev, "status", "type") or {}
        if st.get("state") != "post" and not st.get("completed"):
            continue
        dt_utc = parse_iso_utc(ev.get("date"))
        if dt_utc is None:
            continue
        et_date = to_et_date_key(dt_utc)
        if target_et_date and et_date >= target_et_date:
            continue
        competitors = comp.get("competitors") or []
        me = next((c for c in competitors if str(dig(c, "team", "id", default="")) == str(team_id)), None)
        opp = next((c for c in competitors if str(dig(c, "team", "id", default="")) != str(team_id)), None)
        if not me or not opp:
            continue
        pf = parse_num(me.get("score"))
        pa = parse_num(opp.get("score"))
        if pf is None or pa is None:
            continue
        completed.append({
            "et_date": et_date,
            "tw_mmdd": dt_utc.astimezone(TW_TZ).strftime("%m/%d"),
            "is_home": me.get("homeAway") == "home",
            "opp_abbr": dig(opp, "team", "abbreviation", default=""),
            "opp_zh": team_zh(dig(opp, "team", "abbreviation", default="")),
            "pf": int(pf),
            "pa": int(pa),
            "won": pf > pa,
        })

    if not completed:
        return None
    completed.sort(key=lambda x: x["et_date"])

    w = sum(1 for x in completed if x["won"])
    l = len(completed) - w
    home_g = [x for x in completed if x["is_home"]]
    road_g = [x for x in completed if not x["is_home"]]
    hw = sum(1 for x in home_g if x["won"])
    rw = sum(1 for x in road_g if x["won"])

    avg_pf = sum(x["pf"] for x in completed) / len(completed)
    avg_pa = sum(x["pa"] for x in completed) / len(completed)
    home_margin = (sum(x["pf"] - x["pa"] for x in home_g) / len(home_g)) if home_g else (avg_pf - avg_pa)
    road_margin = (sum(x["pf"] - x["pa"] for x in road_g) / len(road_g)) if road_g else (avg_pf - avg_pa)

    l10 = completed[-10:]
    l10w = sum(1 for x in l10 if x["won"])
    l10_pf = sum(x["pf"] for x in l10) / len(l10)
    l10_pa = sum(x["pa"] for x in l10) / len(l10)

    streak_n = 0
    last_w = completed[-1]["won"]
    for x in reversed(completed):
        if x["won"] == last_w:
            streak_n += 1
        else:
            break

    last_date = completed[-1]["et_date"]
    diff_days = day_diff(last_date, target_et_date) if target_et_date else None
    is_b2b = diff_days == 1
    in_last_3 = sum(1 for x in completed if target_et_date and 1 <= day_diff(x["et_date"], target_et_date) <= 3)
    in_last_5 = sum(1 for x in completed if target_et_date and 1 <= day_diff(x["et_date"], target_et_date) <= 5)

    return {
        "rec": f"{w}-{l}",
        "homeN": len(home_g),
        "roadN": len(road_g),
        "homeRec": f"{hw}-{len(home_g) - hw}",
        "roadRec": f"{rw}-{len(road_g) - rw}",
        "avgPf": round(avg_pf, 2),
        "avgPa": round(avg_pa, 2),
        "avgMargin": round(avg_pf - avg_pa, 2),
        "homeMargin": round(home_margin, 2),
        "roadMargin": round(road_margin, 2),
        "l10Rec": f"{l10w}-{len(l10) - l10w}",
        "l10Pf": round(l10_pf, 2),
        "l10Pa": round(l10_pa, 2),
        "l10Margin": round(l10_pf - l10_pa, 2),
        "streak": f"{streak_n}連{'勝' if last_w else '敗'}",
        "diffDays": diff_days,
        "isB2B": is_b2b,
        "is3in4": in_last_3 >= 2,
        "is4in6": in_last_5 >= 3,
        "lastGameDate": completed[-1]["tw_mmdd"],
        "allGames": completed,
    }


def extract_injuries(summary_data, home_id, away_id):
    out = {"home": [], "away": []}
    for blk in (summary_data or {}).get("injuries") or []:
        tid = str(dig(blk, "team", "id", default=""))
        key = "home" if tid == str(home_id) else ("away" if tid == str(away_id) else None)
        if not key:
            continue
        for inj in blk.get("injuries") or []:
            details = inj.get("details") or {}
            status_en = inj.get("status") or ""
            out[key].append({
                "name": dig(inj, "athlete", "displayName", default="球員"),
                "pos": dig(inj, "athlete", "position", "abbreviation", default=""),
                "statusEn": status_en,
                "statusZh": INJ_STATUS_ZH.get(status_en, status_en),
                "detail": tr_injury_text(details.get("detail") or details.get("type") or inj.get("shortComment") or ""),
                "returnDate": details.get("returnDate") or "",
            })
    return out


def extract_starters(summary_data, home_id, away_id):
    out = {"home": [], "away": []}
    for blk in dig(summary_data or {}, "boxscore", "players", default=[]) or []:
        tid = str(dig(blk, "team", "id", default=""))
        key = "home" if tid == str(home_id) else ("away" if tid == str(away_id) else None)
        if not key:
            continue
        stat_grp = dig(blk, "statistics", 0) or {}
        labels = [str(x).upper() for x in (stat_grp.get("labels") or [])]
        min_idx = labels.index("MIN") if "MIN" in labels else -1
        pts_idx = labels.index("PTS") if "PTS" in labels else -1
        reb_idx = labels.index("REB") if "REB" in labels else -1
        ast_idx = labels.index("AST") if "AST" in labels else -1
        for a in stat_grp.get("athletes") or []:
            if not a.get("starter"):
                continue
            stats = a.get("stats") or []
            out[key].append({
                "name": dig(a, "athlete", "displayName", default=""),
                "pos": dig(a, "athlete", "position", "abbreviation", default=""),
                "min": stats[min_idx] if 0 <= min_idx < len(stats) else "",
                "pts": stats[pts_idx] if 0 <= pts_idx < len(stats) else "",
                "reb": stats[reb_idx] if 0 <= reb_idx < len(stats) else "",
                "ast": stats[ast_idx] if 0 <= ast_idx < len(stats) else "",
            })
    return out


# ===== v2_novig 校準量化分析與回測快照產生器（對齊 index.html） =====
def analyze_for_backtest(game, h_st, a_st, inj, odds, locked_at_str):
    if not h_st:
        return None, "no_home_stats"
    if not a_st:
        return None, "no_away_stats"
    if not odds:
        return None, "no_odds_obj"
    eff_home = odds.get("home_spread")
    if eff_home is None:
        return None, "no_home_spread"

    factors = []
    warnings = []
    tags = []
    wait_reasons = []

    # 1. 純實力差（先扣各自場地固有紅利，避免跟 HOME_COURT 重複加分）
    season_diff = h_st["avgMargin"] - a_st["avgMargin"]
    split_adj_diff = (h_st["homeMargin"] - HOME_COURT) - (a_st["roadMargin"] + HOME_COURT)
    w_season = 0.85 if (h_st["homeN"] < 4 or a_st["roadN"] < 4) else 0.70
    strength_raw = (season_diff * w_season + split_adj_diff * (1.0 - w_season)) * 0.92
    factors.append({
        "label": "純實力差(去場地偏誤)",
        "valText": f"{game['home_zh']}總{h_st['avgMargin']:+.1f} vs {game['away_zh']}總{a_st['avgMargin']:+.1f}",
        "impact": round(strength_raw, 2),
        "note": f"整季占{int(round(w_season * 100))}%＋主客去偏誤{int(round((1.0 - w_season) * 100))}%（回歸0.92）",
    })
    factors.append({
        "label": "主場優勢(單次)",
        "valText": f"{game['home_zh']} 主場",
        "impact": HOME_COURT,
        "note": "NBA 例行賽單次主場基準（已修正重複加分）",
    })

    # 2. 近 10 場相對自己整季的起伏波動
    h_delta = h_st["l10Margin"] - h_st["avgMargin"]
    a_delta = a_st["l10Margin"] - a_st["avgMargin"]
    form_adv = clamp((h_delta - a_delta) * 0.25, -2.0, 2.0)
    factors.append({
        "label": "近10場狀態波動",
        "valText": f"{game['home_zh']} {h_st['l10Rec']}({h_delta:+.1f}) / {game['away_zh']} {a_st['l10Rec']}({a_delta:+.1f})",
        "impact": round(form_adv, 2),
        "note": f"{game['home_zh']}{h_st['streak']}｜{game['away_zh']}{a_st['streak']}（相對整季均值）",
    })

    # 3. 賽程疲勞與休息
    h_pen = a_pen = 0.0
    if h_st["isB2B"]:
        h_pen -= 2.0
        tags.append("B2B")
    elif h_st["is3in4"]:
        h_pen -= 0.7
    elif (h_st["diffDays"] or 0) >= 3:
        h_pen += 0.35

    if a_st["isB2B"]:
        a_pen -= 2.6
        if "B2B" not in tags:
            tags.append("B2B")
    elif a_st["is3in4"]:
        a_pen -= 0.9
    elif (a_st["diffDays"] or 0) >= 3:
        a_pen += 0.35

    rest_adv = h_pen - a_pen
    h_txt = "B2B" if h_st["isB2B"] else ("4天3戰" if h_st["is3in4"] else f"休{max(0, (h_st['diffDays'] or 1) - 1)}天")
    a_txt = "B2B" if a_st["isB2B"] else ("4天3戰" if a_st["is3in4"] else f"休{max(0, (a_st['diffDays'] or 1) - 1)}天")
    factors.append({
        "label": "賽程疲勞/休息",
        "valText": f"{game['home_zh']} {h_txt} / {game['away_zh']} {a_txt}",
        "impact": round(rest_adv, 2),
        "note": "背靠背體能與輪休變數較高" if (h_st["isB2B"] or a_st["isB2B"]) else "體能條件相對正常",
    })

    # 4. 傷兵人數（保守權重）
    h_out = sum(1 for x in inj["home"] if x["statusEn"] in ("Out", "Doubtful"))
    h_gtd = sum(1 for x in inj["home"] if x["statusEn"] in ("Questionable", "Day-To-Day"))
    a_out = sum(1 for x in inj["away"] if x["statusEn"] in ("Out", "Doubtful"))
    a_gtd = sum(1 for x in inj["away"] if x["statusEn"] in ("Questionable", "Day-To-Day"))
    inj_adv = clamp((a_out - h_out) * 0.40, -1.6, 1.6)
    if inj["home"] or inj["away"]:
        factors.append({
            "label": "傷兵人數(保守)",
            "valText": f"{game['home_zh']} 缺{h_out}/GTD{h_gtd}｜{game['away_zh']} 缺{a_out}/GTD{a_gtd}",
            "impact": round(inj_adv, 2),
            "note": "免費來源無主力戰力權重，僅做輕微調整",
        })
        if h_gtd + a_gtd >= 2:
            tags.append("傷兵GTD")
            warnings.append(f"兩隊合計有 {h_gtd + a_gtd} 名 GTD/每日觀察球員，建議臨場確認先發名單。")

    model_margin = round(strength_raw + HOME_COURT + form_adv + rest_adv + inj_adv, 2)

    # 5. 初盤異動
    open_home = odds.get("open_home_spread")
    move_diff = 0.0
    if open_home is not None:
        move_diff = round(eff_home - open_home, 2)
        if abs(move_diff) >= 1.5:
            tags.append("大幅變盤")
            dir_txt = (
                f"{game['home_zh']}退盤 {abs(move_diff):.1f} 分"
                if move_diff > 0
                else f"{game['home_zh']}加深 {abs(move_diff):.1f} 分"
            )
            factors.append({
                "label": "國際盤異動",
                "valText": f"{format_mag_to_credit(abs(open_home))} → {format_mag_to_credit(abs(eff_home))}",
                "impact": 0,
                "note": f"{dir_txt}（留意傷兵或資金動向）",
            })
            warnings.append(f"初盤到現盤大幅異動（{dir_txt}），通常與傷兵、輪休或市場資金有關。")

    # 6. 深盤檢查
    if abs(eff_home) >= 11.5:
        tags.append("深盤")
        warnings.append(f"目前讓分達 {abs(eff_home):.1f} 分屬深盤，末節垃圾時間板凳波動較高。")

    # 7. 去抽水公允盤換算（用去水等效線評估空間，但結算保留真實開盤線與水位）
    nv = compute_no_vig_spread(eff_home, odds.get("home_hk"), odds.get("away_hk"))
    eval_home_eff = nv["fairHomeSpread"] if nv["valid"] else eff_home
    eval_is_novig = bool(nv["valid"])

    fav_side = "home" if eff_home < 0 else ("away" if eff_home > 0 else "pk")
    spread_str = format_mag_to_credit(abs(eff_home))
    edge = round(model_margin + eval_home_eff, 2)
    pick_home = edge >= 0
    pick_zh = game["home_zh"] if pick_home else game["away_zh"]
    abs_edge = abs(edge)

    if fav_side == "pk":
        side_type = "平手"
        side_key = "home_pk" if pick_home else "away_pk"
        is_fav_pick = False
        pick_text = f"{pick_zh} 平手盤"
        raw_hk = odds.get("home_hk") if pick_home else odds.get("away_hk")
    else:
        is_fav_pick = (pick_home and fav_side == "home") or ((not pick_home) and fav_side == "away")
        side_type = "讓分" if is_fav_pick else "受讓"
        side_key = ("home_fav" if is_fav_pick else "home_dog") if pick_home else ("away_fav" if is_fav_pick else "away_dog")
        pick_text = f"{pick_zh} {side_type}（{'' if is_fav_pick else '+'}{spread_str}）"
        raw_hk = odds.get("home_hk") if pick_home else odds.get("away_hk")

    spread_hk_defaulted = raw_hk is None
    spread_hk = raw_hk if raw_hk is not None else 0.91

    # 8. 校準後風險把關條件
    pick_is_b2b = (pick_home and h_st["isB2B"]) or ((not pick_home) and a_st["isB2B"])
    opp_is_b2b = (pick_home and a_st["isB2B"]) or ((not pick_home) and h_st["isB2B"])
    if pick_is_b2b:
        wait_reasons.append("推薦側 B2B")
        warnings.append(f"{pick_zh} 屬於背靠背（B2B）出賽，體能下滑與臨時輪休變數大，已強制降為觀望。")
    elif opp_is_b2b:
        warnings.append("對手處於 B2B，建議臨場確認雙方先發有無輪休異動。")

    if raw_hk is not None and raw_hk <= 0.85:
        wait_reasons.append(f"低水位 {raw_hk:.2f}")
        warnings.append(f"推薦方向當前水位僅 {raw_hk:.2f}（≤ 0.85），抽水偏高影響期望值，已強制降為觀望。")

    reverse_move = (abs(move_diff) >= 1.5) and ((pick_home and move_diff > 0) or ((not pick_home) and move_diff < 0))
    if reverse_move:
        wait_reasons.append(f"反向變盤 {abs(move_diff):.1f} 分")
        warnings.append(f"模型偏向 {pick_zh}，但國際盤反向移動達 {abs(move_diff):.1f} 分，建議先查傷兵新聞。")
    elif abs(move_diff) >= 2.5:
        warnings.append(f"國際盤已同向追深 {abs(move_diff):.1f} 分，請留意是否已錯過好價。")

    if h_gtd + a_gtd >= 2:
        wait_reasons.append("多名傷兵 GTD")
    if abs(eff_home) >= 12.5:
        wait_reasons.append("深盤風險")

    base_line_txt = "DK去水等效線" if eval_is_novig else "盤口"
    if abs_edge < 1.5:
        rating, rating_zh = "avoid", "不可碰"
        summary_text = f"模型預估主隊 {model_margin:+.1f} 分，相對{base_line_txt}差距僅 {abs_edge:.1f} 分，屬貼盤區間，缺乏足夠安全邊際。"
    elif abs_edge >= 3.0 and len(wait_reasons) == 0:
        rating, rating_zh = "playable", "可碰"
        summary_text = f"模型預估主隊 {model_margin:+.1f} 分，相對{base_line_txt}具約 {abs_edge:.1f} 分空間且暫無強制風險旗標，可留意 {pick_text}。"
    else:
        rating, rating_zh = "wait", "觀望"
        r_txt = f"觸發風險把關（{'、'.join(wait_reasons)}）" if wait_reasons else "空間仍在 1.5～3.0 分臨界區"
        summary_text = f"模型偏向 {pick_text}（相對{base_line_txt}差約 {abs_edge:.1f} 分），但{r_txt}，建議臨場再確認。"

    # 9. 大小分輔助參考（亦套用去抽水線）
    s_tot = ((h_st["avgPf"] + a_st["avgPa"]) / 2.0) + ((a_st["avgPf"] + h_st["avgPa"]) / 2.0)
    l_tot = ((h_st["l10Pf"] + a_st["l10Pa"]) / 2.0) + ((a_st["l10Pf"] + h_st["l10Pa"]) / 2.0)
    total_pred = round(s_tot * 0.65 + l_tot * 0.35, 1)
    total_val = odds.get("total")
    nvt = compute_no_vig_total(total_val, odds.get("over_hk"), odds.get("under_hk"))
    eval_tot = nvt["fairTotal"] if nvt["valid"] else total_val
    total_edge = round(total_pred - eval_tot, 1) if eval_tot is not None else None
    total_hint = "--"
    if total_edge is not None:
        if abs(total_edge) < 3.0:
            total_hint = "貼盤（大小分不建議硬追）"
        else:
            total_hint = f"偏大分（空間 +{total_edge:.1f}）" if total_edge > 0 else f"偏小分（空間 {total_edge:.1f}）"

    return {
        "modelVer": MODEL_VER,
        "gameId": game["id"],
        "dateKey": game["tw_date_key"],
        "dateMs": game["date_ms"],
        "twTime": game["start_time_tw"],
        "awayZh": game["away_zh"],
        "homeZh": game["home_zh"],
        "lineSource": odds.get("odds_provider") or "Draft Kings",
        "favSide": fav_side,
        "spreadStr": spread_str,
        "spreadEffHome": eff_home,
        "openHomeSpread": open_home,
        "fairSpreadDisplay": nv["fairDisplay"] if nv["valid"] else None,
        "fairEffHome": nv["fairHomeSpread"] if nv["valid"] else None,
        "vigPct": nv["vigPct"] if nv["valid"] else None,
        "spreadHk": spread_hk,
        "spreadHkDefaulted": spread_hk_defaulted,
        "totalStr": format_total_to_credit(total_val) if total_val is not None else None,
        "fairTotalDisplay": nvt["fairDisplay"] if nvt["valid"] else None,
        "totalVigPct": nvt["vigPct"] if nvt["valid"] else None,
        "totalHk": odds.get("over_hk"),
        "totalPred": total_pred,
        "totalEdge": total_edge,
        "totalHint": total_hint,
        "rating": rating,
        "ratingZh": rating_zh,
        "sideKey": side_key,
        "sideType": side_type,
        "isFavPick": is_fav_pick,
        "pickIsHome": pick_home,
        "pickText": pick_text,
        "modelMargin": model_margin,
        "edge": edge,
        "tags": tags,
        "warnings": warnings,
        "factors": factors,
        "summaryText": summary_text,
        "lockedAt": locked_at_str,
        "firstLockedAt": locked_at_str,
        "firstPickText": pick_text,
        "manualLock": False,
        "settled": False,
        "homeScore": None,
        "awayScore": None,
        "resultCode": None,
        "resultLabel": "待開打",
        "profit": None,
        "settledAt": None,
    }, None


def extract_pct_from_label(label, fallback=50):
    m = re.search(r"\d+", str(label or ""))
    return int(m.group(0)) if m else fallback


def compute_bt_summary(records):
    settled = [r for r in records if r.get("settled")]

    def calc_bucket(items):
        win_u = 0.0
        lose_u = 0.0
        profit = 0.0
        for r in items:
            profit += float(r.get("profit") or 0.0)
            code = r.get("resultCode")
            if code == "W":
                win_u += 1.0
            elif code == "HW":
                win_u += extract_pct_from_label(r.get("resultLabel")) / 100.0
            elif code == "L":
                lose_u += 1.0
            elif code == "HL":
                lose_u += extract_pct_from_label(r.get("resultLabel")) / 100.0
        decided = win_u + lose_u
        return {
            "count": len(items),
            "winRatePct": round(win_u / decided * 100.0, 1) if decided > 0 else None,
            "profitUnits": round(profit, 2),
            "roiPct": round(profit / len(items) * 100.0, 1) if items else None,
        }

    overall = calc_bucket(settled)
    overall["total"] = len(records)
    overall["settled"] = len(settled)
    overall["pending"] = len(records) - len(settled)

    by_rating = {k: calc_bucket([r for r in settled if r.get("rating") == k]) for k in ("playable", "wait", "avoid")}
    by_side = {k: calc_bucket([r for r in settled if r.get("sideType") == k]) for k in ("讓分", "受讓", "平手")}
    by_tag = {
        tag: calc_bucket([r for r in settled if tag in (r.get("tags") or [])])
        for tag in ("B2B", "大幅變盤", "深盤", "傷兵GTD")
    }
    vers = sorted({(r.get("modelVer") or "v1") for r in records})
    by_model_ver = {ver: calc_bucket([r for r in settled if (r.get("modelVer") or "v1") == ver]) for ver in vers}
    return {
        "overall": overall,
        "byRating": by_rating,
        "bySide": by_side,
        "byTag": by_tag,
        "byModelVer": by_model_ver,
    }


def settle_record(rec, home_score, away_score, now_text):
    parsed = parse_credit_line(rec.get("spreadStr"), is_total=False)
    if not parsed.get("valid"):
        return False
    ev = eval_credit_spread(
        home_score=int(home_score),
        away_score=int(away_score),
        fav_side=rec.get("favSide", "home"),
        parsed_line=parsed,
        is_fav_pick=bool(rec.get("isFavPick")),
        pick_is_home=bool(rec.get("pickIsHome")),
        hk_odds=rec.get("spreadHk"),
    )
    if not ev:
        return False
    rec["settled"] = True
    rec["homeScore"] = int(home_score)
    rec["awayScore"] = int(away_score)
    rec["resultCode"] = ev["code"]
    rec["resultLabel"] = ev["label"]
    rec["profit"] = ev["profit"]
    rec["settledAt"] = now_text
    return True


def main():
    session = make_session()
    now_tw = datetime.now(TW_TZ)
    now_iso = now_tw.isoformat(timespec="seconds")
    now_short = now_tw.strftime("%m/%d %H:%M")
    now_ms = int(now_tw.timestamp() * 1000)

    fetch_errors = []
    skip_debug = []

    target_tw_keys = [
        (now_tw + timedelta(days=d)).strftime("%Y-%m-%d")
        for d in (-1, 0, 1)
    ]

    prev_latest = load_json_file(LATEST_PATH, {})
    prev_games_map = {}
    for g in prev_latest.get("games") or []:
        if isinstance(g, dict) and g.get("id"):
            prev_games_map[str(g["id"])] = g

    raw_bt = load_json_file(BACKTEST_PATH, {})
    bt_list = raw_bt if isinstance(raw_bt, list) else (raw_bt.get("records") or [])
    bt_map = {str(r["gameId"]): r for r in bt_list if isinstance(r, dict) and r.get("gameId")}

    events_by_id = {}
    for d in (-2, -1, 0, 1):
        compact = (now_tw + timedelta(days=d)).strftime("%Y%m%d")
        data = fetch_json(session, f"{ESPN_BASE}/scoreboard?dates={compact}", fetch_errors, f"sb:{compact}")
        for ev in (data or {}).get("events") or []:
            g = normalize_event(ev)
            if g:
                events_by_id[g["id"]] = g

    window_games = sorted(
        [g for g in events_by_id.values() if g["tw_date_key"] in target_tw_keys],
        key=lambda x: x["date_ms"],
    )

    team_raw_cache = {}
    unique_team_ids = set()
    for g in window_games:
        if g["home_id"]:
            unique_team_ids.add(g["home_id"])
        if g["away_id"]:
            unique_team_ids.add(g["away_id"])
    for tid in sorted(unique_team_ids):
        j = fetch_json(session, f"{ESPN_BASE}/teams/{tid}/schedule?seasontype=2", fetch_errors, f"sched:{tid}")
        evs = (j or {}).get("events") or []
        if not evs and j is not None and len(fetch_errors) < 15:
            fetch_errors.append(f"sched:{tid}:empty")
        team_raw_cache[tid] = evs

    latest_games = []
    dates_grouped = {k: [] for k in target_tw_keys}

    for g in window_games:
        summary = fetch_json(session, f"{ESPN_BASE}/summary?event={g['id']}", fetch_errors, f"sum:{g['id']}")
        pick_odds = choose_best_odds((summary or {}).get("pickcenter") or [], g["home_abbr"], g["away_abbr"])
        odds = merge_odds_dicts(pick_odds, g["odds"])

        prev_g = prev_games_map.get(g["id"]) or {}
        if odds.get("open_home_spread") is None and prev_g.get("open_home_spread") is not None:
            odds["open_home_spread"] = prev_g["open_home_spread"]
        if odds.get("open_total") is None and prev_g.get("open_total") is not None:
            odds["open_total"] = prev_g["open_total"]
        if odds.get("open_home_spread") is None and odds.get("home_spread") is not None:
            odds["open_home_spread"] = odds["home_spread"]
        if odds.get("open_total") is None and odds.get("total") is not None:
            odds["open_total"] = odds["total"]

        moves = list(prev_g.get("odds_moves") or [])
        last_update = prev_g.get("last_odds_update") or ""
        cur_sp, cur_tot = odds.get("home_spread"), odds.get("total")
        if cur_sp is not None or cur_tot is not None:
            prev_sp, prev_tot = prev_g.get("home_spread"), prev_g.get("total")
            if not moves or (cur_sp != prev_sp) or (cur_tot != prev_tot):
                moves.insert(0, {"at": now_short, "spread": cur_sp, "total": cur_tot})
                moves = moves[:20]
                last_update = now_short

        nv = compute_no_vig_spread(odds.get("home_spread"), odds.get("home_hk"), odds.get("away_hk"))
        h_st = compute_team_stats(team_raw_cache.get(g["home_id"], []), g["home_id"], g["et_date_key"])
        a_st = compute_team_stats(team_raw_cache.get(g["away_id"], []), g["away_id"], g["et_date_key"])
        inj = extract_injuries(summary, g["home_id"], g["away_id"])
        starters = extract_starters(summary, g["home_id"], g["away_id"])

        h2h = []
        if a_st:
            for item in a_st["allGames"]:
                if item["opp_abbr"] == g["home_abbr"]:
                    h2h.append({
                        "date": item["tw_mmdd"],
                        "home_score": item["pa"] if item["is_home"] else item["pf"],
                        "away_score": item["pf"] if item["is_home"] else item["pa"],
                        "winner": g["away_zh"] if item["won"] else g["home_zh"],
                    })

        entry = {
            "id": g["id"],
            "league": "NBA",
            "date": g["tw_date_key"],
            "start_time_iso": g["start_time_iso"],
            "start_time_tw": g["start_time_tw"],
            "tw_time": g["start_time_tw"],
            "state": g["state"],
            "status_text": g["status_text"],
            "period": g["period"],
            "clock": g["clock"],
            "home_id": g["home_id"],
            "home_abbr": g["home_abbr"],
            "home_zh": g["home_zh"],
            "home_score": g["home_score"],
            "home_linescores": g["home_linescores"],
            "home_record": (h_st or {}).get("rec") or g["home_record"],
            "home_home_record": (h_st or {}).get("homeRec") or g["home_home_record"],
            "home_l10": (h_st or {}).get("l10Rec", ""),
            "home_streak": (h_st or {}).get("streak", ""),
            "home_avg_pf": (h_st or {}).get("avgPf"),
            "home_avg_pa": (h_st or {}).get("avgPa"),
            "home_l10_pf": (h_st or {}).get("l10Pf"),
            "home_l10_pa": (h_st or {}).get("l10Pa"),
            "home_b2b": (h_st or {}).get("isB2B", False),
            "home_rest_days": (h_st or {}).get("diffDays"),
            "away_id": g["away_id"],
            "away_abbr": g["away_abbr"],
            "away_zh": g["away_zh"],
            "away_score": g["away_score"],
            "away_linescores": g["away_linescores"],
            "away_record": (a_st or {}).get("rec") or g["away_record"],
            "away_road_record": (a_st or {}).get("roadRec") or g["away_road_record"],
            "away_l10": (a_st or {}).get("l10Rec", ""),
            "away_streak": (a_st or {}).get("streak", ""),
            "away_avg_pf": (a_st or {}).get("avgPf"),
            "away_avg_pa": (a_st or {}).get("avgPa"),
            "away_l10_pf": (a_st or {}).get("l10Pf"),
            "away_l10_pa": (a_st or {}).get("l10Pa"),
            "away_b2b": (a_st or {}).get("isB2B", False),
            "away_rest_days": (a_st or {}).get("diffDays"),
            "odds_provider": odds.get("odds_provider", "Draft Kings"),
            "home_spread": odds.get("home_spread"),
            "spread": odds.get("home_spread"),
            "open_home_spread": odds.get("open_home_spread"),
            "open_spread": odds.get("open_home_spread"),
            "fair_home_spread": nv["fairHomeSpread"] if nv["valid"] else None,
            "fair_spread_display": nv["fairDisplay"] if nv["valid"] else None,
            "vig_pct": nv["vigPct"] if nv["valid"] else None,
            "total": odds.get("total"),
            "over_under": odds.get("total"),
            "open_total": odds.get("open_total"),
            "open_over_under": odds.get("open_total"),
            "home_spread_odds": odds.get("home_spread_odds"),
            "away_spread_odds": odds.get("away_spread_odds"),
            "over_odds": odds.get("over_odds"),
            "under_odds": odds.get("under_odds"),
            "last_odds_update": last_update,
            "odds_moves": moves,
            "injuries": inj,
            "starters": starters,
            "h2h": h2h,
        }
        latest_games.append(entry)
        dates_grouped[g["tw_date_key"]].append(entry)

        if g["state"] == "pre":
            snap, reason = analyze_for_backtest(g, h_st, a_st, inj, odds, now_short)
            if snap:
                existing = bt_map.get(g["id"])
                if existing and not existing.get("settled"):
                    snap["firstLockedAt"] = existing.get("firstLockedAt") or existing.get("lockedAt") or now_short
                    snap["firstPickText"] = existing.get("firstPickText") or existing.get("pickText") or snap["pickText"]
                    if existing.get("openHomeSpread") is not None and snap.get("openHomeSpread") is None:
                        snap["openHomeSpread"] = existing["openHomeSpread"]
                bt_map[g["id"]] = snap
            else:
                skip_debug.append({
                    "id": g["id"],
                    "match": f"{g['away_abbr']}@{g['home_abbr']}",
                    "date": g["tw_date_key"],
                    "state": g["state"],
                    "reason": reason,
                    "has_h_st": h_st is not None,
                    "has_a_st": a_st is not None,
                    "home_spread": odds.get("home_spread"),
                })
        elif g["state"] == "post":
            rec = bt_map.get(g["id"])
            if rec and not rec.get("settled"):
                settle_record(rec, g["home_score"], g["away_score"], now_short)

    checked_old = 0
    for gid, rec in bt_map.items():
        if rec.get("settled") or gid in events_by_id:
            continue
        if (rec.get("dateMs") or 0) > now_ms - 2 * 3600 * 1000:
            continue
        if checked_old >= 20:
            break
        checked_old += 1
        old_sum = fetch_json(session, f"{ESPN_BASE}/summary?event={gid}", fetch_errors, f"oldsum:{gid}")
        comp = dig(old_sum or {}, "header", "competitions", 0)
        if not comp:
            continue
        st = dig(comp, "status", "type") or {}
        if st.get("state") != "post" and not st.get("completed"):
            continue
        competitors = comp.get("competitors") or []
        hc = next((c for c in competitors if c.get("homeAway") == "home"), None)
        ac = next((c for c in competitors if c.get("homeAway") == "away"), None)
        hs, as_ = parse_num((hc or {}).get("score")), parse_num((ac or {}).get("score"))
        if hs is not None and as_ is not None:
            settle_record(rec, int(hs), int(as_), now_short)

    latest_payload = {
        "updated_at": now_iso,
        "updated_at_tw": now_short,
        "model_ver": MODEL_VER,
        "games": latest_games,
        "dates": dates_grouped,
    }
    save_json_file(LATEST_PATH, latest_payload)

    bt_records = sorted(bt_map.values(), key=lambda r: r.get("dateMs") or 0, reverse=True)
    debug_info = {
        "model_ver": MODEL_VER,
        "window_games": len(window_games),
        "scoreboard_raw": len(events_by_id),
        "teams_total": len(unique_team_ids),
        "teams_with_events": sum(1 for v in team_raw_cache.values() if v),
        "fetch_errors": fetch_errors[:12],
        "skipped": skip_debug[:15],
    }
    bt_payload = {
        "updated_at": now_iso,
        "updated_at_tw": now_short,
        "model_ver": MODEL_VER,
        "debug": debug_info,
        "summary": compute_bt_summary(bt_records),
        "records": bt_records,
    }
    save_json_file(BACKTEST_PATH, bt_payload)
    print(f"OK [{MODEL_VER}]: {len(latest_games)} games written, {len(bt_records)} backtest records stored.")
    print("DEBUG:", json.dumps(debug_info, ensure_ascii=False))


if __name__ == "__main__":
    main()
