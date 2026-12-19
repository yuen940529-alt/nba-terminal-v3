import base64
import json
import math
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests

TW_TZ = ZoneInfo("Asia/Taipei")
ET_TZ = ZoneInfo("America/New_York")
ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ODDS_API_BASE = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds"

ESPN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://www.espn.com",
    "Referer": "https://www.espn.com/",
}
try:
    from curl_cffi import requests as cffi_requests
    _ESPN_SESSION = cffi_requests.Session(impersonate="chrome")
    _ESPN_SESSION.headers.update({
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": "https://www.espn.com",
        "Referer": "https://www.espn.com/",
    })
    print("[ESPN Client] 已啟用 curl_cffi（Chrome TLS 偽裝）")
except Exception as _exc:
    _ESPN_SESSION = requests.Session()
    _ESPN_SESSION.headers.update(ESPN_HEADERS)
    print(f"[ESPN Client] 未啟用 curl_cffi，退回 requests：{_exc}")

HOME_COURT = 2.4
SPREAD_SIGMA = 11.5
INV_PHI0 = 2.506628
CREDIT_SPREAD_HK = 0.95

TEAM_ZH = {
    "ATL": "老鷹", "BOS": "塞爾提克", "BKN": "籃網", "BRK": "籃網", "CHA": "黃蜂", "CHO": "黃蜂",
    "CHI": "公牛", "CLE": "騎士", "DAL": "獨行俠", "DEN": "金塊", "DET": "活塞", "GSW": "勇士",
    "GS": "勇士", "HOU": "火箭", "IND": "溜馬", "LAC": "快艇", "LAL": "湖人", "MEM": "灰熊",
    "MIA": "熱火", "MIL": "公鹿", "MIN": "灰狼", "NOP": "鵜鶘", "NO": "鵜鶘", "NYK": "尼克",
    "NY": "尼克", "OKC": "雷霆", "ORL": "魔術", "PHI": "76人", "PHX": "太陽", "PHO": "太陽",
    "POR": "拓荒者", "SAC": "國王", "SAS": "馬刺", "SA": "馬刺", "TOR": "暴龍", "UTA": "爵士",
    "UTAH": "爵士", "WAS": "巫師", "WSH": "巫師",
}

TEAM_EN_KEY = {
    "ATL": "HAWKS", "BOS": "CELTICS", "BKN": "NETS", "BRK": "NETS", "CHA": "HORNETS", "CHO": "HORNETS",
    "CHI": "BULLS", "CLE": "CAVALIERS", "DAL": "MAVERICKS", "DEN": "NUGGETS", "DET": "PISTONS",
    "GSW": "WARRIORS", "GS": "WARRIORS", "HOU": "ROCKETS", "IND": "PACERS", "LAC": "CLIPPERS",
    "LAL": "LAKERS", "MEM": "GRIZZLIES", "MIA": "HEAT", "MIL": "BUCKS", "MIN": "TIMBERWOLVES",
    "NOP": "PELICANS", "NO": "PELICANS", "NYK": "KNICKS", "NY": "KNICKS", "OKC": "THUNDER",
    "ORL": "MAGIC", "PHI": "76ERS", "PHX": "SUNS", "PHO": "SUNS", "POR": "TRAIL BLAZERS",
    "SAC": "KINGS", "SAS": "SPURS", "SA": "SPURS", "TOR": "RAPTORS", "UTA": "JAZZ",
    "UTAH": "JAZZ", "WAS": "WIZARDS", "WSH": "WIZARDS",
}

ABBR_ALIAS = {
    "GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS",
    "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA",
}

STAR_TIER_WEIGHT = {
    "nikola jokic": 3.5, "shai gilgeous-alexander": 3.5, "luka doncic": 3.5,
    "giannis antetokounmpo": 3.5, "jayson tatum": 3.2, "anthony edwards": 3.0,
    "stephen curry": 3.0, "kevin durant": 3.0, "victor wembanyama": 3.2,
    "joel embiid": 3.2, "jalen brunson": 2.8, "donovan mitchell": 2.8,
}

NAME_ALIAS = {
    "nic claxton": "nicolas claxton",
    "herb jones": "herbert jones",
    "cam thomas": "cameron thomas",
    "bub carrington": "carlton carrington",
}

STATE_PATH = os.getenv("DAEMON_STATE_PATH", "/tmp/nba_monitor_state.json")
LOCAL_GAMES_PATH = os.getenv("LOCAL_GAMES_PATH", "data/latest_games.json")
LOCAL_BACKTEST_PATH = os.getenv("LOCAL_BACKTEST_PATH", "data/backtest_log.json")
RUN_MODE = os.getenv("RUN_MODE", "once").strip().lower()
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
GH_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GH_REPO = os.getenv("GITHUB_REPO", "yuen940529-alt/nba-terminal-v3").strip()
GH_BRANCH = os.getenv("GITHUB_BRANCH", "main").strip()

_BT_SEED_FAILED = False


def norm_abbr(abbr):
    a = str(abbr or "").strip().upper()
    return ABBR_ALIAS.get(a, a)


def clamp(val, lo, hi):
    return max(lo, min(hi, val))


def parse_num(v):
    if v is None or v == "":
        return None
    s = str(v).strip().upper().replace("PK", "0").replace("EVEN", "0").replace("EV", "0")
    try:
        n = float(s)
        return n if math.isfinite(n) else None
    except ValueError:
        return None


def parse_minutes(m_txt):
    s = str(m_txt or "").strip()
    if not s or s.upper() in ("DNP", "0", "0:00", "--"):
        return 0.0
    if ":" in s:
        parts = s.split(":")
        try:
            return float(parts[0]) + float(parts[1]) / 60.0
        except ValueError:
            return 0.0
    val = parse_num(s)
    return float(val) if val is not None else 0.0


def american_to_hk(odds):
    n = parse_num(odds)
    if n is None or n == 0:
        return None
    if abs(n) <= 5:
        return round(n, 2)
    return round(100.0 / abs(n), 2) if n < 0 else round(n / 100.0, 2)


def american_to_prob(odds):
    n = parse_num(odds)
    if n is None or n == 0:
        return None
    if n < 0:
        return abs(n) / (abs(n) + 100.0)
    return 100.0 / (n + 100.0)


def prob_to_implied_spread(home_prob):
    if home_prob is None or home_prob <= 0.02 or home_prob >= 0.98:
        return None
    z = math.log(home_prob / (1.0 - home_prob)) / 1.702
    return round(-z * SPREAD_SIGMA, 2)


def fmt_credit(mag):
    if mag is None or not math.isfinite(mag):
        return "--"
    m = abs(float(mag))
    if m < 0.01:
        return "平手"
    frac = m - math.floor(m)
    if abs(frac - 0.5) < 0.02:
        return f"{math.floor(m)}.5"
    base = round(m)
    adj_pct = round((base - m) * 200)
    if adj_pct == 0:
        return "平手" if base == 0 else f"{base}平"
    sign = "+" if adj_pct > 0 else "-"
    return f"{base}{sign}{abs(adj_pct)}"


