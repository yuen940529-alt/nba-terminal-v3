import base64
import json
import math
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import requests

MODEL_VERSION = "v4_lean_quant"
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
    print(f"[ESPN Client] 使用 requests（含瀏覽器標頭）：{_exc}")

HOME_COURT_BASE = 2.4
SPREAD_SIGMA = 11.5
INV_PHI0 = 2.506628
CREDIT_SPREAD_HK = 0.95
THREE_PT_LEAGUE_AVG = 0.365
LEAGUE_3PA_PROXY = 36.5
SRS_REFRESH_SEC = 6 * 3600

# 美國各隊所在標準時區（用於跨時區飛行疲勞標記，12月冬季標準時間）
TEAM_TZ_OFFSET = {
    "ATL": -5, "BOS": -5, "BKN": -5, "CHA": -5, "CLE": -5, "DET": -5, "IND": -5,
    "MIA": -5, "NYK": -5, "ORL": -5, "PHI": -5, "TOR": -5, "WAS": -5,
    "CHI": -6, "DAL": -6, "HOU": -6, "MEM": -6, "MIL": -6, "MIN": -6,
    "NOP": -6, "OKC": -6, "SAS": -6,
    "DEN": -7, "PHX": -7, "UTA": -7,
    "GSW": -8, "LAC": -8, "LAL": -8, "POR": -8, "SAC": -8,
}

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

STATE_PATH = os.getenv("DAEMON_STATE_PATH", "data/monitor_state.json")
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


def _parse_made_att(v):
    s = str(v or "").strip()
    if "-" not in s:
        return None, None
    parts = s.split("-", 1)
    m = parse_num(parts[0])
    a = parse_num(parts[1])
    if m is None or a is None:
        return None, None
    return float(m), float(a)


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


def parse_iso_age_min(iso_str):
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        now_utc = datetime.now(timezone.utc)
        return round(max(0.0, (now_utc - dt).total_seconds() / 60.0), 1)
    except Exception:
        return None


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


def eval_shadow_pick(home_score, away_score, eff_home, pick_is_home, hk=CREDIT_SPREAD_HK):
    if eff_home is None:
        return None
    if eff_home < -0.062:
        fav_side = "home"
    elif eff_home > 0.062:
        fav_side = "away"
    else:
        fav_side = "pk"
    is_fav = (pick_is_home and fav_side == "home") or ((not pick_is_home) and fav_side == "away")
    return eval_credit_spread_py(home_score, away_score, fav_side, abs(eff_home), is_fav, pick_is_home, hk)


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
        safe_err = re.sub(r"(/bot)[^/\s'\"]+", r"\1***", str(exc))
        safe_err = safe_err.replace(TG_TOKEN, "***") if TG_TOKEN else safe_err
        print(f"[TG 錯誤] {safe_err}")
        return False


def _default_state():
    return {
        "model_version": MODEL_VERSION,
        "snapshots": {},
        "pin_timeline": {},
        "srs_cache": {"updated_ts": 0.0, "teams": {}},
        "box_team_cache": {},
        "last_alerts": {},
        "last_odds_fetch": 0.0,
        "last_odds_ok_tw": None,
        "odds_cache": {},
        "last_gh_push": 0.0,
        "last_bt_push": 0.0,
        "last_state_push": 0.0,
        "api_credits_remaining": None,
    }


def _ensure_state_keys(data):
    base = _default_state()
    if not isinstance(data, dict):
        return base
    for k, v in base.items():
        if k not in data or (isinstance(v, dict) and not isinstance(data[k], dict)):
            data[k] = v
    return data


def _gh_read_json(repo_path):
    if not GH_TOKEN or not GH_REPO:
        return None, False
    api_url = f"https://api.github.com/repos/{GH_REPO}/contents/{repo_path}"
    headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github.raw"}
    r = requests.get(f"{api_url}?ref={GH_BRANCH}", headers=headers, timeout=15)
    if r.status_code == 404:
        return None, True
    r.raise_for_status()
    if not r.text.strip():
        return None, True
    return r.json(), True


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                return _ensure_state_keys(json.load(f))
        except Exception as exc:
            print(f"[讀取狀態檔警告] {exc}")
    if GH_TOKEN and GH_REPO:
        try:
            data, _ = _gh_read_json("data/monitor_state.json")
            if isinstance(data, dict):
                print("[狀態繼承] 已從 GitHub 載入 data/monitor_state.json")
                return _ensure_state_keys(data)
        except Exception as exc:
            print(f"[狀態繼承略過] {exc}")
    return _default_state()


def prune_state(st, now_ts):
    # 僅保留近期資料，避免 monitor_state.json 越養越大
    cutoff_ms = int((now_ts - 7 * 86400) * 1000)

    tl = st.get("pin_timeline") or {}
    keep_tl = {}
    for gid, entry in tl.items():
        last_ts = (entry.get("closing") or {}).get("ts") or (entry.get("first") or {}).get("ts") or 0
        if last_ts * 1000 >= cutoff_ms:
            keep_tl[gid] = entry
    if len(keep_tl) > 120:
        keep_keys = sorted(
            keep_tl.keys(),
            key=lambda k: (keep_tl[k].get("closing") or {}).get("ts") or 0,
            reverse=True,
        )[:120]
        keep_tl = {k: keep_tl[k] for k in keep_keys}
    st["pin_timeline"] = keep_tl

    snaps = st.get("snapshots") or {}
    if len(snaps) > 120:
        keep_sn = sorted(
            snaps.keys(),
            key=lambda k: (snaps[k] or {}).get("saved_ts") or 0,
            reverse=True,
        )[:120]
        st["snapshots"] = {k: snaps[k] for k in keep_sn}

    box_c = st.get("box_team_cache") or {}
    if len(box_c) > 320:
        keep_bx = sorted(
            box_c.keys(),
            key=lambda k: (box_c[k] or {}).get("cached_ts") or 0,
            reverse=True,
        )[:320]
        st["box_team_cache"] = {k: box_c[k] for k in keep_bx}

    alerts = st.get("last_alerts") or {}
    if len(alerts) > 250:
        keep_al = sorted(alerts.keys(), key=lambda k: alerts.get(k) or 0, reverse=True)[:250]
        st["last_alerts"] = {k: alerts[k] for k in keep_al}


def push_json_to_github(repo_path, payload, commit_msg, retries=3):
    if not GH_TOKEN or not GH_REPO:
        return False
    api_url = f"https://api.github.com/repos/{GH_REPO}/contents/{repo_path}"
    headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    content_b64 = base64.b64encode(
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    ).decode("ascii")

    for attempt in range(retries):
        try:
            sha = None
            get_r = requests.get(f"{api_url}?ref={GH_BRANCH}", headers=headers, timeout=12)
            if get_r.ok:
                sha = get_r.json().get("sha")
            elif get_r.status_code != 404:
                print(f"[GitHub 讀取失敗 {repo_path}] HTTP {get_r.status_code}: {get_r.text[:140]}")
                return False

            body = {"message": commit_msg, "content": content_b64, "branch": GH_BRANCH}
            if sha:
                body["sha"] = sha
            put_r = requests.put(api_url, headers=headers, json=body, timeout=18)
            if put_r.ok:
                return True
            if put_r.status_code in (409, 422) and attempt < retries - 1:
                print(f"[GitHub 衝突重試 {repo_path}] HTTP {put_r.status_code}，第 {attempt + 1} 次重抓 SHA")
                time.sleep(1.5 * (attempt + 1))
                continue
            print(f"[GitHub 同步失敗 {repo_path}] HTTP {put_r.status_code}: {put_r.text[:140]}")
            return False
        except Exception as exc:
            if attempt < retries - 1:
                time.sleep(1.2 * (attempt + 1))
                continue
            print(f"[GitHub 同步錯誤 {repo_path}] {exc}")
            return False
    return False