def eval_credit_spread_py(home_score, away_score, fav_side, eff_mag, is_fav_pick, pick_is_home, hk=CREDIT_SPREAD_HK):
    hk_val = hk if (hk and hk > 0) else CREDIT_SPREAD_HK
    m = abs(float(eff_mag or 0.0))
    if m < 0.01 or fav_side == "pk":
        if home_score == away_score:
            code, factor, label = "P", 0.0, "和局退本"
        elif (home_score > away_score) == bool(pick_is_home):
            code, factor, label = "W", 1.0, "全贏"
        else:
            code, factor, label = "L", -1.0, "全輸"
    else:
        margin = (home_score - away_score) if fav_side == "home" else (away_score - home_score)
        frac = m - math.floor(m)
        is_half = abs(frac - 0.5) < 0.02
        if is_half:
            won = (margin > m) == bool(is_fav_pick)
            code, factor, label = ("W", 1.0, "全贏") if won else ("L", -1.0, "全輸")
        else:
            base = round(m)
            adj_pct = round((base - m) * 200)
            if margin > base:
                code, factor, label = ("W", 1.0, "全贏") if is_fav_pick else ("L", -1.0, "全輸")
            elif margin < base:
                code, factor, label = ("L", -1.0, "全輸") if is_fav_pick else ("W", 1.0, "全贏")
            else:
                pct_signed = adj_pct if is_fav_pick else -adj_pct
                if pct_signed == 0:
                    code, factor, label = "P", 0.0, "和局退本"
                elif pct_signed > 0:
                    code, factor, label = "HW", pct_signed / 100.0, f"贏 {pct_signed}%"
                else:
                    code, factor, label = "HL", pct_signed / 100.0, f"輸 {abs(pct_signed)}%"
    profit = round(factor * hk_val, 3) if factor > 0 else round(factor, 3)
    return {"code": code, "label": label, "profit": profit}


def send_telegram(text):
    if not TG_TOKEN or not TG_CHAT_ID:
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json={"chat_id": TG_CHAT_ID, "text": text, "disable_web_page_preview": True},
            timeout=12,
        )
        return resp.ok
    except Exception as exc:
        print(f"[TG 錯誤] {exc}")
        return False


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    data.setdefault("snapshots", {})
                    data.setdefault("last_alerts", {})
                    data.setdefault("last_odds_fetch", 0.0)
                    data.setdefault("odds_cache", {})
                    data.setdefault("last_gh_push", 0.0)
                    data.setdefault("last_bt_push", 0.0)
                    data.setdefault("api_credits_remaining", None)
                    return data
        except Exception:
            pass
    return {
        "snapshots": {},
        "last_alerts": {},
        "last_odds_fetch": 0.0,
        "odds_cache": {},
        "last_gh_push": 0.0,
        "last_bt_push": 0.0,
        "api_credits_remaining": None,
    }


def save_state(st):
    try:
        parent = os.path.dirname(STATE_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[存檔錯誤] {exc}")


def load_backtest_log():
    global _BT_SEED_FAILED
    _BT_SEED_FAILED = False
    records_map = {}
    if os.path.exists(LOCAL_BACKTEST_PATH):
        try:
            with open(LOCAL_BACKTEST_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            arr = data if isinstance(data, list) else (data.get("records") or [])
            for r in arr:
                if isinstance(r, dict) and r.get("gameId"):
                    records_map[str(r["gameId"])] = r
        except Exception as exc:
            print(f"[讀取回測檔錯誤] {exc}")
        return records_map

    if GH_TOKEN and GH_REPO:
        api_url = f"https://api.github.com/repos/{GH_REPO}/contents/data/backtest_log.json"
        headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github.raw"}
        try:
            r = requests.get(f"{api_url}?ref={GH_BRANCH}", headers=headers, timeout=15)
            if r.status_code == 404:
                print("[回測初始化] GitHub 尚無舊 backtest_log.json，從空白紀錄開始。")
                return records_map
            r.raise_for_status()
            if not r.text.strip():
                return records_map
            data = r.json()
            arr = data if isinstance(data, list) else (data.get("records") or [])
            for item in arr:
                if isinstance(item, dict) and item.get("gameId"):
                    records_map[str(item["gameId"])] = item
            print(f"[回測繼承] 已從 GitHub 載入既有 {len(records_map)} 筆紀錄。")
        except Exception as exc:
            _BT_SEED_FAILED = True
            print(f"[回測繼承失敗] 暫停寫入與回推避免覆蓋舊檔：{exc}")
    return records_map


def build_team_ats_stats(bt_map):
    """從已結算的 backtest_log 建立各隊近期 ATS 淨勝盤分與深盤(>=7.5)履約統計"""
    team_games = {}
    settled = [
        r for r in bt_map.values()
        if r.get("settled")
        and r.get("homeScore") is not None
        and r.get("awayScore") is not None
        and parse_num(r.get("spreadEffHome")) is not None
    ]
    settled.sort(key=lambda x: x.get("dateMs") or 0)

    for r in settled:
        h_zh = str(r.get("homeZh") or "").strip()
        a_zh = str(r.get("awayZh") or "").strip()
        eff_home = float(parse_num(r.get("spreadEffHome")))
        actual_margin = float(r["homeScore"]) - float(r["awayScore"])
        ats_home = actual_margin + eff_home  # > 0 代表主隊過盤
        ats_away = -ats_home                 # > 0 代表客隊過盤
        is_deep = abs(eff_home) >= 7.5

        if h_zh:
            team_games.setdefault(h_zh, []).append({
                "ats_margin": ats_home,
                "covered": ats_home > 0.05,
                "push": abs(ats_home) <= 0.05,
                "is_deep": is_deep,
                "is_fav": eff_home < -0.05,
            })
        if a_zh:
            team_games.setdefault(a_zh, []).append({
                "ats_margin": ats_away,
                "covered": ats_away > 0.05,
                "push": abs(ats_away) <= 0.05,
                "is_deep": is_deep,
                "is_fav": eff_home > 0.05,
            })

    stats = {}
    for team, arr in team_games.items():
        recent = arr[-10:]
        n = len(recent)
        valid = [x for x in recent if not x["push"]]
        avg_ats_margin = sum(x["ats_margin"] for x in recent) / n if n else 0.0
        ats_rate = (sum(1 for x in valid if x["covered"]) / len(valid)) if valid else 0.5

        deep_fav = [x for x in arr[-15:] if x["is_deep"] and x["is_fav"] and not x["push"]]
        deep_dog = [x for x in arr[-15:] if x["is_deep"] and not x["is_fav"] and not x["push"]]
        stats[team] = {
            "n": n,
            "avg_ats_margin": round(avg_ats_margin, 2),
            "ats_rate": round(ats_rate, 3),
            "deep_fav_n": len(deep_fav),
            "deep_fav_rate": round(sum(1 for x in deep_fav if x["covered"]) / len(deep_fav), 3) if deep_fav else None,
            "deep_dog_n": len(deep_dog),
            "deep_dog_rate": round(sum(1 for x in deep_dog if x["covered"]) / len(deep_dog), 3) if deep_dog else None,
        }
    return stats


def push_json_to_github(repo_path, payload, commit_msg):
    if not GH_TOKEN or not GH_REPO:
        return False
    api_url = f"https://api.github.com/repos/{GH_REPO}/contents/{repo_path}"
    headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    try:
        sha = None
        get_r = requests.get(f"{api_url}?ref={GH_BRANCH}", headers=headers, timeout=12)
        if get_r.ok:
            sha = get_r.json().get("sha")
        elif get_r.status_code != 404:
            print(f"[GitHub 讀取失敗 {repo_path}] HTTP {get_r.status_code}: {get_r.text[:160]}")
            return False
        content_b64 = base64.b64encode(
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        ).decode("ascii")
        body = {"message": commit_msg, "content": content_b64, "branch": GH_BRANCH}
        if sha:
            body["sha"] = sha
        put_r = requests.put(api_url, headers=headers, json=body, timeout=15)
        if not put_r.ok:
            print(f"[GitHub 同步失敗 {repo_path}] HTTP {put_r.status_code}: {put_r.text[:160]}")
        return put_r.ok
    except Exception as exc:
        print(f"[GitHub 同步錯誤 {repo_path}] {exc}")
        return False


def save_backtest_log(records_map, now_tw, st, now_ts, force_push=False):
    if _BT_SEED_FAILED:
        print("[跳過寫入回測] 尚未成功從 GitHub 繼承舊紀錄，本輪略過以防覆蓋。")
        return
    records = sorted(records_map.values(), key=lambda x: x.get("dateMs") or 0, reverse=True)[:300]
    payload = {
        "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "records": records,
    }
    try:
        parent = os.path.dirname(LOCAL_BACKTEST_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(LOCAL_BACKTEST_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[雲端回測] 已更新 {LOCAL_BACKTEST_PATH}（共 {len(records)} 筆）")
    except Exception as exc:
        print(f"[寫入回測檔錯誤] {exc}")

    if force_push or (now_ts - st.get("last_bt_push", 0.0) >= 1200):
        if push_json_to_github("data/backtest_log.json", payload, "chore: auto sync NBA backtest log"):
            st["last_bt_push"] = now_ts


def sync_games_to_repo(payload, st, now_ts, force=False):
    try:
        parent = os.path.dirname(LOCAL_GAMES_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(LOCAL_GAMES_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[本機寫檔錯誤] {exc}")

    if not force and (now_ts - st.get("last_gh_push", 0.0) < 300):
        return
    if push_json_to_github("data/latest_games.json", payload, "chore: auto sync NBA A+B verdict"):
        st["last_gh_push"] = now_ts


def fetch_json(url, timeout=12, retries=2):
    last_exc = None
    for attempt in range(retries + 1):
        try:
            resp = _ESPN_SESSION.get(url, timeout=timeout)
            if resp.status_code >= 400:
                snippet = " ".join((resp.text or "").split())[:140]
                err = requests.HTTPError(
                    f"HTTP {resp.status_code} for url: {url} | body: {snippet}",
                    response=resp,
                )
                if resp.status_code == 403:
                    if attempt == 0:
                        last_exc = err
                        time.sleep(1.0)
                        continue
                    raise err
                if (resp.status_code == 429 or resp.status_code >= 500) and attempt < retries:
                    last_exc = err
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise err
            return resp.json()
        except requests.HTTPError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
                continue
            raise
    if last_exc:
        raise last_exc


def parse_espn_odds(odds_obj, home_abbr, away_abbr):
    if not odds_obj:
        return None
    h_norm = norm_abbr(home_abbr)
    a_norm = norm_abbr(away_abbr)
    home_spread = parse_num(odds_obj.get("spread"))
    details = str(odds_obj.get("details") or "").strip()
    if details.upper() in ("EVEN", "PK"):
        home_spread = 0.0
    elif " " in details:
        parts = details.split()
        d_norm = norm_abbr(parts[0])
        val = parse_num(parts[1])
        if val is not None:
            if d_norm == h_norm:
                home_spread = val
            elif d_norm == a_norm:
                home_spread = -val
    open_sp = parse_num(
        odds_obj.get("pointSpread", {}).get("home", {}).get("open", {}).get("line")
        or odds_obj.get("openSpread")
    )
    close_sp = parse_num(
        odds_obj.get("pointSpread", {}).get("home", {}).get("close", {}).get("line")
    )
    spread = close_sp if close_sp is not None else home_spread
    total = parse_num(odds_obj.get("overUnder"))
    home_hk = american_to_hk(odds_obj.get("homeTeamOdds", {}).get("spreadOdds"))
    away_hk = american_to_hk(odds_obj.get("awayTeamOdds", {}).get("spreadOdds"))
    return {
        "provider": odds_obj.get("provider", {}).get("name") or "ESPN",
        "spread": spread,
        "open_spread": open_sp if open_sp is not None else spread,
        "total": total,
        "home_hk": home_hk,
        "away_hk": away_hk,
        "us_avg_spread": None,
        "sharp_diff": None,
        "ml_home_prob": None,
        "ml_implied_spread": None,
    }


def extract_bookmaker_spread(bm, ht, at):
    sp_mkt = next((m for m in (bm.get("markets") or []) if m.get("key") == "spreads"), None)
    if not sp_mkt:
        return None, None, None
    ht_u, at_u = ht.strip().upper(), at.strip().upper()
    spread, home_hk, away_hk = None, None, None
    for oc in sp_mkt.get("outcomes") or []:
        oname = str(oc.get("name") or "").strip().upper()
        pt = parse_num(oc.get("point"))
        hk = american_to_hk(oc.get("price"))
        if oname == ht_u and pt is not None:
            spread = pt
            home_hk = hk
        elif oname == at_u and pt is not None:
            away_hk = hk
            if spread is None:
                spread = -pt
    return spread, home_hk, away_hk


def extract_bookmaker_total(bm):
    tot_mkt = next((m for m in (bm.get("markets") or []) if m.get("key") == "totals"), None)
    if not tot_mkt:
        return None
    for oc in tot_mkt.get("outcomes") or []:
        pt = parse_num(oc.get("point"))
        if pt is not None:
            return pt
    return None


def extract_bookmaker_h2h_prob(bm, ht, at):
    h2h_mkt = next((m for m in (bm.get("markets") or []) if m.get("key") == "h2h"), None)
    if not h2h_mkt:
        return None
    ht_u, at_u = ht.strip().upper(), at.strip().upper()
    p_h, p_a = None, None
    for oc in h2h_mkt.get("outcomes") or []:
        oname = str(oc.get("name") or "").strip().upper()
        prob = american_to_prob(oc.get("price"))
        if oname == ht_u:
            p_h = prob
        elif oname == at_u:
            p_a = prob
    if p_h and p_a and (p_h + p_a) > 0:
        return round(p_h / (p_h + p_a), 4)
    return None


def merge_odds_api_into_game(g, odds_map):
    if not odds_map:
        return
    h_ab, a_ab = g["home"]["abbr"].upper(), g["away"]["abbr"].upper()
    h_en = TEAM_EN_KEY.get(h_ab, h_ab)
    a_en = TEAM_EN_KEY.get(a_ab, a_ab)
    g_ms = g.get("date_ms") or 0

    for ev in odds_map.values():
        ht = str(ev.get("home_team") or "")
        at = str(ev.get("away_team") or "")
        ht_u, at_u = ht.upper(), at.upper()

        normal_match = (h_en in ht_u) and (a_en in at_u)
        swapped_match = (h_en in at_u) and (a_en in ht_u)
        if not normal_match and not swapped_match:
            continue

        ct = ev.get("commence_time")
        if ct and g_ms:
            try:
                ev_ms = int(datetime.fromisoformat(ct.replace("Z", "+00:00")).timestamp() * 1000)
                if abs(ev_ms - g_ms) > 12 * 3600 * 1000:
                    continue
            except Exception:
                pass

        bms = {b.get("key"): b for b in (ev.get("bookmakers") or [])}
        chosen = bms.get("pinnacle") or bms.get("draftkings") or bms.get("fanduel") or bms.get("betmgm")
        if not chosen:
            continue

        target_ht, target_at = (at, ht) if swapped_match else (ht, at)
        base_odds = g.get("odds") or {}
        spread, home_hk, away_hk = extract_bookmaker_spread(chosen, target_ht, target_at)
        if spread is None:
            spread = base_odds.get("spread")
            home_hk = base_odds.get("home_hk")
            away_hk = base_odds.get("away_hk")

        total = extract_bookmaker_total(chosen)
        if total is None:
            total = base_odds.get("total")

        ml_home_prob = extract_bookmaker_h2h_prob(chosen, target_ht, target_at)
        ml_implied_spread = prob_to_implied_spread(ml_home_prob)

        us_spreads = []
        for us_key in ("draftkings", "fanduel", "betmgm"):
            if us_key in bms:
                us_sp, _, _ = extract_bookmaker_spread(bms[us_key], target_ht, target_at)
                if us_sp is not None:
                    us_spreads.append(us_sp)

        us_avg_spread = round(sum(us_spreads) / len(us_spreads), 2) if us_spreads else None
        sharp_diff = None
        if bms.get("pinnacle") and spread is not None and us_avg_spread is not None:
            sharp_diff = round(spread - us_avg_spread, 2)

        open_sp = base_odds.get("open_spread")
        g["odds"] = {
            "provider": chosen.get("title") or chosen.get("key") or "OddsAPI",
            "spread": spread,
            "open_spread": open_sp if open_sp is not None else spread,
            "total": total,
            "home_hk": home_hk,
            "away_hk": away_hk,
            "us_avg_spread": us_avg_spread,
            "sharp_diff": sharp_diff,
            "ml_home_prob": ml_home_prob,
            "ml_implied_spread": ml_implied_spread,
        }
        return


def compute_novig_spread(home_spread, home_hk, away_hk):
    if home_spread is None or not home_hk or not away_hk or home_hk <= 0 or away_hk <= 0:
        return None
    p_h_raw = 1.0 / (1.0 + home_hk)
    p_a_raw = 1.0 / (1.0 + away_hk)
    tot = p_h_raw + p_a_raw
    p_h = p_h_raw / tot
    vig = round((tot - 1.0) * 100.0, 1)
    shift = clamp(INV_PHI0 * SPREAD_SIGMA * (p_h - 0.5), -1.5, 1.5)
    fair_home = round(home_spread - shift, 3)
    fav = "home" if fair_home < -0.062 else ("away" if fair_home > 0.062 else "pk")
    approx_mag = round(abs(fair_home) * 8.0) / 8.0
    return {
        "fair_home_spread": fair_home,
        "fair_fav": fav,
        "fair_mag_str": "平手" if fav == "pk" else fmt_credit(approx_mag),
        "vig_pct": vig,
    }


def _fetch_games_for_tw_date(target_dt, stats=None):
    d_prev = (target_dt - timedelta(days=1)).strftime("%Y%m%d")
    d_curr = target_dt.strftime("%Y%m%d")
    target_key = target_dt.strftime("%Y-%m-%d")
    found = {}
    for d_str in (d_prev, d_curr):
        try:
            data = fetch_json(f"{ESPN_BASE}/scoreboard?dates={d_str}")
            if stats is not None:
                stats["ok"] += 1
        except Exception as exc:
            if stats is not None:
                stats["err"] += 1
            print(f"[ESPN Scoreboard 失敗 {d_str}] {exc}")
            continue
        for ev in data.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            if len(comps) < 2:
                continue
            home_c = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
            away_c = next((c for c in comps if c.get("homeAway") == "away"), comps[1])
            dt_utc = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
            dt_tw = dt_utc.astimezone(TW_TZ)
            dt_et = dt_utc.astimezone(ET_TZ)
            if dt_tw.strftime("%Y-%m-%d") != target_key:
                continue
            h_abbr = home_c.get("team", {}).get("abbreviation", "")
            a_abbr = away_c.get("team", {}).get("abbreviation", "")
            odds = parse_espn_odds((comp.get("odds") or [None])[0], h_abbr, a_abbr)
            st_type = ev.get("status", {}).get("type", {})
            found[str(ev["id"])] = {
                "id": str(ev["id"]),
                "tw_date_key": target_key,
                "start_dt_tw": dt_tw,
                "date_ms": int(dt_utc.timestamp() * 1000),
                "tw_time": dt_tw.strftime("%H:%M"),
                "et_date_key": dt_et.strftime("%Y-%m-%d"),
                "state": st_type.get("state", "pre"),
                "short_detail": st_type.get("shortDetail", ""),
                "home": {
                    "id": str(home_c.get("team", {}).get("id", "")),
                    "abbr": h_abbr,
                    "zh": TEAM_ZH.get(h_abbr.upper(), h_abbr),
                    "score": parse_num(home_c.get("score")) or 0,
                },
                "away": {
                    "id": str(away_c.get("team", {}).get("id", "")),
                    "abbr": a_abbr,
                    "zh": TEAM_ZH.get(a_abbr.upper(), a_abbr),
                    "score": parse_num(away_c.get("score")) or 0,
                },
                "odds": odds,
            }
    return sorted(found.values(), key=lambda x: x["start_dt_tw"])


def get_scoreboard_games(now_tw):
    stats = {"ok": 0, "err": 0}
    today_games = _fetch_games_for_tw_date(now_tw, stats=stats)
    has_active_today = any(g["state"] in ("pre", "in") for g in today_games)
    if today_games and has_active_today:
        return today_games, stats
    tomorrow_dt = now_tw + timedelta(days=1)
    tomorrow_games = _fetch_games_for_tw_date(tomorrow_dt, stats=stats)
    if tomorrow_games:
        print(f"[賽程切換] 今日賽事已結束或無賽程，自動切換抓取明日（{tomorrow_dt.strftime('%Y-%m-%d')}）賽程。")
        return tomorrow_games, stats
    return today_games, stats


def settle_pending_backtest(bt_map, current_games, now_tw):
    post_scores = {
        g["id"]: (g["home"]["score"], g["away"]["score"])
        for g in current_games
        if g["state"] == "post"
    }
    pending_dates = set()
    for rec in bt_map.values():
        if not rec.get("settled") and rec.get("gameId") not in post_scores and rec.get("dateKey"):
            pending_dates.add(rec["dateKey"])

    for d_key in sorted(pending_dates)[-5:]:
        try:
            dt_obj = datetime.strptime(d_key, "%Y-%m-%d").replace(tzinfo=TW_TZ)
            if dt_obj.date() > now_tw.date():
                continue
            for g in _fetch_games_for_tw_date(dt_obj):
                if g["state"] == "post":
                    post_scores[g["id"]] = (g["home"]["score"], g["away"]["score"])
        except Exception as exc:
            print(f"[回測結算補抓失敗 {d_key}] {exc}")

    settled_cnt = 0
    for gid, rec in bt_map.items():
        if rec.get("settled") or gid not in post_scores:
            continue
        h_sc, a_sc = post_scores[gid]
        eff_home = parse_num(rec.get("spreadEffHome"))
        if eff_home is None:
            continue
        ev = eval_credit_spread_py(
            h_sc,
            a_sc,
            rec.get("favSide") or "home",
            abs(eff_home),
            bool(rec.get("isFavPick")),
            bool(rec.get("pickIsHome")),
            parse_num(rec.get("spreadHk")) or CREDIT_SPREAD_HK,
        )
        rec["settled"] = True
        rec["homeScore"] = int(h_sc)
        rec["awayScore"] = int(a_sc)
        rec["resultCode"] = ev["code"]
        rec["resultLabel"] = ev["label"]
        rec["profit"] = ev["profit"]
        settled_cnt += 1

    if settled_cnt:
        print(f"[雲端回測結算] 本次自動結算 {settled_cnt} 場完賽紀錄。")
    return settled_cnt


def maybe_fetch_odds_api(st, now_ts, has_any_pregame, has_soon_pregame):
    if not ODDS_API_KEY:
        return
    if not has_any_pregame:
        print("[Odds API] 目前無未開打賽事，跳過抓取以節省點數。")
        return

    interval = 180 if has_soon_pregame else 1200
    if now_ts - st.get("last_odds_fetch", 0.0) < interval:
        return

    rem = st.get("api_credits_remaining")
    low_credit_mode = (rem is not None and rem < 2000)
    if low_credit_mode:
        markets = "spreads"
        bookmakers = "pinnacle"
        print(f"[Odds API 省電模式] 剩餘 {rem} 點，降級僅抓 Pinnacle 讓分。")
    else:
        markets = "spreads,totals,h2h"
        bookmakers = "pinnacle,draftkings,fanduel,betmgm"

    try:
        url = (
            f"{ODDS_API_BASE}?apiKey={ODDS_API_KEY}"
            f"&markets={markets}&bookmakers={bookmakers}&oddsFormat=american"
        )
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        rem_hdr = resp.headers.get("x-requests-remaining")
        used_hdr = resp.headers.get("x-requests-used")
        if rem_hdr is not None:
            try:
                st["api_credits_remaining"] = int(float(rem_hdr))
            except ValueError:
                pass
        print(f"[Odds API 成功] 本月已用 {used_hdr} 點｜剩餘 {rem_hdr} 點")
        items = resp.json()
        st["last_odds_fetch"] = now_ts
        if isinstance(items, list):
            st["odds_cache"] = {it.get("id", ""): it for it in items if it.get("id")}
    except Exception as exc:
        print(f"[Odds API 失敗] {exc}")


def compute_team_basic(team_id, target_et_key, cache):
    if not team_id:
        return None, []
    if team_id not in cache:
        try:
            data = fetch_json(f"{ESPN_BASE}/teams/{team_id}/schedule?seasontype=2")
            cache[team_id] = data.get("events") or []
        except Exception as exc:
            print(f"[ESPN Schedule 失敗 {team_id}] {exc}")
            cache[team_id] = []
    events = cache[team_id]
    completed = []
    for ev in events:
        comp = (ev.get("competitions") or [{}])[0]
        st_type = comp.get("status", {}).get("type", {})
        if st_type.get("state") != "post" and not st_type.get("completed"):
            continue
        dt_et = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET_TZ)
        et_key = dt_et.strftime("%Y-%m-%d")
        if target_et_key and et_key >= target_et_key:
            continue
        comps = comp.get("competitors") or []
        me = next((c for c in comps if str(c.get("team", {}).get("id")) == str(team_id)), None)
        opp = next((c for c in comps if str(c.get("team", {}).get("id")) != str(team_id)), None)
        if not me or not opp:
            continue
        pf = parse_num(me.get("score", {}).get("value") if isinstance(me.get("score"), dict) else me.get("score"))
        pa = parse_num(opp.get("score", {}).get("value") if isinstance(opp.get("score"), dict) else opp.get("score"))
        if pf is None or pa is None:
            continue
        completed.append({"id": str(ev.get("id") or ""), "et_date": et_key, "is_home": me.get("homeAway") == "home", "pf": pf, "pa": pa})
    completed.sort(key=lambda x: x["et_date"])
    if not completed:
        return None, []
    n = len(completed)
    avg_margin = sum(x["pf"] - x["pa"] for x in completed) / n
    home_gs = [x for x in completed if x["is_home"]]
    road_gs = [x for x in completed if not x["is_home"]]
    home_margin = (sum(x["pf"] - x["pa"] for x in home_gs) / len(home_gs)) if home_gs else avg_margin
    road_margin = (sum(x["pf"] - x["pa"] for x in road_gs) / len(road_gs)) if road_gs else avg_margin
    l10 = completed[-10:]
    l10_margin = sum(x["pf"] - x["pa"] for x in l10) / len(l10)
    last_et = datetime.strptime(completed[-1]["et_date"], "%Y-%m-%d").date()
    curr_et = datetime.strptime(target_et_key, "%Y-%m-%d").date()
    diff_days = (curr_et - last_et).days
    return {
        "avg_margin": avg_margin,
        "home_margin": home_margin,
        "road_margin": road_margin,
        "l10_margin": l10_margin,
        "home_n": len(home_gs),
        "road_n": len(road_gs),
        "is_b2b": diff_days == 1,
        "diff_days": diff_days,
    }, completed[-5:]


def _norm_name(name):
    raw = str(name or "").strip()
    ascii_txt = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"\b(jr\.?|sr\.?|ii|iii|iv|v)\b", "", ascii_txt.lower())
    cleaned = re.sub(r"[^a-z0-9\s-]", " ", cleaned)
    normed = " ".join(cleaned.split())
    return NAME_ALIAS.get(normed, normed)


def fetch_recent_active_players(recent_games, team_id, summary_cache):
    active = {}
    for item in recent_games[-3:]:
        eid = item.get("id")
        if not eid:
            continue
        if eid not in summary_cache:
            try:
                summary_cache[eid] = fetch_json(f"{ESPN_BASE}/summary?event={eid}")
            except Exception:
                summary_cache[eid] = {}
        data = summary_cache[eid] or {}
        for blk in (data.get("boxscore") or {}).get("players") or []:
            if str(blk.get("team", {}).get("id", "")) != str(team_id):
                continue
            grp = (blk.get("statistics") or [None])[0]
            if not grp:
                continue
            labels = [str(x).upper() for x in (grp.get("labels") or [])]
            min_i = labels.index("MIN") if "MIN" in labels else -1
            pts_i = labels.index("PTS") if "PTS" in labels else -1
            pm_i = labels.index("+/-") if "+/-" in labels else -1
            for ath in grp.get("athletes") or []:
                ath_obj = ath.get("athlete") or {}
                aid = str(ath_obj.get("id") or "").strip()
                name = ath_obj.get("displayName", "")
                key = _norm_name(name)
                stats = ath.get("stats") or []
                mins_val = parse_minutes(stats[min_i] if 0 <= min_i < len(stats) else "0")
                pts_val = parse_num(stats[pts_i] if 0 <= pts_i < len(stats) else 0) or 0.0
                pm_val = parse_num(stats[pm_i] if 0 <= pm_i < len(stats) else 0) or 0.0
                played = mins_val > 0.5
                is_starter = bool(ath.get("starter"))
                if played:
                    for k in ({key} | ({f"id:{aid}"} if aid else set())):
                        if not k:
                            continue
                        cur = active.get(k, {
                            "games": 0, "starter_games": 0,
                            "pts_sum": 0.0, "min_sum": 0.0, "pm_sum": 0.0,
                            "starter": False,
                        })
                        cur["games"] += 1
                        if is_starter:
                            cur["starter_games"] += 1
                        cur["pts_sum"] += pts_val
                        cur["min_sum"] += mins_val
                        cur["pm_sum"] += pm_val
                        cur["starter"] = cur["starter"] or is_starter
                        active[k] = cur
    return active


def compute_injury_weight(side_inj_out, recent_active_map):
    """實時動態球員權重：結合上場時間(MIN)、得分(PTS)、正負值(+/-)與明星底盤"""
    total = 0.0
    notes = []
    for entry in side_inj_out:
        raw_part = entry.split("(")[0].strip()
        aid = ""
        name = raw_part
        if "#" in raw_part:
            name, aid = raw_part.rsplit("#", 1)
            name, aid = name.strip(), aid.strip()
        key = _norm_name(name)
        base_w = STAR_TIER_WEIGHT.get(key, 0.35)
        act = (recent_active_map.get(f"id:{aid}") if aid else None) or recent_active_map.get(key)
        if act and act["games"] >= 2:
            avg_pts = act["pts_sum"] / act["games"]
            avg_min = act["min_sum"] / act["games"]
            avg_pm = act["pm_sum"] / act["games"]
            starter_ratio = act["starter_games"] / act["games"]
            is_core_starter = starter_ratio >= 0.67 or (act["starter"] and avg_min >= 26)

            perf_w = (avg_min / 34.0) * 1.15 + (avg_pts / 24.0) * 1.35 + clamp(avg_pm / 12.0, -0.35, 0.45)
            if is_core_starter:
                perf_w = max(perf_w, 1.35)
            dyn_w = clamp(max(base_w * 0.85, perf_w), 0.35, 3.8)
            total += dyn_w
            role_tag = "先發" if is_core_starter else "輪替"
            notes.append(f"{name}({role_tag}-{dyn_w:.1f}|近{avg_min:.0f}分/{avg_pts:.0f}pts)")
        else:
            low_w = min(0.25, base_w * 0.15)
            total += low_w
    return round(clamp(total, 0.0, 5.5), 2), notes


def fetch_summary_info(game_id, home_id, away_id, summary_cache):
    inj_out = {"home": [], "away": []}
    inj_gtd = {"home": [], "away": []}
    starters = {"home": [], "away": []}
    try:
        data = fetch_json(f"{ESPN_BASE}/summary?event={game_id}")
        summary_cache[str(game_id)] = data
    except Exception as exc:
        print(f"[ESPN Summary 失敗 {game_id}] {exc}")
        return inj_out, inj_gtd, starters

    for blk in data.get("injuries") or []:
        tid = str(blk.get("team", {}).get("id", ""))
        side = "home" if tid == str(home_id) else ("away" if tid == str(away_id) else None)
        if not side:
            continue
        for inj in blk.get("injuries") or []:
            ath_obj = inj.get("athlete") or {}
            name = ath_obj.get("displayName", "")
            aid = str(ath_obj.get("id") or "").strip()
            status = inj.get("status", "")
            if not name:
                continue
            tag_name = f"{name}#{aid}" if aid else name
            if status in ("Out", "Doubtful"):
                inj_out[side].append(f"{tag_name}({status})")
            elif status in ("Questionable", "Day-To-Day"):
                inj_gtd[side].append(f"{name}({status})")

    for blk in (data.get("boxscore") or {}).get("players") or []:
        tid = str(blk.get("team", {}).get("id", ""))
        side = "home" if tid == str(home_id) else ("away" if tid == str(away_id) else None)
        if not side:
            continue
        grp = (blk.get("statistics") or [None])[0]
        if grp:
            starters[side] = [
                a.get("athlete", {}).get("displayName", "")
                for a in (grp.get("athletes") or [])
                if a.get("starter") and a.get("athlete", {}).get("displayName")
            ]
    return inj_out, inj_gtd, starters


def _clean_inj_display(entry):
    return re.sub(r"#\d+", "", entry)


def build_causal_verdict(g, prev, spread, open_spread, nv, model_margin, edge, rating_zh, pick_text, risk_flags, inj_out, sharp_diff, ats_note=""):
    causes = []
    prev_out = set((prev or {}).get("inj_out_flat") or [])
    curr_out_flat = [f"{g['home']['zh']}:{_clean_inj_display(x)}" for x in inj_out["home"]] + [f"{g['away']['zh']}:{_clean_inj_display(x)}" for x in inj_out["away"]]
    newly_out = [x for x in curr_out_flat if x not in prev_out]
    if newly_out:
        causes.append(f"{'、'.join(newly_out[:2])} 最新缺陣")
    elif inj_out["home"] or inj_out["away"]:
        sample = ([_clean_inj_display(x) for x in inj_out["home"][:1]] or []) + ([_clean_inj_display(x) for x in inj_out["away"][:1]] or [])
        causes.append(f"傷兵名單含 {'、'.join(sample)}")

    if sharp_diff is not None and abs(sharp_diff) >= 0.5:
        dir_txt = "偏主" if sharp_diff < 0 else "偏客"
        causes.append(f"Pinnacle 較美盤{dir_txt} {abs(sharp_diff):.1f} 分")

    if ats_note:
        causes.append(ats_note)

    prev_sp = (prev or {}).get("spread")
    if prev_sp is not None and spread is not None and abs(spread - prev_sp) >= 0.25:
        delta = round(spread - prev_sp, 2)
        causes.append(f"盤口往{'客讓/主受讓' if delta > 0 else '主讓/客受讓'}移動 {abs(delta):.1f} 分")
    elif open_spread is not None and spread is not None and abs(spread - open_spread) >= 1.0:
        delta = round(spread - open_spread, 2)
        causes.append(f"較初盤累計移動 {abs(delta):.1f} 分")

    if nv and nv["vig_pct"] > 0 and not causes:
        causes.append(f"以去水等效 {nv['fair_mag_str']} 校準後")

    reason_str = "、".join(causes) if causes else "依最新戰績、休息天數與盤口重算"
    if edge is None:
        return "目前盤口或賽程資料未齊，先觀望不急著進場。"

    if rating_zh == "可碰":
        return f"因為 {reason_str}，重算後空間 {edge:+.1f} 分且容錯過關 → 建議下【{pick_text}】。"
    if rating_zh == "觀望":
        r_txt = "、".join(risk_flags) if risk_flags else "空間未達高信心門檻"
        return f"因為 {reason_str}，但觸發「{r_txt}」收緊容錯 → 偏向 {pick_text}，建議先觀望或等臨場確認。"
    return f"因為 {reason_str}，重算後僅 {abs(edge):.1f} 分屬貼盤區間 → 建議【不碰】，等更好價差。"


def evaluate_game(g, h_st, a_st, h_recent_active, a_recent_active, inj_out, inj_gtd, starters, prev, ats_stats):
    odds = g.get("odds") or {}
    spread = odds.get("spread")
    open_spread = odds.get("open_spread")
    sharp_diff = odds.get("sharp_diff")
    us_avg_spread = odds.get("us_avg_spread")
    ml_implied_spread = odds.get("ml_implied_spread")
    nv = compute_novig_spread(spread, odds.get("home_hk"), odds.get("away_hk"))

    strength = 0.0
    form_adv = 0.0
    rest_adv = 0.0
    tags = []
    if h_st and a_st:
        season_diff = h_st["avg_margin"] - a_st["avg_margin"]
        split_diff = (h_st["home_margin"] - HOME_COURT) - (a_st["road_margin"] + HOME_COURT)
        w_s = 0.85 if (h_st["home_n"] < 4 or a_st["road_n"] < 4) else 0.70
        strength = (season_diff * w_s + split_diff * (1.0 - w_s)) * 0.92
        form_adv = clamp(((h_st["l10_margin"] - h_st["avg_margin"]) - (a_st["l10_margin"] - a_st["avg_margin"])) * 0.25, -2.0, 2.0)
        h_pen = -2.0 if h_st["is_b2b"] else (0.35 if h_st["diff_days"] >= 3 else 0.0)
        a_pen = -2.6 if a_st["is_b2b"] else (0.35 if a_st["diff_days"] >= 3 else 0.0)
        rest_adv = h_pen - a_pen
        if h_st["is_b2b"] or a_st["is_b2b"]:
            tags.append("B2B")

    # 莊家思維：ATS 淨勝盤分調整（樣本縮水防過擬合）
    h_ats = ats_stats.get(g["home"]["zh"]) or {}
    a_ats = ats_stats.get(g["away"]["zh"]) or {}
    h_ats_n = h_ats.get("n", 0)
    a_ats_n = a_ats.get("n", 0)
    h_ats_adj = (h_ats.get("avg_ats_margin", 0.0) * min(1.0, h_ats_n / 8.0)) if h_ats_n >= 3 else 0.0
    a_ats_adj = (a_ats.get("avg_ats_margin", 0.0) * min(1.0, a_ats_n / 8.0)) if a_ats_n >= 3 else 0.0
    ats_adv = round(clamp((h_ats_adj - a_ats_adj) * 0.22, -1.5, 1.5), 2)
    ats_note = ""
    if abs(ats_adv) >= 0.45:
        lead_team = g["home"]["zh"] if ats_adv > 0 else g["away"]["zh"]
        ats_note = f"{lead_team}近期過盤履約佔優({ats_adv:+.1f})"

    h_gtd_n = len(inj_gtd["home"])
    a_gtd_n = len(inj_gtd["away"])
    h_inj_w, h_inj_notes = compute_injury_weight(inj_out["home"], h_recent_active)
    a_inj_w, a_inj_notes = compute_injury_weight(inj_out["away"], a_recent_active)
    inj_adv = clamp(a_inj_w - h_inj_w, -4.5, 4.5)
    model_margin = round(strength + HOME_COURT + form_adv + rest_adv + inj_adv + ats_adv, 2) if (h_st and a_st) else 0.0

    eval_home = nv["fair_home_spread"] if nv else spread
    edge = round(model_margin + eval_home, 2) if (eval_home is not None and h_st and a_st) else None
    move_diff = round(spread - open_spread, 2) if (spread is not None and open_spread is not None) else 0.0

    rating = "avoid"
    rating_zh = "不可碰"
    pick_text = "無盤口"
    risk_flags = []
    tolerance_mode = "標準容錯"
    pick_home = False
    is_fav = False
    side_type = ""
    side_key = None
    fav_side = "pk"
    disp_str = "--"

    if edge is not None and h_st and a_st:
        pick_home = edge >= 0
        pick_team = g["home"]["zh"] if pick_home else g["away"]["zh"]
        abs_edge = abs(edge)
        fav_side = nv["fair_fav"] if nv else ("home" if eval_home < -0.062 else ("away" if eval_home > 0.062 else "pk"))
        disp_str = nv["fair_mag_str"] if nv else fmt_credit(abs(eval_home))

        if fav_side == "pk":
            side_type = "平手"
            is_fav = False
            side_key = "home_pk" if pick_home else "away_pk"
            pick_text = f"{pick_team} 平手盤"
        else:
            is_fav = (pick_home and fav_side == "home") or (not pick_home and fav_side == "away")
            side_type = "讓分" if is_fav else "受讓"
            side_key = ("home_fav" if is_fav else "home_dog") if pick_home else ("away_fav" if is_fav else "away_dog")
            pick_text = f"{pick_team} {side_type}（{disp_str if is_fav else '+' + disp_str}）"

        hard_flags = []
        soft_flags = []

        if (pick_home and h_st["is_b2b"]) or (not pick_home and a_st["is_b2b"]):
            hard_flags.append("推薦側B2B")
        hk = odds.get("home_hk") if pick_home else odds.get("away_hk")
        if hk is not None and hk <= 0.85:
            hard_flags.append(f"低水{hk:.2f}")
        if abs(move_diff) >= 1.5:
            tags.append("大幅變盤")
            if (pick_home and move_diff > 0) or (not pick_home and move_diff < 0):
                hard_flags.append(f"反向變盤{abs(move_diff):.1f}")
        if sharp_diff is not None and abs(sharp_diff) >= 0.5:
            if (pick_home and sharp_diff >= 0.5) or (not pick_home and sharp_diff <= -0.5):
                soft_flags.append(f"歐美分歧{abs(sharp_diff):.1f}")
        if spread is not None and us_avg_spread is not None and spread * us_avg_spread < 0:
            hard_flags.append("歐美讓分方相反")
        if ml_implied_spread is not None and spread is not None:
            ml_gap = round(ml_implied_spread - spread, 2)
            if abs(ml_gap) >= 1.5:
                hard_flags.append(f"獨贏背離{abs(ml_gap):.1f}")
        if (h_gtd_n + a_gtd_n) >= 2:
            tags.append("傷兵GTD")
            soft_flags.append(f"GTD {h_gtd_n+a_gtd_n}人")

        # 深盤履約率分流：區分「讓深盤」與「受讓深盤」
        if eval_home is not None and abs(eval_home) >= 9.5:
            tags.append("深盤")
            pick_ats = h_ats if pick_home else a_ats
            if is_fav:
                df_n = pick_ats.get("deep_fav_n", 0)
                df_r = pick_ats.get("deep_fav_rate")
                if not (df_n >= 3 and df_r is not None and df_r >= 0.6):
                    soft_flags.append("強隊讓深盤")
            else:
                dd_n = pick_ats.get("deep_dog_n", 0)
                dd_r = pick_ats.get("deep_dog_rate")
                if dd_n >= 3 and dd_r is not None and dd_r < 0.35:
                    soft_flags.append("弱隊深盤易崩")

        risk_flags = hard_flags + soft_flags
        if risk_flags or abs(move_diff) >= 1.0:
            tolerance_mode = "收緊容錯（須≥3.0分且無風險）"

        if abs_edge < 1.5:
            rating, rating_zh = "avoid", "不可碰"
        elif abs_edge >= 3.0 and not hard_flags and (not soft_flags or abs_edge >= 6.0):
            rating, rating_zh = "playable", "可碰"
        else:
            rating, rating_zh = "wait", "觀望"

    verdict = build_causal_verdict(
        g, prev, spread, open_spread, nv, model_margin, edge,
        rating_zh, pick_text, risk_flags, inj_out, sharp_diff, ats_note
    )
    fair_txt = (
        f"{g['home']['zh'] if nv['fair_fav']=='home' else g['away']['zh']} 讓 {nv['fair_mag_str']}"
        if (nv and nv["fair_fav"] != "pk")
        else ("平手" if nv else "--")
    )
    inj_out_flat = [f"{g['home']['zh']}:{_clean_inj_display(x)}" for x in inj_out["home"]] + [f"{g['away']['zh']}:{_clean_inj_display(x)}" for x in inj_out["away"]]
    factors = [
        {
            "label": "動態傷兵權重",
            "valText": f"{g['home']['zh']}-{h_inj_w:.2f} / {g['away']['zh']}-{a_inj_w:.2f}",
            "impact": round(inj_adv, 2),
            "note": " / ".join((h_inj_notes + a_inj_notes)[:4]) or "無近戰先發缺陣加權",
        },
        {
            "label": "ATS 過盤履約",
            "valText": f"{g['home']['zh']}({h_ats.get('avg_ats_margin', 0):+.1f}) / {g['away']['zh']}({a_ats.get('avg_ats_margin', 0):+.1f})",
            "impact": ats_adv,
            "note": ats_note or f"樣本 主{h_ats_n}場 / 客{a_ats_n}場",
        },
    ]
    sig_str = f"{spread}|{round(model_margin,1)}|{rating}|{pick_text}|{','.join(inj_out_flat)}|{','.join(starters['home']+starters['away'])}"
    return {
        "sig": sig_str,
        "is_pregame": True,
        "spread": spread,
        "eval_home": eval_home,
        "fav_side": fav_side,
        "disp_str": disp_str,
        "nv": nv,
        "open_spread": open_spread,
        "move_diff": move_diff,
        "fair_txt": fair_txt,
        "model_margin": model_margin,
        "edge": edge,
        "rating": rating,
        "rating_zh": rating_zh,
        "side_key": side_key,
        "side_type": side_type,
        "is_fav": is_fav,
        "pick_home": pick_home,
        "pick_text": pick_text,
        "tags": tags,
        "risk_flags": risk_flags,
        "tolerance_mode": tolerance_mode,
        "verdict": verdict,
        "inj_out_flat": inj_out_flat,
        "factors": factors,
    }


def compute_next_sleep(games, now_tw):
    next_sec = 900
    for g in games:
        if g["state"] == "in":
            return 50
        if g["state"] == "pre":
            mins_to_start = (g["start_dt_tw"] - now_tw).total_seconds() / 60.0
            if -5 <= mins_to_start <= 40:
                return 50
            if 40 < mins_to_start <= 90:
                next_sec = min(next_sec, 180)
            elif 90 < mins_to_start <= 360:
                next_sec = min(next_sec, 600)
            elif mins_to_start > 360:
                next_sec = min(next_sec, 1800)
    return max(45, next_sec)


def run_cycle(st):
    now_tw = datetime.now(TW_TZ)
    now_ts = time.time()
    now_short = now_tw.strftime("%m/%d %H:%M")
    games, espn_stats = get_scoreboard_games(now_tw)

    if not games and espn_stats["err"] > 0:
        print(
            f"[保護略過] ESPN 賽程抓取失敗（成功 {espn_stats['ok']}／失敗 {espn_stats['err']}），"
            "本輪不覆蓋 latest_games.json 與 backtest_log.json，600 秒後重試。"
        )
        return 600

    has_any_pregame = any(g["state"] == "pre" for g in games)
    has_soon_pregame = any(
        g["state"] == "pre" and -10 <= (g["start_dt_tw"] - now_tw).total_seconds() / 60.0 <= 180
        for g in games
    )
    maybe_fetch_odds_api(st, now_ts, has_any_pregame, has_soon_pregame)

    bt_map = load_backtest_log()
    ats_stats = build_team_ats_stats(bt_map)
    team_cache = {}
    summary_cache = {}
    export_games = []
    any_verdict_change = False

    for g in games:
        gid = g["id"]
        prev = st["snapshots"].get(gid)
        mins_to_start = (g["start_dt_tw"] - now_tw).total_seconds() / 60.0

        # 開打後凍結賽前判讀，避免誤吃滾球盤產生假空間
        if g["state"] in ("in", "post") and prev and prev.get("is_pregame"):
            curr = dict(prev)
            odds = g.get("odds") or {}
            changed = False
        else:
            merge_odds_api_into_game(g, st.get("odds_cache") or {})
            need_summary = g["state"] in ("in", "post") or (-10 <= mins_to_start <= 360)
            h_st, h_recent = compute_team_basic(g["home"]["id"], g["et_date_key"], team_cache)
            a_st, a_recent = compute_team_basic(g["away"]["id"], g["et_date_key"], team_cache)
            inj_out, inj_gtd, starters = (
                fetch_summary_info(gid, g["home"]["id"], g["away"]["id"], summary_cache)
                if need_summary
                else ({"home": [], "away": []}, {"home": [], "away": []}, {"home": [], "away": []})
            )
            h_recent_active = fetch_recent_active_players(h_recent, g["home"]["id"], summary_cache) if (need_summary and inj_out["home"]) else {}
            a_recent_active = fetch_recent_active_players(a_recent, g["away"]["id"], summary_cache) if (need_summary and inj_out["away"]) else {}

            curr = evaluate_game(g, h_st, a_st, h_recent_active, a_recent_active, inj_out, inj_gtd, starters, prev, ats_stats)
            odds = g.get("odds") or {}
            changed = (prev is None) or (prev.get("sig") != curr["sig"])

        if g["state"] == "pre" and curr["side_key"] and curr["eval_home"] is not None:
            old_bt = bt_map.get(gid) or {}
            if not old_bt.get("settled"):
                nv = curr["nv"] or {}
                first_sp = old_bt.get("firstSpread") if old_bt.get("firstSpread") is not None else curr["disp_str"]
                first_eff = parse_num(old_bt.get("firstEffHome"))
                if first_eff is None:
                    first_eff = curr["eval_home"]
                closing_sp = curr["disp_str"]
                closing_eff = curr["eval_home"]
                clv_home = round(closing_eff - first_eff, 3)
                clv_for_pick = round(clv_home if curr["pick_home"] else -clv_home, 3)
                bt_map[gid] = {
                    "modelVer": "v3_ats_dyn",
                    "gameId": gid,
                    "dateKey": g["tw_date_key"],
                    "dateMs": g["date_ms"],
                    "twTime": g["tw_time"],
                    "awayZh": g["away"]["zh"],
                    "homeZh": g["home"]["zh"],
                    "lineSource": f"{odds.get('provider') or 'ESPN'}信用換算",
                    "favSide": curr["fav_side"],
                    "spreadStr": curr["disp_str"],
                    "spreadEffHome": curr["eval_home"],
                    "firstSpread": first_sp,
                    "firstEffHome": first_eff,
                    "closingSpread": closing_sp,
                    "closingEffHome": closing_eff,
                    "clvHome": clv_home,
                    "clvForPick": clv_for_pick,
                    "fairSpreadDisplay": nv.get("fair_mag_str"),
                    "fairEffHome": nv.get("fair_home_spread"),
                    "vigPct": nv.get("vig_pct"),
                    "spreadHk": CREDIT_SPREAD_HK,
                    "spreadHkDefaulted": False,
                    "rating": curr["rating"],
                    "ratingZh": curr["rating_zh"],
                    "sideKey": curr["side_key"],
                    "sideType": curr["side_type"],
                    "isFavPick": curr["is_fav"],
                    "pickIsHome": curr["pick_home"],
                    "pickText": curr["pick_text"],
                    "modelMargin": curr["model_margin"],
                    "edge": curr["edge"],
                    "tags": curr["tags"],
                    "warnings": curr["risk_flags"],
                    "factors": curr["factors"],
                    "summaryText": curr["verdict"],
                    "lockedAt": now_short,
                    "firstLockedAt": old_bt.get("firstLockedAt") or now_short,
                    "firstPickText": old_bt.get("firstPickText") or curr["pick_text"],
                    "manualLock": False,
                    "settled": False,
                    "homeScore": None,
                    "awayScore": None,
                    "resultCode": None,
                    "resultLabel": "待開打",
                    "profit": None,
                }

        done_key = f"done_{gid}"
        if g["state"] == "post" and not st["last_alerts"].get(done_key):
            st["last_alerts"][done_key] = now_ts
            send_telegram(
                f"[完賽結算] {g['away']['zh']} {g['away']['score']} @ {g['home']['zh']} {g['home']['score']}\n"
                f"賽前最終結論：{curr['verdict']}"
            )

        alert_key = f"upd_{gid}"
        last_sent = st["last_alerts"].get(alert_key, 0.0)
        if changed:
            any_verdict_change = True

        # 僅在賽前(pre)發送變盤與評級推播，避免滾球干擾
        if g["state"] == "pre" and changed and mins_to_start <= 360 and (now_ts - last_sent >= 180):
            st["last_alerts"][alert_key] = now_ts
            send_telegram(
                f"[{curr['rating_zh']}] {g['away']['zh']} @ {g['home']['zh']}（{g['tw_time']}）\n"
                f"{curr['verdict']}\n"
                f"盤口基準：{odds.get('provider') or 'ESPN'}｜等效 {curr['fair_txt']}｜容錯：{curr['tolerance_mode']}"
            )

        st["snapshots"][gid] = curr
        export_games.append({
            "id": gid,
            "league": "NBA",
            "tw_date_key": g["tw_date_key"],
            "tw_time": g["tw_time"],
            "state": g["state"],
            "home_zh": g["home"]["zh"],
            "away_zh": g["away"]["zh"],
            "home_score": g["home"]["score"],
            "away_score": g["away"]["score"],
            "odds_provider": odds.get("provider"),
            "home_spread": curr.get("spread") if g["state"] in ("in", "post") else odds.get("spread"),
            "open_home_spread": curr.get("open_spread") if g["state"] in ("in", "post") else odds.get("open_spread"),
            "total": odds.get("total"),
            "home_spread_odds": odds.get("home_hk"),
            "away_spread_odds": odds.get("away_hk"),
            "us_avg_spread": odds.get("us_avg_spread"),
            "sharp_diff": odds.get("sharp_diff"),
            "ml_home_prob": odds.get("ml_home_prob"),
            "ml_implied_spread": odds.get("ml_implied_spread"),
            "auto_verdict": curr["verdict"],
            "auto_rating_zh": curr["rating_zh"],
            "auto_pick_text": curr["pick_text"],
            "auto_tolerance": curr["tolerance_mode"],
            "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        })

    settled_cnt = settle_pending_backtest(bt_map, games, now_tw)
    save_backtest_log(bt_map, now_tw, st, now_ts, force_push=(settled_cnt > 0))

    payload = {
        "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "api_credits_remaining": st.get("api_credits_remaining"),
        "games": export_games,
    }
    sync_games_to_repo(payload, st, now_ts, force=any_verdict_change)
    save_state(st)
    return compute_next_sleep(games, now_tw)


def main():
    print(f"啟動 NBA 終極升級版（模式：{RUN_MODE}｜開打凍結 + ATS過盤履約 + 實時球員權重 + CLV回測）...")
    st = load_state()
    if RUN_MODE == "daemon":
        while True:
            try:
                sleep_sec = run_cycle(st)
                print(f"[常駐休眠] 本輪完成，{sleep_sec} 秒後進入下一輪。")
                time.sleep(sleep_sec)
            except Exception as exc:
                print(f"[常駐迴圈例外] {exc}，60 秒後重試。")
                time.sleep(60)
    else:
        try:
            run_cycle(st)
            print("單次更新完成，準備提交 JSON。")
        except Exception as exc:
            print(f"[執行例外] {exc}")
            raise


if __name__ == "__main__":
    main()