def save_state(st, now_ts, force_push=False):
    prune_state(st, now_ts)
    try:
        parent = os.path.dirname(STATE_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[狀態存檔錯誤] {exc}")

    if GH_TOKEN and GH_REPO and (force_push or RUN_MODE == "once" or (now_ts - st.get("last_state_push", 0.0) >= 600)):
        if push_json_to_github("data/monitor_state.json", st, "chore: auto sync NBA state"):
            st["last_state_push"] = now_ts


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
        try:
            data, _ = _gh_read_json("data/backtest_log.json")
            if data is None:
                print("[回測初始化] GitHub 尚無舊 backtest_log.json，從空白紀錄開始。")
                return records_map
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
    """計算各隊近期 ATS 淨勝盤分與深盤履約統計（v4 僅供影子紀錄、明細觀察與分桶驗證，不直接硬加進主模型）"""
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
        ats_home = actual_margin + eff_home
        ats_away = -ats_home
        is_deep = abs(eff_home) >= 7.5

        if h_zh:
            team_games.setdefault(h_zh, []).append({
                "ats_margin": ats_home, "covered": ats_home > 0.05,
                "push": abs(ats_home) <= 0.05, "is_deep": is_deep, "is_fav": eff_home < -0.05,
            })
        if a_zh:
            team_games.setdefault(a_zh, []).append({
                "ats_margin": ats_away, "covered": ats_away > 0.05,
                "push": abs(ats_away) <= 0.05, "is_deep": is_deep, "is_fav": eff_home > 0.05,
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


def _summarize_bucket(rows):
    n = len(rows)
    if not n:
        return {"n": 0, "w": 0, "l": 0, "p": 0, "winRate": None, "profitCredit": 0.0, "roiCredit": None, "profitReal": 0.0, "roiReal": None, "avgClvFirst": None}
    w = sum(1 for r in rows if r.get("resultCode") in ("W", "HW"))
    l = sum(1 for r in rows if r.get("resultCode") in ("L", "HL"))
    p = sum(1 for r in rows if r.get("resultCode") == "P")
    decided = w + l
    prof_c = round(sum(float(r.get("profit") or 0.0) for r in rows), 3)
    prof_r = round(sum(float(r.get("profitRealHk") if r.get("profitRealHk") is not None else (r.get("profit") or 0.0)) for r in rows), 3)
    clvs = [float(r["clvFromFirst"]) for r in rows if parse_num(r.get("clvFromFirst")) is not None]
    return {
        "n": n,
        "w": w,
        "l": l,
        "p": p,
        "winRate": round(w / decided, 4) if decided else None,
        "profitCredit": prof_c,
        "roiCredit": round(prof_c / n, 4),
        "profitReal": prof_r,
        "roiReal": round(prof_r / n, 4),
        "avgClvFirst": round(sum(clvs) / len(clvs), 3) if clvs else None,
    }


def build_bucket_summary(bt_map):
    settled = [r for r in bt_map.values() if r.get("settled")]
    by_rating = {k: [] for k in ("playable", "wait", "avoid")}
    by_edge = {k: [] for k in ("<1.5", "1.5-2.2", "2.2-3.5", "3.5-4.8", ">4.8")}
    by_spread = {k: [] for k in ("normal", "mid_deep", "deep_fav", "deep_dog")}

    shadow_keys = (
        "rawMargin",
        "srsMargin",
        "srsNo3ptMargin",
        "srsHalf3ptMargin",
        "srs3ptMargin",
        "v3StyleMargin",
        "withDualHcaMargin",
        "withFatigueMargin",
        "withAtsMargin",
    )
    shadow_rows = {k: [] for k in shadow_keys}

    for r in settled:
        rk = r.get("rating")
        if rk in by_rating:
            by_rating[rk].append(r)

        eb = r.get("edgeBucket")
        if not eb:
            ae = abs(parse_num(r.get("edge")) or 0.0)
            if ae < 1.5:
                eb = "<1.5"
            elif ae < 2.2:
                eb = "1.5-2.2"
            elif ae < 3.5:
                eb = "2.2-3.5"
            elif ae <= 4.8:
                eb = "3.5-4.8"
            else:
                eb = ">4.8"
        if eb in by_edge:
            by_edge[eb].append(r)

        eff_h = parse_num(r.get("spreadEffHome"))
        mag = abs(eff_h) if eff_h is not None else 0.0
        if mag < 7.5:
            sk = "normal"
        elif mag < 9.5:
            sk = "mid_deep"
        else:
            sk = "deep_fav" if r.get("isFavPick") else "deep_dog"
        by_spread[sk].append(r)

        # 影子模型回測（比較 |影子預期差 + 盤口| 落在 2.2~4.8 時的假設戰績）
        sm = r.get("shadowModels") or {}
        h_sc, a_sc = r.get("homeScore"), r.get("awayScore")
        if eff_h is not None and h_sc is not None and a_sc is not None:
            for k in shadow_keys:
                m_val = parse_num(sm.get(k))
                if m_val is None:
                    continue
                sh_edge = m_val + eff_home_or(eff_h)
                if 2.2 <= abs(sh_edge) <= 4.8:
                    pick_h = sh_edge >= 0
                    ev = eval_shadow_pick(h_sc, a_sc, eff_h, pick_h, CREDIT_SPREAD_HK)
                    if ev:
                        shadow_rows[k].append({
                            "resultCode": ev["code"],
                            "profit": ev["profit"],
                            "profitRealHk": ev["profit"],
                        })

    return {
        "overall": _summarize_bucket(settled),
        "byRating": {k: _summarize_bucket(v) for k, v in by_rating.items()},
        "byEdgeBucket": {k: _summarize_bucket(v) for k, v in by_edge.items()},
        "bySpreadBucket": {k: _summarize_bucket(v) for k, v in by_spread.items()},
        "shadowCompare": {k: _summarize_bucket(v) for k, v in shadow_rows.items()},
    }


def eff_home_or(val):
    return float(val)


def save_backtest_log(records_map, bucket_summary, now_tw, st, now_ts, force_push=False):
    if _BT_SEED_FAILED:
        print("[跳過寫入回測] 尚未成功從 GitHub 繼承舊紀錄，本輪略過以防覆蓋。")
        return
    records = sorted(records_map.values(), key=lambda x: x.get("dateMs") or 0, reverse=True)[:400]
    payload = {
        "model_version": MODEL_VERSION,
        "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "bucket_summary": bucket_summary,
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

    if GH_TOKEN and GH_REPO and (force_push or RUN_MODE == "once" or (now_ts - st.get("last_bt_push", 0.0) >= 1200)):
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

    if not GH_TOKEN or not GH_REPO:
        return
    if not force and RUN_MODE != "once" and (now_ts - st.get("last_gh_push", 0.0) < 300):
        return
    if push_json_to_github("data/latest_games.json", payload, "chore: auto sync NBA v4 verdict"):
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


def refresh_league_srs_if_needed(st, now_ts, target_et_key, team_sched_cache):
    """每 6 小時快取一次全聯盟 30 隊賽程並求解 SRS 對手強度（避免每次排程打 30 次 API）"""
    srs_cache = st.get("srs_cache") or {}
    if srs_cache.get("teams") and (now_ts - float(srs_cache.get("updated_ts") or 0.0) < SRS_REFRESH_SEC):
        return srs_cache["teams"]

    try:
        t_data = fetch_json(f"{ESPN_BASE}/teams")
        teams_raw = (
            ((t_data.get("sports") or [{}])[0].get("leagues") or [{}])[0].get("teams") or []
        )
        team_ids = [
            str((item.get("team") or {}).get("id") or "").strip()
            for item in teams_raw
            if (item.get("team") or {}).get("id")
        ]
        if len(team_ids) < 20:
            raise ValueError(f"取得隊伍數量異常：{len(team_ids)}")

        records = {}
        raw_margins = {}
        for tid in team_ids:
            try:
                if tid not in team_sched_cache:
                    s_data = fetch_json(f"{ESPN_BASE}/teams/{tid}/schedule?seasontype=2")
                    team_sched_cache[tid] = s_data.get("events") or []
                evs = team_sched_cache[tid]
                gs = []
                raw_m = []
                for ev in evs:
                    comp = (ev.get("competitions") or [{}])[0]
                    st_type = (comp.get("status") or {}).get("type") or {}
                    if st_type.get("state") != "post" and not st_type.get("completed"):
                        continue
                    dt_et = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET_TZ)
                    if target_et_key and dt_et.strftime("%Y-%m-%d") >= target_et_key:
                        continue
                    comps = comp.get("competitors") or []
                    me = next((c for c in comps if str((c.get("team") or {}).get("id")) == tid), None)
                    opp = next((c for c in comps if str((c.get("team") or {}).get("id")) != tid), None)
                    if not me or not opp:
                        continue
                    pf = parse_num(me.get("score", {}).get("value") if isinstance(me.get("score"), dict) else me.get("score"))
                    pa = parse_num(opp.get("score", {}).get("value") if isinstance(opp.get("score"), dict) else opp.get("score"))
                    opp_id = str((opp.get("team") or {}).get("id") or "")
                    if pf is None or pa is None or not opp_id:
                        continue
                    diff = clamp(pf - pa, -25.0, 25.0)
                    is_home = me.get("homeAway") == "home"
                    # 扣除預設主場優勢後再解 SRS，避免開季主客場失衡扭曲強度
                    neutral_diff = diff - (HOME_COURT_BASE if is_home else -HOME_COURT_BASE)
                    gs.append((opp_id, neutral_diff))
                    raw_m.append(diff)
                records[tid] = gs
                raw_margins[tid] = (sum(raw_m) / len(raw_m)) if raw_m else 0.0
            except Exception as exc:
                print(f"[SRS 賽程略過 {tid}] {exc}")

        srs = {tid: 0.0 for tid in records}
        for _ in range(30):
            next_srs = {}
            for tid, gs in records.items():
                if not gs:
                    next_srs[tid] = 0.0
                    continue
                avg_m = sum(m for _, m in gs) / len(gs)
                avg_opp = sum(srs.get(oid, 0.0) for oid, _ in gs) / len(gs)
                target = avg_m + avg_opp
                next_srs[tid] = srs[tid] * 0.5 + target * 0.5
            mean_s = sum(next_srs.values()) / max(1, len(next_srs))
            srs = {tid: val - mean_s for tid, val in next_srs.items()}

        teams_out = {}
        for tid, gs in records.items():
            n = len(gs)
            shrunk_srs = srs.get(tid, 0.0) * (n / (n + 2.5)) if n else 0.0
            teams_out[tid] = {
                "n": n,
                "srs": round(shrunk_srs, 3),
                "sos": round(sum(srs.get(oid, 0.0) for oid, _ in gs) / n, 3) if n else 0.0,
                "raw_margin": round(raw_margins.get(tid, 0.0), 3),
            }

        st["srs_cache"] = {"updated_ts": now_ts, "teams": teams_out}
        print(f"[SRS 更新完成] 已計算 {len(teams_out)} 隊對手強度校正。")
        return teams_out
    except Exception as exc:
        print(f"[SRS 更新失敗，沿用舊快取] {exc}")
        return srs_cache.get("teams") or {}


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
    ps = odds_obj.get("pointSpread") or {}
    h_ps = ps.get("home") or {}
    open_sp = parse_num((h_ps.get("open") or {}).get("line") or odds_obj.get("openSpread"))
    close_sp = parse_num((h_ps.get("close") or {}).get("line"))
    spread = close_sp if close_sp is not None else home_spread
    total = parse_num(odds_obj.get("overUnder"))
    home_hk = american_to_hk((odds_obj.get("homeTeamOdds") or {}).get("spreadOdds"))
    away_hk = american_to_hk((odds_obj.get("awayTeamOdds") or {}).get("spreadOdds"))
    return {
        "provider": (odds_obj.get("provider") or {}).get("name") or "ESPN",
        "has_pinnacle": False,
        "spread": spread,
        "open_spread": open_sp if open_sp is not None else spread,
        "total": total,
        "home_hk": home_hk,
        "away_hk": away_hk,
        "us_avg_spread": None,
        "sharp_diff": None,
        "ml_home_prob": None,
        "ml_implied_spread": None,
        "last_update": None,
        "pin_age_min": None,
    }


def extract_bookmaker_spread(bm, ht, at):
    sp_mkt = next((m for m in (bm.get("markets") or []) if m.get("key") == "spreads"), None)
    if not sp_mkt:
        return None, None, None, None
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
    upd = sp_mkt.get("last_update") or bm.get("last_update")
    return spread, home_hk, away_hk, upd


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
    h_ab, a_ab = norm_abbr(g["home"]["abbr"]), norm_abbr(g["away"]["abbr"])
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
        pin_bm = bms.get("pinnacle")
        chosen = pin_bm or bms.get("draftkings") or bms.get("fanduel") or bms.get("betmgm")
        if not chosen:
            continue

        target_ht, target_at = (at, ht) if swapped_match else (ht, at)
        base_odds = g.get("odds") or {}
        spread, home_hk, away_hk, last_upd = extract_bookmaker_spread(chosen, target_ht, target_at)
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
                us_sp, _, _, _ = extract_bookmaker_spread(bms[us_key], target_ht, target_at)
                if us_sp is not None:
                    us_spreads.append(us_sp)

        us_avg_spread = round(sum(us_spreads) / len(us_spreads), 2) if us_spreads else None
        sharp_diff = None
        if pin_bm and spread is not None and us_avg_spread is not None:
            sharp_diff = round(spread - us_avg_spread, 2)

        open_sp = base_odds.get("open_spread")
        g["odds"] = {
            "provider": chosen.get("title") or chosen.get("key") or "OddsAPI",
            "has_pinnacle": bool(pin_bm),
            "spread": spread,
            "open_spread": open_sp if open_sp is not None else spread,
            "total": total,
            "home_hk": home_hk,
            "away_hk": away_hk,
            "us_avg_spread": us_avg_spread,
            "sharp_diff": sharp_diff,
            "ml_home_prob": ml_home_prob,
            "ml_implied_spread": ml_implied_spread,
            "last_update": last_upd,
            "pin_age_min": parse_iso_age_min(last_upd) if pin_bm else None,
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


def update_pin_timeline(st, gid, g, nv, odds, now_ts, now_tw, mins_to_start):
    """記錄 Pinnacle／基準盤口三個時點快照並偵測 Steam 短期急拉"""
    tl = st["pin_timeline"].get(gid) or {"first": None, "t60": None, "closing": None, "history": []}
    eff_home = nv["fair_home_spread"] if nv else odds.get("spread")
    if eff_home is None:
        return tl, None, False

    snap = {
        "ts": round(now_ts, 1),
        "tsTw": now_tw.strftime("%m/%d %H:%M"),
        "effHome": round(float(eff_home), 3),
        "spreadRaw": odds.get("spread"),
        "spreadStr": nv["fair_mag_str"] if nv else fmt_credit(abs(eff_home)),
        "homeHk": odds.get("home_hk"),
        "awayHk": odds.get("away_hk"),
        "vigPct": nv["vig_pct"] if nv else None,
        "provider": odds.get("provider") or "ESPN",
        "isPin": bool(odds.get("has_pinnacle")),
    }

    if g["state"] == "pre":
        # 首見盤（若原本存的是 ESPN，之後首次出現 Pinnacle 就升級錨定為 Pinnacle 首見盤）
        if tl.get("first") is None or (not tl["first"].get("isPin") and snap["isPin"]):
            tl["first"] = snap
        # 賽前 90 分鐘內抓一次 t60 參考點（鎖定在 20~90 分鐘）
        if tl.get("t60") is None and 20 <= mins_to_start <= 90:
            tl["t60"] = snap
        elif tl.get("t60") and (not tl["t60"].get("isPin") and snap["isPin"]) and mins_to_start <= 90:
            tl["t60"] = snap
        # 收盤前持續刷新，開打即凍結
        tl["closing"] = snap

        hist = tl.get("history") or []
        if not hist or abs(hist[-1][1] - snap["effHome"]) >= 0.1 or (now_ts - hist[-1][0]) >= 600:
            hist.append([round(now_ts, 1), snap["effHome"]])
        tl["history"] = hist[-12:]
        st["pin_timeline"][gid] = tl

    pin_move = None
    if tl.get("first") is not None and tl.get("closing") is not None:
        pin_move = round(tl["closing"]["effHome"] - tl["first"]["effHome"], 2)

    steam = False
    if g["state"] == "pre":
        for h_ts, h_eff in (tl.get("history") or []):
            dt_s = now_ts - h_ts
            if 120 <= dt_s <= 2100 and abs(snap["effHome"] - h_eff) >= 1.0:
                steam = True
                break
    return tl, pin_move, steam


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
            h_abbr = (home_c.get("team") or {}).get("abbreviation", "")
            a_abbr = (away_c.get("team") or {}).get("abbreviation", "")
            odds = parse_espn_odds((comp.get("odds") or [None])[0], h_abbr, a_abbr)
            st_type = (ev.get("status") or {}).get("type") or {}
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
                    "id": str((home_c.get("team") or {}).get("id", "")),
                    "abbr": h_abbr,
                    "zh": TEAM_ZH.get(h_abbr.upper(), h_abbr),
                    "score": parse_num(home_c.get("score")) or 0,
                },
                "away": {
                    "id": str((away_c.get("team") or {}).get("id", "")),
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
    if today_games and any(g["state"] in ("pre", "in") for g in today_games):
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
    pending_dates = {
        rec["dateKey"]
        for rec in bt_map.values()
        if not rec.get("settled") and rec.get("gameId") not in post_scores and rec.get("dateKey")
    }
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
        hk_credit = parse_num(rec.get("spreadHk")) or CREDIT_SPREAD_HK
        hk_real = parse_num(rec.get("realJuiceHk")) or hk_credit
        ev_c = eval_credit_spread_py(
            h_sc, a_sc, rec.get("favSide") or "home", abs(eff_home),
            bool(rec.get("isFavPick")), bool(rec.get("pickIsHome")), hk_credit,
        )
        ev_r = eval_credit_spread_py(
            h_sc, a_sc, rec.get("favSide") or "home", abs(eff_home),
            bool(rec.get("isFavPick")), bool(rec.get("pickIsHome")), hk_real,
        )
        rec["settled"] = True
        rec["homeScore"] = int(h_sc)
        rec["awayScore"] = int(a_sc)
        rec["resultCode"] = ev_c["code"]
        rec["resultLabel"] = ev_c["label"]
        rec["profit"] = ev_c["profit"]
        rec["profitRealHk"] = ev_r["profit"]
        settled_cnt += 1

    if settled_cnt:
        print(f"[雲端回測結算] 本次自動結算 {settled_cnt} 場完賽紀錄。")
    return settled_cnt


def maybe_fetch_odds_api(st, now_ts, now_tw, has_any_pregame, has_soon_pregame):
    """集中點數在開打前 90 分鐘內抓取；離賽遠時配合晚上 10 分鐘排程每 500 秒更新"""
    if not ODDS_API_KEY:
        return True, "no_key"
    if not has_any_pregame:
        print("[Odds API] 目前無未開打賽事，跳過抓取以節省點數。")
        return True, "skipped_no_pregame"

    cache_empty = not bool(st.get("odds_cache"))
    interval = 240 if has_soon_pregame else 500
    if (not cache_empty) and (now_ts - st.get("last_odds_fetch", 0.0) < interval):
        return True, "cached"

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
        if not resp.ok:
            safe_msg = f"HTTP_{resp.status_code}"
            print(f"[Odds API 失敗] {safe_msg}")
            return False, safe_msg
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
        st["last_odds_ok_tw"] = now_tw.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(items, list):
            st["odds_cache"] = {it.get("id", ""): it for it in items if it.get("id")}
        return True, "fetched"
    except Exception as exc:
        safe_err = re.sub(r"(apiKey=)[^&\s'\"]+", r"\1***", str(exc), flags=re.IGNORECASE)
        safe_err = safe_err.replace(ODDS_API_KEY, "***") if ODDS_API_KEY else safe_err
        print(f"[Odds API 失敗] {safe_err}")
        return False, safe_err[:100]


def compute_team_basic(team_id, team_abbr, target_et_key, today_home_abbr, team_sched_cache, srs_teams):
    if not team_id:
        return None, []
    if team_id not in team_sched_cache:
        try:
            data = fetch_json(f"{ESPN_BASE}/teams/{team_id}/schedule?seasontype=2")
            team_sched_cache[team_id] = data.get("events") or []
        except Exception as exc:
            print(f"[ESPN Schedule 失敗 {team_id}] {exc}")
            team_sched_cache[team_id] = []
    events = team_sched_cache[team_id]
    completed = []
    for ev in events:
        comp = (ev.get("competitions") or [{}])[0]
        st_type = (comp.get("status") or {}).get("type") or {}
        if st_type.get("state") != "post" and not st_type.get("completed"):
            continue
        dt_et = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET_TZ)
        et_key = dt_et.strftime("%Y-%m-%d")
        if target_et_key and et_key >= target_et_key:
            continue
        comps = comp.get("competitors") or []
        me = next((c for c in comps if str((c.get("team") or {}).get("id")) == str(team_id)), None)
        opp = next((c for c in comps if str((c.get("team") or {}).get("id")) != str(team_id)), None)
        if not me or not opp:
            continue
        pf = parse_num(me.get("score", {}).get("value") if isinstance(me.get("score"), dict) else me.get("score"))
        pa = parse_num(opp.get("score", {}).get("value") if isinstance(opp.get("score"), dict) else opp.get("score"))
        if pf is None or pa is None:
            continue
        completed.append({
            "id": str(ev.get("id") or ""),
            "et_date": et_key,
            "is_home": me.get("homeAway") == "home",
            "opp_abbr": norm_abbr((opp.get("team") or {}).get("abbreviation", "")),
            "pf": pf,
            "pa": pa,
        })
    completed.sort(key=lambda x: x["et_date"])
    if not completed:
        return None, []

    n = len(completed)
    avg_margin = sum(clamp(x["pf"] - x["pa"], -25.0, 25.0) for x in completed) / n
    home_gs = [x for x in completed if x["is_home"]]
    road_gs = [x for x in completed if not x["is_home"]]
    home_margin = (sum(clamp(x["pf"] - x["pa"], -25.0, 25.0) for x in home_gs) / len(home_gs)) if home_gs else avg_margin
    road_margin = (sum(clamp(x["pf"] - x["pa"], -25.0, 25.0) for x in road_gs) / len(road_gs)) if road_gs else avg_margin
    l10 = completed[-10:]
    l10_margin = sum(clamp(x["pf"] - x["pa"], -25.0, 25.0) for x in l10) / len(l10)

    curr_et = datetime.strptime(target_et_key, "%Y-%m-%d").date()
    last_et = datetime.strptime(completed[-1]["et_date"], "%Y-%m-%d").date()
    diff_days = (curr_et - last_et).days

    # 疲勞與賽程護欄計算
    in_last_4d = sum(1 for x in completed if 1 <= (curr_et - datetime.strptime(x["et_date"], "%Y-%m-%d").date()).days <= 3)
    in_last_6d = sum(1 for x in completed if 1 <= (curr_et - datetime.strptime(x["et_date"], "%Y-%m-%d").date()).days <= 5)
    is_3in4 = in_last_4d >= 2
    is_4in6 = in_last_6d >= 3

    prior_road = 0
    for x in reversed(completed):
        if not x["is_home"]:
            prior_road += 1
        else:
            break
    is_today_home = norm_abbr(team_abbr) == norm_abbr(today_home_abbr)
    road_streak = 0 if is_today_home else (prior_road + 1)

    prev_venue_abbr = norm_abbr(team_abbr) if completed[-1]["is_home"] else completed[-1]["opp_abbr"]
    tz_prev = TEAM_TZ_OFFSET.get(prev_venue_abbr)
    tz_now = TEAM_TZ_OFFSET.get(norm_abbr(today_home_abbr))
    tz_shift = abs(tz_now - tz_prev) if (tz_prev is not None and tz_now is not None) else 0

    srs_info = srs_teams.get(str(team_id)) or {}
    return {
        "n": n,
        "avg_margin": avg_margin,
        "home_margin": home_margin,
        "road_margin": road_margin,
        "l10_margin": l10_margin,
        "home_n": len(home_gs),
        "road_n": len(road_gs),
        "srs": srs_info.get("srs"),
        "sos": srs_info.get("sos"),
        "is_b2b": diff_days == 1,
        "diff_days": diff_days,
        "is_3in4": is_3in4,
        "is_4in6": is_4in6,
        "road_streak": road_streak,
        "tz_shift": tz_shift if diff_days <= 2 else 0,
    }, completed[-5:]


def _extract_team_box_stats(summary_data, team_id):
    teams_blk = (summary_data.get("boxscore") or {}).get("teams") or []
    if len(teams_blk) < 2:
        return None
    me_blk = next((b for b in teams_blk if str((b.get("team") or {}).get("id")) == str(team_id)), None)
    opp_blk = next((b for b in teams_blk if str((b.get("team") or {}).get("id")) != str(team_id)), None)
    if not me_blk or not opp_blk:
        return None

    def _stats_dict(blk):
        out = {}
        for item in blk.get("statistics") or []:
            nm = str(item.get("name") or "")
            if nm:
                out[nm] = item.get("displayValue")
        return out

    me_s = _stats_dict(me_blk)
    opp_s = _stats_dict(opp_blk)

    me_fgm, me_fga = _parse_made_att(me_s.get("fieldGoalsMade-fieldGoalsAttempted"))
    me_3pm, me_3pa = _parse_made_att(me_s.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
    me_ftm, me_fta = _parse_made_att(me_s.get("freeThrowsMade-freeThrowsAttempted"))
    me_oreb = parse_num(me_s.get("offensiveRebounds")) or 0.0
    me_tov = parse_num(me_s.get("turnovers") or me_s.get("totalTurnovers")) or 0.0

    opp_fgm, opp_fga = _parse_made_att(opp_s.get("fieldGoalsMade-fieldGoalsAttempted"))
    opp_3pm, opp_3pa = _parse_made_att(opp_s.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
    opp_ftm, opp_fta = _parse_made_att(opp_s.get("freeThrowsMade-freeThrowsAttempted"))
    opp_oreb = parse_num(opp_s.get("offensiveRebounds")) or 0.0
    opp_tov = parse_num(opp_s.get("turnovers") or opp_s.get("totalTurnovers")) or 0.0

    if None in (me_fgm, me_fga, me_3pm, me_3pa, opp_fgm, opp_fga, opp_3pm, opp_3pa):
        return None

    me_fta = me_fta or 0.0
    me_ftm = me_ftm or 0.0
    opp_fta = opp_fta or 0.0
    opp_ftm = opp_ftm or 0.0
    poss_me = me_fga - me_oreb + me_tov + 0.44 * me_fta
    poss_opp = opp_fga - opp_oreb + opp_tov + 0.44 * opp_fta
    poss = (poss_me + poss_opp) / 2.0
    if poss < 70:
        return None

    my_pts = (me_fgm - me_3pm) * 2.0 + me_3pm * 3.0 + me_ftm
    opp_pts = (opp_fgm - opp_3pm) * 2.0 + opp_3pm * 3.0 + opp_ftm
    return {
        "poss": round(poss, 2),
        "my_pts": my_pts,
        "opp_pts": opp_pts,
        "my_3pm": me_3pm,
        "my_3pa": me_3pa,
        "opp_3pm": opp_3pm,
        "opp_3pa": opp_3pa,
    }


def fetch_recent_team_eff(recent_games, team_id, summary_cache, st, now_ts, max_new_fetches=2):
    """估算球隊近戰節奏、淨效率值與三分球手氣回歸值（善用快取減少請求）"""
    box_cache = st["box_team_cache"]
    samples = []
    new_fetches = 0
    for item in reversed(recent_games[-5:]):
        eid = item.get("id")
        if not eid:
            continue
        ck = f"{eid}:{team_id}"
        if ck in box_cache:
            samples.append(box_cache[ck])
            continue
        data = summary_cache.get(eid)
        if data is None:
            if new_fetches >= max_new_fetches:
                continue
            try:
                data = fetch_json(f"{ESPN_BASE}/summary?event={eid}")
                summary_cache[eid] = data
                new_fetches += 1
            except Exception:
                summary_cache[eid] = {}
                continue
        parsed = _extract_team_box_stats(data, team_id)
        if parsed:
            parsed["cached_ts"] = round(now_ts, 1)
            box_cache[ck] = parsed
            samples.append(parsed)

    if len(samples) < 3:
        return None

    tot_poss = sum(x["poss"] for x in samples)
    tot_my_pts = sum(x["my_pts"] for x in samples)
    tot_opp_pts = sum(x["opp_pts"] for x in samples)
    tot_my_3pm = sum(x["my_3pm"] for x in samples)
    tot_my_3pa = sum(x["my_3pa"] for x in samples)
    tot_opp_3pm = sum(x["opp_3pm"] for x in samples)
    tot_opp_3pa = sum(x["opp_3pa"] for x in samples)
    if tot_poss <= 0 or tot_my_3pa < 40 or tot_opp_3pa < 40:
        return None

    my_3pt_pct = tot_my_3pm / tot_my_3pa
    opp_3pt_pct = tot_opp_3pm / tot_opp_3pa
    # 投得太準往聯盟均值拉回（防短期手感虛高），被對手投太準則略為回補
    my_excess = my_3pt_pct - THREE_PT_LEAGUE_AVG
    opp_excess = opp_3pt_pct - THREE_PT_LEAGUE_AVG
    three_pt_adj = clamp((opp_excess * 0.55 - my_excess * 0.40) * 3.0 * LEAGUE_3PA_PROXY, -2.5, 2.5)
    return {
        "games": len(samples),
        "pace": round(tot_poss / len(samples), 1),
        "net_rtg": round(((tot_my_pts - tot_opp_pts) / tot_poss) * 100.0, 2),
        "my_3pt_pct": round(my_3pt_pct, 3),
        "opp_3pt_pct": round(opp_3pt_pct, 3),
        "three_pt_adj": round(three_pt_adj, 2),
    }


def _norm_name(name):
    raw = str(name or "").strip()
    ascii_txt = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"\b(jr\.?|sr\.?|ii|iii|iv|v)\b", "", ascii_txt.lower())
    cleaned = re.sub(r"[^a-z0-9\s-]", " ", cleaned)
    normed = " ".join(cleaned.split())
    return NAME_ALIAS.get(normed, normed)


def fetch_recent_active_players(recent_games, team_id, summary_cache):
    """統計近 5 場實際出賽（用於區分長期缺陣與突發新傷兵，拿掉 +/- 雜訊）"""
    active = {}
    for item in recent_games[-5:]:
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
            if str((blk.get("team") or {}).get("id", "")) != str(team_id):
                continue
            grp = (blk.get("statistics") or [None])[0]
            if not grp:
                continue
            labels = [str(x).upper() for x in (grp.get("labels") or [])]
            min_i = labels.index("MIN") if "MIN" in labels else -1
            pts_i = labels.index("PTS") if "PTS" in labels else -1
            for ath in grp.get("athletes") or []:
                ath_obj = ath.get("athlete") or {}
                aid = str(ath_obj.get("id") or "").strip()
                name = ath_obj.get("displayName", "")
                key = _norm_name(name)
                stats = ath.get("stats") or []
                mins_val = parse_minutes(stats[min_i] if 0 <= min_i < len(stats) else "0")
                pts_val = parse_num(stats[pts_i] if 0 <= pts_i < len(stats) else 0) or 0.0
                if mins_val <= 0.5:
                    continue
                is_starter = bool(ath.get("starter"))
                for k in ({key} | ({f"id:{aid}"} if aid else set())):
                    if not k:
                        continue
                    cur = active.get(k, {"games": 0, "starter_games": 0, "pts_sum": 0.0, "min_sum": 0.0, "starter": False})
                    cur["games"] += 1
                    if is_starter:
                        cur["starter_games"] += 1
                    cur["pts_sum"] += pts_val
                    cur["min_sum"] += mins_val
                    cur["starter"] = cur["starter"] or is_starter
                    active[k] = cur
    return active


def _split_inj_entry(entry):
    raw_part = entry.split("(")[0].strip()
    if "#" in raw_part:
        nm, aid = raw_part.rsplit("#", 1)
        return nm.strip(), aid.strip()
    return raw_part, ""


def compute_injury_weight(side_inj_out, recent_active_map):
    """抗噪傷兵加權：長期缺陣(近5場全休)不重複扣分；突發缺陣才依上場時間與得分計權"""
    total = 0.0
    notes = []
    new_cnt = 0
    lt_cnt = 0
    for entry in side_inj_out:
        name, aid = _split_inj_entry(entry)
        key = _norm_name(name)
        base_w = STAR_TIER_WEIGHT.get(key, 0.35)
        act = (recent_active_map.get(f"id:{aid}") if aid else None) or recent_active_map.get(key)
        if not act or act["games"] == 0:
            lt_cnt += 1
            continue
        avg_pts = act["pts_sum"] / act["games"]
        avg_min = act["min_sum"] / act["games"]
        starter_ratio = act["starter_games"] / act["games"]
        is_core_starter = starter_ratio >= 0.6 or (act["starter"] and avg_min >= 26)
        perf_w = (avg_min / 34.0) * 1.15 + (avg_pts / 24.0) * 1.20
        if is_core_starter:
            perf_w = max(perf_w, 1.15)
        if act["games"] == 1:
            dyn_w = clamp(perf_w * 0.45, 0.15, 1.0)
        else:
            recency = 1.0 if act["games"] >= 3 else 0.72
            dyn_w = clamp(max(base_w * 0.85 if act["games"] >= 3 else 0.0, perf_w * recency), 0.30, 3.6)
        total += dyn_w
        new_cnt += 1
        role_tag = "主力" if is_core_starter else "輪替"
        notes.append(f"{name}({role_tag}-{dyn_w:.1f}|近{act['games']}場)")
    return round(clamp(total, 0.0, 5.2), 2), notes, new_cnt, lt_cnt


def detect_core_gtd(side_inj_gtd, recent_active_map):
    """修復單一球星/主力 GTD 盲點：只要 1 位核心存疑就獨立觸發警示"""
    core_list = []
    for entry in side_inj_gtd:
        name, aid = _split_inj_entry(entry)
        key = _norm_name(name)
        act = (recent_active_map.get(f"id:{aid}") if aid else None) or recent_active_map.get(key)
        is_star = STAR_TIER_WEIGHT.get(key, 0.0) >= 2.0
        is_core_act = False
        if act and act["games"] >= 1:
            avg_min = act["min_sum"] / act["games"]
            avg_pts = act["pts_sum"] / act["games"]
            starter_ratio = act["starter_games"] / act["games"]
            is_core_act = (avg_min >= 26) or (avg_pts >= 15) or (starter_ratio >= 0.6)
        if is_star or is_core_act:
            core_list.append(name)
    return core_list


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
        tid = str((blk.get("team") or {}).get("id", ""))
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
                inj_gtd[side].append(f"{tag_name}({status})")

    for blk in (data.get("boxscore") or {}).get("players") or []:
        tid = str((blk.get("team") or {}).get("id", ""))
        side = "home" if tid == str(home_id) else ("away" if tid == str(away_id) else None)
        if not side:
            continue
        grp = (blk.get("statistics") or [None])[0]
        if grp:
            starters[side] = [
                (a.get("athlete") or {}).get("displayName", "")
                for a in (grp.get("athletes") or [])
                if a.get("starter") and (a.get("athlete") or {}).get("displayName")
            ]
    return inj_out, inj_gtd, starters


def _clean_inj_display(entry):
    return re.sub(r"#\d+", "", entry)


def build_causal_verdict(g, prev, spread, pin_move, nv, edge, rating_zh, pick_text, risk_flags, inj_out, sharp_diff, eff_note, steam, starter_notes=None):
    causes = []
    prev_out = set((prev or {}).get("inj_out_flat") or [])
    curr_out_flat = (
        [f"{g['home']['zh']}:{_clean_inj_display(x)}" for x in inj_out["home"]]
        + [f"{g['away']['zh']}:{_clean_inj_display(x)}" for x in inj_out["away"]]
    )
    newly_out = [x for x in curr_out_flat if x not in prev_out]
    if newly_out:
        causes.append(f"{'、'.join(newly_out[:2])} 新列缺陣")
    if starter_notes:
        causes.append("、".join(starter_notes[:2]))
    if eff_note:
        causes.append(eff_note)
    if sharp_diff is not None and abs(sharp_diff) >= 0.5:
        causes.append(f"Pinnacle 較美盤{'偏主' if sharp_diff < 0 else '偏客'} {abs(sharp_diff):.1f} 分")
    if steam:
        causes.append("偵測短期資金急拉(Steam)")
    if pin_move is not None and abs(pin_move) >= 0.75:
        causes.append(f"較首見基準移動 {abs(pin_move):.1f} 分")

    if not causes and nv and nv["vig_pct"] > 0:
        causes.append(f"對照去水等效 {nv['fair_mag_str']}")
    reason_str = "、".join(causes) if causes else "依 SRS 對手強度、休息與去水基準重算"

    if edge is None:
        return "目前盤口或賽程資料未齊，先觀望不急著進場。"
    if rating_zh == "可碰":
        return f"因為 {reason_str}，重算後空間 {edge:+.1f} 分且護欄全過 → 建議留意【{pick_text}】。"
    if rating_zh == "觀望":
        r_txt = "、".join(risk_flags) if risk_flags else "空間未達甜蜜區(2.2~4.8)"
        return f"因為 {reason_str}，但觸發「{r_txt}」 → 偏向 {pick_text}，建議先觀望或查臨場新聞。"
    return f"因為 {reason_str}，重算後僅 {abs(edge):.1f} 分屬貼盤區間 → 建議【不碰】，等更好價差。"


def evaluate_game(g, h_st, a_st, h_eff, a_eff, h_recent_active, a_recent_active, inj_out, inj_gtd, starters, prev, ats_stats, pin_tl, pin_move, steam):
    odds = g.get("odds") or {}
    spread = odds.get("spread")
    open_spread = odds.get("open_spread")
    sharp_diff = odds.get("sharp_diff")
    us_avg_spread = odds.get("us_avg_spread")
    ml_implied_spread = odds.get("ml_implied_spread")
    nv = compute_novig_spread(spread, odds.get("home_hk"), odds.get("away_hk"))

    # 1. 基準原始分差 vs SRS 對手強度分差
    raw_margin = 0.0
    srs_base = 0.0
    dyn_hca = HOME_COURT_BASE
    dual_hca = HOME_COURT_BASE
    dual_hca_delta = 0.0
    rest_b2b_adv = 0.0
    extra_fatigue_shadow = 0.0
    three_pt_adv = 0.0
    eff_note = ""
    tags = []
    fatigue_flags = []

    if h_st and a_st:
        season_diff = h_st["avg_margin"] - a_st["avg_margin"]
        split_diff = (h_st["home_margin"] - HOME_COURT_BASE) - (a_st["road_margin"] + HOME_COURT_BASE)
        w_s = 0.85 if (h_st["home_n"] < 4 or a_st["road_n"] < 4) else 0.70
        raw_strength = (season_diff * w_s + split_diff * (1.0 - w_s)) * 0.90
        raw_form = clamp(((h_st["l10_margin"] - h_st["avg_margin"]) - (a_st["l10_margin"] - a_st["avg_margin"])) * 0.20, -1.5, 1.5)

        h_pen = -1.6 if h_st["is_b2b"] else (0.25 if h_st["diff_days"] >= 3 else 0.0)
        a_pen = -2.1 if a_st["is_b2b"] else (0.25 if a_st["diff_days"] >= 3 else 0.0)
        rest_b2b_adv = round(h_pen - a_pen, 2)
        if h_st["is_b2b"] or a_st["is_b2b"]:
            tags.append("B2B")

        raw_margin = round(raw_strength + HOME_COURT_BASE + raw_form + rest_b2b_adv, 2)

        # 動態主場（主用維持僅看主隊、小樣本縮水回 2.4、上限 1.6~3.4）
        if h_st["home_n"] >= 5 and h_st["road_n"] >= 5:
            raw_hca = (h_st["home_margin"] - h_st["road_margin"]) / 2.0
            w_h = min(0.30, min(h_st["home_n"], h_st["road_n"]) / 25.0)
            dyn_hca = round(clamp(HOME_COURT_BASE * (1.0 - w_h) + raw_hca * w_h, 1.6, 3.4), 2)

        # 雙邊動態主場（影子欄位驗證用，同時納入客隊的主客場落差）
        dual_hca = dyn_hca
        h_min_n = min(h_st["home_n"], h_st["road_n"])
        a_min_n = min(a_st["home_n"], a_st["road_n"])
        h_raw_hca = ((h_st["home_margin"] - h_st["road_margin"]) / 2.0) if h_min_n >= 5 else HOME_COURT_BASE
        a_raw_hca = ((a_st["home_margin"] - a_st["road_margin"]) / 2.0) if a_min_n >= 5 else HOME_COURT_BASE
        valid_ns = [x for x in (h_min_n, a_min_n) if x >= 5]
        if valid_ns:
            avg_raw_hca = (h_raw_hca + a_raw_hca) / 2.0
            w_dual = min(0.30, min(valid_ns) / 25.0)
            dual_hca = round(clamp(HOME_COURT_BASE * (1.0 - w_dual) + avg_raw_hca * w_dual, 1.2, 3.8), 2)
            dual_hca_delta = round(dual_hca - dyn_hca, 2)

        # SRS 主核心（若暫缺則退回原始強度）
        if h_st.get("srs") is not None and a_st.get("srs") is not None:
            srs_base = round((h_st["srs"] - a_st["srs"]) * 0.96, 2)
        else:
            srs_base = round(raw_strength, 2)

        # 三分球回歸校正（防短期暴走/打鐵虛胖）
        if h_eff and a_eff:
            three_pt_adv = round(clamp(h_eff["three_pt_adj"] - a_eff["three_pt_adj"], -2.2, 2.2), 2)
            if abs(three_pt_adv) >= 0.6:
                eff_note = f"三分回歸修正({three_pt_adv:+.1f})"

        # 額外賽程疲勞僅記帳於影子欄位 + 當護欄警示（不硬加進主分差）
        h_ex, a_ex = 0.0, 0.0
        if h_st["is_3in4"]:
            h_ex -= 0.75
            fatigue_flags.append(f"{g['home']['zh']}4天3戰")
        if a_st["is_3in4"]:
            a_ex -= 0.75
            fatigue_flags.append(f"{g['away']['zh']}4天3戰")
        if h_st["is_4in6"]:
            h_ex -= 0.5
            fatigue_flags.append(f"{g['home']['zh']}6天4戰")
        if a_st["is_4in6"]:
            a_ex -= 0.5
            fatigue_flags.append(f"{g['away']['zh']}6天4戰")
        if a_st["road_streak"] >= 3:
            a_ex -= 0.6
            fatigue_flags.append(f"{g['away']['zh']}連客第{a_st['road_streak']}戰")
        if h_st["tz_shift"] >= 2:
            h_ex -= 0.45
            fatigue_flags.append(f"{g['home']['zh']}跨時區")
        if a_st["tz_shift"] >= 2:
            a_ex -= 0.45
            fatigue_flags.append(f"{g['away']['zh']}跨時區")
        extra_fatigue_shadow = round(h_ex - a_ex, 2)

    # 2. ATS 影子欄位（僅觀察記錄，已移出主模型硬加權防止追高殺低）
    h_ats = ats_stats.get(g["home"]["zh"]) or {}
    a_ats = ats_stats.get(g["away"]["zh"]) or {}
    h_ats_n, a_ats_n = h_ats.get("n", 0), a_ats.get("n", 0)
    h_ats_adj = (h_ats.get("avg_ats_margin", 0.0) * min(1.0, h_ats_n / 10.0)) if h_ats_n >= 5 else 0.0
    a_ats_adj = (a_ats.get("avg_ats_margin", 0.0) * min(1.0, a_ats_n / 10.0)) if a_ats_n >= 5 else 0.0
    ats_shadow_adv = round(clamp((h_ats_adj - a_ats_adj) * 0.18, -1.2, 1.2), 2)
    deep_ats_stats = {
        "home_deep_fav_n": h_ats.get("deep_fav_n", 0),
        "home_deep_fav_rate": h_ats.get("deep_fav_rate"),
        "home_deep_dog_n": h_ats.get("deep_dog_n", 0),
        "home_deep_dog_rate": h_ats.get("deep_dog_rate"),
        "away_deep_fav_n": a_ats.get("deep_fav_n", 0),
        "away_deep_fav_rate": a_ats.get("deep_fav_rate"),
        "away_deep_dog_n": a_ats.get("deep_dog_n", 0),
        "away_deep_dog_rate": a_ats.get("deep_dog_rate"),
    }

    # 3. 抗噪傷兵加權 + 單一主力 GTD 偵測
    h_inj_w, h_inj_notes, h_new_n, h_lt_n = compute_injury_weight(inj_out["home"], h_recent_active)
    a_inj_w, a_inj_notes, a_new_n, a_lt_n = compute_injury_weight(inj_out["away"], a_recent_active)
    inj_adv = round(clamp(a_inj_w - h_inj_w, -4.5, 4.5), 2)

    h_core_gtd = detect_core_gtd(inj_gtd["home"], h_recent_active)
    a_core_gtd = detect_core_gtd(inj_gtd["away"], a_recent_active)
    core_gtd_all = [f"{g['home']['zh']}:{n}" for n in h_core_gtd] + [f"{g['away']['zh']}:{n}" for n in a_core_gtd]

    # 4. 先發名單追蹤與臨時換人偵測
    starters_obj = starters or {"home": [], "away": []}
    h_starters = sorted({s.strip() for s in (starters_obj.get("home") or []) if s and s.strip()})
    a_starters = sorted({s.strip() for s in (starters_obj.get("away") or []) if s and s.strip()})
    prev_is_pre = bool(prev and prev.get("is_pregame"))
    prev_h_st = sorted({s.strip() for s in ((prev or {}).get("starters_home") or []) if s and s.strip()})
    prev_a_st = sorted({s.strip() for s in ((prev or {}).get("starters_away") or []) if s and s.strip()})
    starter_notes = []
    starter_swapped = False
    if prev_is_pre:
        if not prev_h_st and h_starters:
            starter_notes.append(f"{g['home']['zh']}先發已公布")
        elif prev_h_st and h_starters and set(prev_h_st) != set(h_starters):
            added_h = [x for x in h_starters if x not in prev_h_st]
            rem_h = [x for x in prev_h_st if x not in h_starters]
            starter_notes.append(f"{g['home']['zh']}先發異動({'/'.join(added_h[:2]) or '調整'}替{'/'.join(rem_h[:2]) or '原'})")
            starter_swapped = True
        if not prev_a_st and a_starters:
            starter_notes.append(f"{g['away']['zh']}先發已公布")
        elif prev_a_st and a_starters and set(prev_a_st) != set(a_starters):
            added_a = [x for x in a_starters if x not in prev_a_st]
            rem_a = [x for x in prev_a_st if x not in a_starters]
            starter_notes.append(f"{g['away']['zh']}先發異動({'/'.join(added_a[:2]) or '調整'}替{'/'.join(rem_a[:2]) or '原'})")
            starter_swapped = True
    if starter_swapped:
        tags.append("先發異動")
    elif h_starters and a_starters:
        tags.append("先發已出")

    # 主推薦模型分差（精實版：SRS + 動態主場 + 三分回歸 + B2B + 突發傷兵）
    srs_only_margin = round(srs_base + dyn_hca + rest_b2b_adv, 2) if (h_st and a_st) else 0.0
    srs_no_3pt_margin = round(srs_base + dyn_hca + rest_b2b_adv + inj_adv, 2) if (h_st and a_st) else 0.0
    half_three_pt_adv = round(clamp(three_pt_adv * 0.5, -1.0, 1.0), 2)
    srs_half_3pt_margin = round(srs_no_3pt_margin + half_three_pt_adv, 2) if (h_st and a_st) else 0.0
    model_margin = round(srs_base + dyn_hca + three_pt_adv + rest_b2b_adv + inj_adv, 2) if (h_st and a_st) else 0.0
    v3_inj_adv = round(clamp((len(inj_out["away"]) - len(inj_out["home"])) * 0.40, -1.6, 1.6), 2)
    v3_style_margin = round(raw_margin + v3_inj_adv, 2) if (h_st and a_st) else 0.0
    shadow_models = {
        "rawMargin": raw_margin,
        "srsMargin": srs_only_margin,
        "srsNo3ptMargin": srs_no_3pt_margin,
        "srsHalf3ptMargin": srs_half_3pt_margin,
        "srs3ptMargin": model_margin,
        "v3StyleMargin": v3_style_margin,
        "withDualHcaMargin": round(model_margin + dual_hca_delta, 2),
        "withFatigueMargin": round(model_margin + extra_fatigue_shadow, 2),
        "withAtsMargin": round(model_margin + ats_shadow_adv, 2),
    }

    eval_home = nv["fair_home_spread"] if nv else spread
    edge = round(model_margin + eval_home, 2) if (eval_home is not None and h_st and a_st) else None
    move_diff = pin_move if pin_move is not None else (
        round(spread - open_spread, 2) if (spread is not None and open_spread is not None) else 0.0
    )

    rating = "avoid"
    rating_zh = "不可碰"
    pick_text = "無盤口"
    risk_flags = []
    tolerance_mode = "甜蜜區 2.2~4.8 且無護欄警報"
    pick_home = False
    is_fav = False
    side_type = ""
    side_key = None
    fav_side = "pk"
    disp_str = "--"
    edge_bucket = "<1.5"
    real_juice_hk = CREDIT_SPREAD_HK

    if edge is not None and h_st and a_st:
        pick_home = edge >= 0
        pick_team = g["home"]["zh"] if pick_home else g["away"]["zh"]
        abs_edge = abs(edge)
        if abs_edge < 1.5:
            edge_bucket = "<1.5"
        elif abs_edge < 2.2:
            edge_bucket = "1.5-2.2"
        elif abs_edge < 3.5:
            edge_bucket = "2.2-3.5"
        elif abs_edge <= 4.8:
            edge_bucket = "3.5-4.8"
        else:
            edge_bucket = ">4.8"

        fav_side = nv["fair_fav"] if nv else ("home" if eval_home < -0.062 else ("away" if eval_home > 0.062 else "pk"))
        disp_str = nv["fair_mag_str"] if nv else fmt_credit(abs(eval_home))
        real_juice_hk = (odds.get("home_hk") if pick_home else odds.get("away_hk")) or CREDIT_SPREAD_HK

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

        if abs(move_diff) >= 6.0:
            tags.append("劇烈跳盤6+")
            if is_fav:
                hard_flags.append("跳盤≥6勿追讓分")
        elif abs(move_diff) >= 1.5:
            tags.append("大幅變盤")
            if (pick_home and move_diff > 0) or (not pick_home and move_diff < 0):
                hard_flags.append(f"逆向變盤{abs(move_diff):.1f}")

        if steam:
            tags.append("Steam訊號")
        if odds.get("pin_age_min") is not None and odds["pin_age_min"] >= 30:
            soft_flags.append(f"盤口更新較舊({int(odds['pin_age_min'])}分)")
        if sharp_diff is not None and abs(sharp_diff) >= 0.5:
            if (pick_home and sharp_diff >= 0.5) or (not pick_home and sharp_diff <= -0.5):
                soft_flags.append(f"歐美分歧{abs(sharp_diff):.1f}")
            else:
                tags.append("美盤較甜")
        if spread is not None and us_avg_spread is not None and spread * us_avg_spread < 0:
            hard_flags.append("歐美讓分方相反")
        if ml_implied_spread is not None and spread is not None and abs(ml_implied_spread - spread) >= 1.5:
            hard_flags.append(f"獨贏背離{abs(ml_implied_spread - spread):.1f}")

        # 單一核心 GTD 直接警示
        if core_gtd_all:
            tags.append("主力GTD")
            soft_flags.append(f"主力GTD({len(core_gtd_all)})")
        elif (len(inj_gtd["home"]) + len(inj_gtd["away"])) >= 2:
            tags.append("輪替GTD")

        # 推薦側若處於 4天3戰 / 6天4戰 / 連客>=3，亮軟警示
        pick_st = h_st if pick_home else a_st
        if pick_st["is_3in4"]:
            soft_flags.append("推薦側4天3戰")
        elif pick_st["is_4in6"]:
            soft_flags.append("推薦側6天4戰")
        if pick_st["road_streak"] >= 3:
            soft_flags.append(f"推薦側連客{pick_st['road_streak']}")

        if eval_home is not None and abs(eval_home) >= 9.5:
            tags.append("深盤")
            if is_fav:
                soft_flags.append("深盤防垃圾時間")

        # 核心防「假聰明」護欄：模型跟莊家差超過 4.8 分多半是有未知內幕，先降為觀望提醒查新聞
        if abs_edge > 4.8:
            tags.append("異常偏差")
            soft_flags.append("異常偏差(先查新聞)")

        risk_flags = hard_flags + soft_flags
        if risk_flags:
            tolerance_mode = "觸發護欄・降級觀望"

        if abs_edge < 1.5:
            rating, rating_zh = "avoid", "不可碰"
        elif 2.2 <= abs_edge <= 4.8 and not hard_flags and not soft_flags:
            rating, rating_zh = "playable", "可碰"
        else:
            rating, rating_zh = "wait", "觀望"

    verdict = build_causal_verdict(
        g, prev, spread, pin_move, nv, edge, rating_zh, pick_text,
        risk_flags, inj_out, sharp_diff, eff_note, steam, starter_notes=starter_notes,
    )
    fair_txt = (
        f"{g['home']['zh'] if nv['fair_fav']=='home' else g['away']['zh']} 讓 {nv['fair_mag_str']}"
        if (nv and nv["fair_fav"] != "pk")
        else ("平手" if nv else "--")
    )
    inj_out_flat = (
        [f"{g['home']['zh']}:{_clean_inj_display(x)}" for x in inj_out["home"]]
        + [f"{g['away']['zh']}:{_clean_inj_display(x)}" for x in inj_out["away"]]
    )

    if h_st and a_st and h_st.get("sos") is not None:
        srs_note = f"主SOS {h_st.get('sos', 0):+.1f} / 客SOS {a_st.get('sos', 0):+.1f}｜雙邊主場{dual_hca:.1f}"
    elif h_st and a_st:
        srs_note = f"使用基礎淨勝分｜雙邊主場{dual_hca:.1f}"
    else:
        srs_note = "使用基礎淨勝分"

    three_pt_note = (
        f"主投{h_eff['my_3pt_pct']*100:.1f}%(被投{h_eff['opp_3pt_pct']*100:.1f}%) / "
        f"客投{a_eff['my_3pt_pct']*100:.1f}%(被投{a_eff['opp_3pt_pct']*100:.1f}%)"
        if (h_eff and a_eff) else "樣本收集累積中"
    )

    if h_eff and a_eff:
        pace_val_txt = f"節奏 主{h_eff['pace']:.1f}/客{a_eff['pace']:.1f}"
        pace_note_txt = f"淨效率 主{h_eff['net_rtg']:+.1f}/客{a_eff['net_rtg']:+.1f}（近{h_eff['games']}/{a_eff['games']}場・未加權）"
    elif h_eff or a_eff:
        h_p = f"{h_eff['pace']:.1f}" if h_eff else "--"
        a_p = f"{a_eff['pace']:.1f}" if a_eff else "--"
        h_n = f"{h_eff['net_rtg']:+.1f}" if h_eff else "--"
        a_n = f"{a_eff['net_rtg']:+.1f}" if a_eff else "--"
        pace_val_txt = f"節奏 主{h_p}/客{a_p}"
        pace_note_txt = f"淨效率 主{h_n}/客{a_n}（需各隊滿3場近期數據）"
    else:
        pace_val_txt = "樣本收集累積中"
        pace_note_txt = "僅輔助觀察（需各隊滿3場近期數據）"

    ats_note_parts = [f"僅影子記帳 主{h_ats_n}場/客{a_ats_n}場"]
    if eval_home is not None and abs(eval_home) >= 7.5:
        if eval_home < 0:
            h_df_n, h_df_r = h_ats.get("deep_fav_n", 0), h_ats.get("deep_fav_rate")
            a_dd_n, a_dd_r = a_ats.get("deep_dog_n", 0), a_ats.get("deep_dog_rate")
            if h_df_n > 0 and h_df_r is not None:
                ats_note_parts.append(f"主深讓{h_df_r*100:.0f}%({h_df_n}場)")
            if a_dd_n > 0 and a_dd_r is not None:
                ats_note_parts.append(f"客深受{a_dd_r*100:.0f}%({a_dd_n}場)")
        else:
            a_df_n, a_df_r = a_ats.get("deep_fav_n", 0), a_ats.get("deep_fav_rate")
            h_dd_n, h_dd_r = h_ats.get("deep_dog_n", 0), h_ats.get("deep_dog_rate")
            if a_df_n > 0 and a_df_r is not None:
                ats_note_parts.append(f"客深讓{a_df_r*100:.0f}%({a_df_n}場)")
            if h_dd_n > 0 and h_dd_r is not None:
                ats_note_parts.append(f"主深受{h_dd_r*100:.0f}%({h_dd_n}場)")

    factors = [
        {
            "label": "SRS對戰與主場",
            "valText": f"{srs_base:+.1f} + 主場{dyn_hca:.1f}",
            "impact": round(srs_base + dyn_hca, 2),
            "note": srs_note,
        },
        {
            "label": "三分回歸校正",
            "valText": f"{three_pt_adv:+.2f}",
            "impact": three_pt_adv,
            "note": three_pt_note,
        },
        {
            "label": "突發傷兵加權",
            "valText": f"{g['home']['zh']}-{h_inj_w:.2f} / {g['away']['zh']}-{a_inj_w:.2f}",
            "impact": inj_adv,
            "note": (" / ".join((h_inj_notes + a_inj_notes)[:4]) or f"長期缺陣略過 {h_lt_n + a_lt_n} 人"),
        },
        {
            "label": "近戰節奏與效率(未加權)",
            "valText": pace_val_txt,
            "impact": 0.0,
            "note": pace_note_txt,
        },
        {
            "label": "ATS觀察(未加權)",
            "valText": f"{g['home']['zh']}({h_ats.get('avg_ats_margin', 0):+.1f}) / {g['away']['zh']}({a_ats.get('avg_ats_margin', 0):+.1f})",
            "impact": ats_shadow_adv,
            "note": "｜".join(ats_note_parts),
        },
    ]

    recent_eff = {"home": h_eff, "away": a_eff}
    sig_str = f"{spread}|{round(model_margin,1)}|{rating}|{pick_text}|{','.join(inj_out_flat)}|{','.join(core_gtd_all)}|{','.join(h_starters)}|{','.join(a_starters)}"
    return {
        "sig": sig_str,
        "saved_ts": round(time.time(), 1),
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
        "edge_bucket": edge_bucket,
        "rating": rating,
        "rating_zh": rating_zh,
        "side_key": side_key,
        "side_type": side_type,
        "is_fav": is_fav,
        "pick_home": pick_home,
        "pick_text": pick_text,
        "real_juice_hk": real_juice_hk,
        "tags": tags,
        "risk_flags": risk_flags,
        "fatigue_flags": fatigue_flags,
        "tolerance_mode": tolerance_mode,
        "verdict": verdict,
        "inj_out_flat": inj_out_flat,
        "inj_new_count": h_new_n + a_new_n,
        "inj_lt_count": h_lt_n + a_lt_n,
        "core_gtd_count": len(core_gtd_all),
        "starters_home": h_starters,
        "starters_away": a_starters,
        "recent_eff": recent_eff,
        "dual_hca": dual_hca,
        "deep_ats_stats": deep_ats_stats,
        "steam_signal": steam,
        "pin_snapshots": {
            "first": pin_tl.get("first"),
            "t60": pin_tl.get("t60"),
            "closing": pin_tl.get("closing"),
        },
        "shadow_models": shadow_models,
        "ats_shadow_adv": ats_shadow_adv,
        "factors": factors,
    }


def _freeze_from_backtest(old_bt):
    st_obj = old_bt.get("starters") or {}
    return {
        "sig": f"frozen|{old_bt.get('spreadEffHome')}|{old_bt.get('pickText')}",
        "saved_ts": round(time.time(), 1),
        "is_pregame": True,
        "spread": old_bt.get("spreadEffHome"),
        "eval_home": parse_num(old_bt.get("spreadEffHome")),
        "fav_side": old_bt.get("favSide") or "pk",
        "disp_str": old_bt.get("spreadStr") or "--",
        "nv": {"fair_home_spread": old_bt.get("fairEffHome"), "fair_mag_str": old_bt.get("fairSpreadDisplay"), "vig_pct": old_bt.get("vigPct")} if old_bt.get("fairEffHome") is not None else None,
        "open_spread": parse_num(old_bt.get("firstEffHome")),
        "move_diff": 0.0,
        "fair_txt": old_bt.get("fairSpreadDisplay") or "--",
        "model_margin": parse_num(old_bt.get("modelMargin")) or 0.0,
        "edge": parse_num(old_bt.get("edge")),
        "edge_bucket": old_bt.get("edgeBucket") or "",
        "rating": old_bt.get("rating") or "wait",
        "rating_zh": old_bt.get("ratingZh") or "觀望",
        "side_key": old_bt.get("sideKey"),
        "side_type": old_bt.get("sideType") or "",
        "is_fav": bool(old_bt.get("isFavPick")),
        "pick_home": bool(old_bt.get("pickIsHome")),
        "pick_text": old_bt.get("pickText") or "賽前紀錄",
        "real_juice_hk": parse_num(old_bt.get("realJuiceHk")) or CREDIT_SPREAD_HK,
        "tags": old_bt.get("tags") or [],
        "risk_flags": old_bt.get("warnings") or [],
        "fatigue_flags": old_bt.get("fatigueFlags") or [],
        "tolerance_mode": "開打已凍結賽前判讀",
        "verdict": old_bt.get("summaryText") or "賽前判讀已凍結。",
        "inj_out_flat": [],
        "starters_home": st_obj.get("home") or [],
        "starters_away": st_obj.get("away") or [],
        "recent_eff": old_bt.get("recentEff") or {},
        "dual_hca": old_bt.get("dualHca"),
        "deep_ats_stats": {},
        "steam_signal": bool(old_bt.get("steamSignal")),
        "pin_snapshots": old_bt.get("pinSnapshots") or {},
        "shadow_models": old_bt.get("shadowModels") or {},
        "factors": old_bt.get("factors") or [],
    }


def compute_next_sleep(games, now_tw):
    next_sec = 900
    for g in games:
        if g["state"] == "in":
            return 60
        if g["state"] == "pre":
            mins_to_start = (g["start_dt_tw"] - now_tw).total_seconds() / 60.0
            if -5 <= mins_to_start <= 40:
                return 60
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
        g["state"] == "pre" and -10 <= (g["start_dt_tw"] - now_tw).total_seconds() / 60.0 <= 90
        for g in games
    )
    odds_ok, odds_status = maybe_fetch_odds_api(st, now_ts, now_tw, has_any_pregame, has_soon_pregame)

    bt_map = load_backtest_log()
    ats_stats = build_team_ats_stats(bt_map)
    team_sched_cache = {}
    summary_cache = {}
    target_et_ref = next((g["et_date_key"] for g in games if g.get("et_date_key")), now_tw.astimezone(ET_TZ).strftime("%Y-%m-%d"))
    srs_teams = refresh_league_srs_if_needed(st, now_ts, target_et_ref, team_sched_cache)

    export_games = []
    any_verdict_change = False
    pin_available_cnt = 0

    for g in games:
        gid = g["id"]
        prev = st["snapshots"].get(gid)
        old_bt = bt_map.get(gid) or {}
        mins_to_start = (g["start_dt_tw"] - now_tw).total_seconds() / 60.0

        # 開打後雙重凍結：先讀 monitor_state，再退回 backtest_log，杜絕 GitHub Actions 誤吃滾球盤
        if g["state"] in ("in", "post"):
            if prev and prev.get("is_pregame"):
                curr = dict(prev)
                odds = g.get("odds") or {}
                changed = False
            elif old_bt.get("gameId") and old_bt.get("spreadEffHome") is not None:
                curr = _freeze_from_backtest(old_bt)
                odds = g.get("odds") or {}
                changed = False
            else:
                odds = g.get("odds") or {}
                curr = {
                    "sig": "late_skip", "saved_ts": round(now_ts, 1), "is_pregame": False,
                    "spread": None, "eval_home": None, "fav_side": "pk", "disp_str": "--",
                    "nv": None, "open_spread": None, "move_diff": 0.0, "fair_txt": "--",
                    "model_margin": 0.0, "edge": None, "edge_bucket": "", "rating": "wait",
                    "rating_zh": "觀望", "side_key": None, "side_type": "", "is_fav": False,
                    "pick_home": False, "pick_text": "無賽前快照", "real_juice_hk": CREDIT_SPREAD_HK,
                    "tags": ["滾球略過"], "risk_flags": ["無賽前快照"], "fatigue_flags": [],
                    "tolerance_mode": "無賽前基準不計入回測", "verdict": "開打後才首次抓到，無賽前基準盤，略過不計入回測。",
                    "inj_out_flat": [], "starters_home": [], "starters_away": [],
                    "recent_eff": {}, "dual_hca": None, "deep_ats_stats": {},
                    "steam_signal": False, "pin_snapshots": {}, "shadow_models": {}, "factors": [],
                }
                changed = False
        else:
            merge_odds_api_into_game(g, st.get("odds_cache") or {})
            odds = g.get("odds") or {}
            if odds.get("has_pinnacle"):
                pin_available_cnt += 1
            nv_pre = compute_novig_spread(odds.get("spread"), odds.get("home_hk"), odds.get("away_hk"))
            pin_tl, pin_move, steam = update_pin_timeline(st, gid, g, nv_pre, odds, now_ts, now_tw, mins_to_start)

            # 開打前 16 小時內就抓取 ESPN 傷兵與三分校正，讓 22:00 看隔天早場也能拿到完整分析
            need_summary = (-10 <= mins_to_start <= 960)
            h_st, h_recent = compute_team_basic(g["home"]["id"], g["home"]["abbr"], g["et_date_key"], g["home"]["abbr"], team_sched_cache, srs_teams)
            a_st, a_recent = compute_team_basic(g["away"]["id"], g["away"]["abbr"], g["et_date_key"], g["home"]["abbr"], team_sched_cache, srs_teams)
            inj_out, inj_gtd, starters = (
                fetch_summary_info(gid, g["home"]["id"], g["away"]["id"], summary_cache)
                if need_summary
                else ({"home": [], "away": []}, {"home": [], "away": []}, {"home": [], "away": []})
            )
            h_need_act = need_summary and (bool(inj_out["home"]) or bool(inj_gtd["home"]))
            a_need_act = need_summary and (bool(inj_out["away"]) or bool(inj_gtd["away"]))
            h_recent_active = fetch_recent_active_players(h_recent, g["home"]["id"], summary_cache) if h_need_act else {}
            a_recent_active = fetch_recent_active_players(a_recent, g["away"]["id"], summary_cache) if a_need_act else {}

            h_eff = fetch_recent_team_eff(h_recent, g["home"]["id"], summary_cache, st, now_ts) if need_summary else None
            a_eff = fetch_recent_team_eff(a_recent, g["away"]["id"], summary_cache, st, now_ts) if need_summary else None

            curr = evaluate_game(
                g, h_st, a_st, h_eff, a_eff, h_recent_active, a_recent_active,
                inj_out, inj_gtd, starters, prev, ats_stats, pin_tl, pin_move, steam,
            )
            changed = (prev is None) or (prev.get("sig") != curr["sig"])

        if g["state"] == "pre" and curr["side_key"] and curr["eval_home"] is not None:
            if not old_bt.get("settled"):
                nv = curr["nv"] or {}
                pin_sn = curr.get("pin_snapshots") or {}
                first_eff = parse_num((pin_sn.get("first") or {}).get("effHome"))
                if first_eff is None:
                    first_eff = parse_num(old_bt.get("firstEffHome"))
                if first_eff is None:
                    first_eff = curr["eval_home"]
                first_sp = (pin_sn.get("first") or {}).get("spreadStr") or old_bt.get("firstSpread") or curr["disp_str"]
                t60_eff = parse_num((pin_sn.get("t60") or {}).get("effHome"))
                closing_eff = curr["eval_home"]

                # 修正 CLV 方向：買主讓 -3.5、收盤 -5.5 => 主方拿到 +2.0 正 CLV
                clv_home = round(first_eff - closing_eff, 3)
                clv_for_pick = round(clv_home if curr["pick_home"] else -clv_home, 3)
                clv_t60_pick = None
                if t60_eff is not None:
                    c_t60 = round(t60_eff - closing_eff, 3)
                    clv_t60_pick = round(c_t60 if curr["pick_home"] else -c_t60, 3)

                bt_map[gid] = {
                    "modelVer": MODEL_VERSION,
                    "gameId": gid,
                    "dateKey": g["tw_date_key"],
                    "dateMs": g["date_ms"],
                    "twTime": g["tw_time"],
                    "awayZh": g["away"]["zh"],
                    "homeZh": g["home"]["zh"],
                    "lineSource": f"{odds.get('provider') or 'ESPN'}去水基準",
                    "favSide": curr["fav_side"],
                    "spreadStr": curr["disp_str"],
                    "spreadEffHome": curr["eval_home"],
                    "firstSpread": first_sp,
                    "firstEffHome": first_eff,
                    "closingSpread": curr["disp_str"],
                    "closingEffHome": closing_eff,
                    "clvHome": clv_home,
                    "clvForPick": clv_for_pick,
                    "clvFromFirst": clv_for_pick,
                    "clvFromT60": clv_t60_pick,
                    "pinSnapshots": pin_sn,
                    "fairSpreadDisplay": nv.get("fair_mag_str"),
                    "fairEffHome": nv.get("fair_home_spread"),
                    "vigPct": nv.get("vig_pct"),
                    "spreadHk": CREDIT_SPREAD_HK,
                    "realJuiceHk": curr.get("real_juice_hk") or CREDIT_SPREAD_HK,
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
                    "edgeBucket": curr.get("edge_bucket"),
                    "tags": curr["tags"],
                    "warnings": curr["risk_flags"],
                    "fatigueFlags": curr.get("fatigue_flags") or [],
                    "steamSignal": bool(curr.get("steam_signal")),
                    "shadowModels": curr.get("shadow_models") or {},
                    "atsShadowAdv": curr.get("ats_shadow_adv"),
                    "dualHca": curr.get("dual_hca"),
                    "starters": {
                        "home": curr.get("starters_home") or [],
                        "away": curr.get("starters_away") or [],
                    },
                    "recentEff": curr.get("recent_eff") or {},
                    "injNewCount": curr.get("inj_new_count", 0),
                    "injLongTermCount": curr.get("inj_lt_count", 0),
                    "coreGtdCount": curr.get("core_gtd_count", 0),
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
                    "profitRealHk": None,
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
        if g["state"] == "pre" and changed and mins_to_start <= 360 and (now_ts - last_sent >= 180):
            st["last_alerts"][alert_key] = now_ts
            send_telegram(
                f"[{curr['rating_zh']}] {g['away']['zh']} @ {g['home']['zh']}（{g['tw_time']}）\n"
                f"{curr['verdict']}\n"
                f"盤口基準：{odds.get('provider') or 'ESPN'}｜等效 {curr['fair_txt']}｜護欄：{curr['tolerance_mode']}"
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
            "has_pinnacle": bool(odds.get("has_pinnacle")),
            "home_spread": curr.get("spread") if g["state"] in ("in", "post") else odds.get("spread"),
            "open_home_spread": curr.get("open_spread") if g["state"] in ("in", "post") else odds.get("open_spread"),
            "total": odds.get("total"),
            "home_spread_odds": odds.get("home_hk"),
            "away_spread_odds": odds.get("away_hk"),
            "us_avg_spread": odds.get("us_avg_spread"),
            "sharp_diff": odds.get("sharp_diff"),
            "ml_home_prob": odds.get("ml_home_prob"),
            "ml_implied_spread": odds.get("ml_implied_spread"),
            "pin_age_min": odds.get("pin_age_min"),
            "auto_verdict": curr["verdict"],
            "auto_rating_zh": curr["rating_zh"],
            "auto_pick_text": curr["pick_text"],
            "auto_tolerance": curr["tolerance_mode"],
            "risk_flags": curr.get("risk_flags") or [],
            "tags": curr.get("tags") or [],
            "fatigue_flags": curr.get("fatigue_flags") or [],
            "starters": {
                "home": curr.get("starters_home") or [],
                "away": curr.get("starters_away") or [],
            },
            "recent_eff": curr.get("recent_eff") or {},
            "dual_hca": curr.get("dual_hca"),
            "deep_ats_stats": curr.get("deep_ats_stats") or {},
            "steam_signal": bool(curr.get("steam_signal")),
            "pin_snapshots": curr.get("pin_snapshots") or {},
            "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        })

    settled_cnt = settle_pending_backtest(bt_map, games, now_tw)
    bucket_summary = build_bucket_summary(bt_map)
    save_backtest_log(bt_map, bucket_summary, now_tw, st, now_ts, force_push=(settled_cnt > 0))

    health = {
        "status": "ok" if (espn_stats["err"] == 0 and odds_ok) else ("warn" if espn_stats["ok"] > 0 else "error"),
        "model_version": MODEL_VERSION,
        "espn_ok": espn_stats["ok"],
        "espn_err": espn_stats["err"],
        "odds_ok": odds_ok,
        "odds_status": odds_status,
        "last_odds_ok_tw": st.get("last_odds_ok_tw"),
        "api_credits_remaining": st.get("api_credits_remaining"),
        "pin_available_cnt": pin_available_cnt,
        "srs_teams_cnt": len(srs_teams),
    }
    payload = {
        "model_version": MODEL_VERSION,
        "updated_at_tw": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "api_credits_remaining": st.get("api_credits_remaining"),
        "health": health,
        "bucket_summary": bucket_summary,
        "games": export_games,
    }
    sync_games_to_repo(payload, st, now_ts, force=any_verdict_change)
    save_state(st, now_ts, force_push=(RUN_MODE == "once"))
    return compute_next_sleep(games, now_tw)


def main():
    print(f"啟動 NBA 精實量化最終版 {MODEL_VERSION}（模式：{RUN_MODE}）...")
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
