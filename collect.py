"""لقطات أسعار NBA قبل المباراة: Databallr (كتب أمريكية) + 1xBet.

التشغيل:
  python3 collect.py           # لقطة واحدة
  python3 collect.py --loop    # تشغيل مستمر (كل 30 دقيقة، وكل 10 دقائق قرب انطلاق مباراة)

المخرجات (data/):
  YYYY-MM-DD/dbr_props.csv.gz   أسعار رهانات اللاعبين (فقط الأسطر الجديدة أو المتغيّرة = سجل حركة كامل)
  YYYY-MM-DD/dbr_lines.csv.gz   الخط الرئيسي (فائز/فارق/مجموع) لكل كتاب
  YYYY-MM-DD/x1_markets.csv.gz  أسواق 1xBet (رئيسية + أخطاء/متابعات/تمريرات/ثلاثيات/رميات + إحصاء اللاعبين)
  games_dbr.json / games_x1.json  تعريف المباريات (فرق، وقت البداية UTC)
  players_dbr.json              رقم لاعب Databallr -> الاسم و nba_id (يُبنى من صناديق النتائج)
  state.json                    آخر سعر رُئي لكل سطر (لإزالة التكرار)
  runs.log                      سجل كل تشغيل
التاريخ في أسماء المجلدات = تاريخ الجلب UTC. كل الأوقات UTC.
"""
import csv, gzip, io, json, os, sys, time, datetime as dt
from curl_cffi import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")      # يُحفظ في المستودع: ملف صغير جديد لكل تشغيل
CACHE = os.path.join(ROOT, "cache")    # ذاكرة إزالة التكرار (لا تُحفظ في المستودع)
USE_DBR = os.environ.get("USE_DATABALLR", "1") != "0"   # 1xBet أساسي دائماً؛ Databallr مرجع اختياري
USE_X1 = os.environ.get("USE_X1", "1") != "0"           # يُطفأ في المستودع الخاص (Databallr فقط)
# حد زمني لكل تشغيل حتى لا تتجاوز المهمة دقيقتين محسوبتين (حد GitHub المجاني للمستودع الخاص)
T_START = time.time()
BUDGET = float(os.environ.get("RUN_BUDGET_S", "95"))


def elapsed():
    return time.time() - T_START
DBR = "https://api.databallr.com/v1/nba"
X1 = "https://1xbet.com/service-api/LineFeed/"
NBA_CHAMP = 13589
HORIZON_H = 36          # نلتقط المباريات التي تبدأ خلال 36 ساعة
X1_SG = {"Players' stats", "Fouls", "Rebounds", "Assists", "Three-Point Field Goals Scored",
         "Two-Point Field Goals Scored", "Free Throws Scored"}
X1_PERIODS = os.environ.get("X1_PERIODS", "1") == "1"   # أسواق الأرباع والأشواط (رئيسية + إحصاء اللاعبين/الرميات)
DBR_KEY = os.environ.get("DATABALLR_API_KEY", "").strip()

S = requests.Session(impersonate="chrome124")
UTC = dt.timezone.utc


def now():
    return dt.datetime.now(UTC)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def jload(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def jsave(p, o):
    tmp = p + ".tmp"
    json.dump(o, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, p)


_last = [0.0]


def get(url, tries=3, pause=0.7, headers=None):
    for i in range(tries):
        if elapsed() > BUDGET + 15:
            return None
        w = pause - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
        try:
            r = S.get(url, timeout=20, headers=headers or {})
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(min(10, int(r.headers.get("Retry-After", "10"))))
                continue
            if r.status_code in (400, 401, 403, 404):
                return {"_err": r.status_code, "_body": r.text[:200]}
        except Exception as e:
            err = str(e)[:120]
        time.sleep(3 * (i + 1))
    return None


def dbr(path):
    h = {"Authorization": f"Bearer {DBR_KEY}"} if DBR_KEY else None
    return get(DBR + path, headers=h)


def x1(path):
    j = get(X1 + path, headers={"Accept": "application/json"}, pause=0.4)
    return (j or {}).get("Value") if isinstance(j, dict) else None


import threading
from concurrent.futures import ThreadPoolExecutor
_tl = threading.local()
X1_WORKERS = int(os.environ.get("X1_WORKERS", "3"))


def _x1_thread(path):
    """طلب واحد بجلسة خاصة بكل خيط وبنفس التمهّل (0.4 ث) داخل الخيط."""
    if not hasattr(_tl, "s"):
        _tl.s, _tl.last = requests.Session(impersonate="chrome124"), 0.0
    for i in range(3):
        if elapsed() > BUDGET + 15:
            return None
        w = 0.4 - (time.time() - _tl.last)
        if w > 0:
            time.sleep(w)
        _tl.last = time.time()
        try:
            r = _tl.s.get(X1 + path, timeout=20, headers={"Accept": "application/json"})
            if r.status_code == 200:
                j = r.json()
                return j.get("Value") if isinstance(j, dict) else None
            if r.status_code == 429:
                time.sleep(min(10, int(r.headers.get("Retry-After", "10"))))
                continue
            if r.status_code in (400, 401, 403, 404):
                return None
        except Exception:
            pass
        time.sleep(3 * (i + 1))
    return None


def x1_subgames(sgs):
    """sgs = [(label, sg_id)] -> [(label, value)] بالترتيب، جلب متوازٍ بعدد X1_WORKERS."""
    if not sgs:
        return []
    paths = [f"GetGameZip?id={i}&lng=en&isSubGames=true&GroupEvents=true&countevents=1000&country=1" for _, i in sgs]
    with ThreadPoolExecutor(max_workers=X1_WORKERS) as ex:
        vals = list(ex.map(_x1_thread, paths))
    return [(lab, v) for (lab, _), v in zip(sgs, vals) if v]


RUN_TAG = [""]   # HHMM لكل تشغيل -> ملف مستقل (لا إعادة كتابة لملفات قديمة في git)


def append_rows(day, name, header, rows):
    if not rows:
        return
    d = os.path.join(DATA, day)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{RUN_TAG[0]}_{name}" if RUN_TAG[0] else name)
    new = not os.path.exists(p)
    buf = io.StringIO()
    w = csv.writer(buf)
    if new:
        w.writerow(header)
    w.writerows(rows)
    with gzip.open(p, "at", encoding="utf-8", newline="") as f:  # عضو gzip جديد لكل إلحاق؛ يُقرأ كملف واحد
        f.write(buf.getvalue())


# ---------------------------------------------------------------- Databallr
def dbr_games(t0, log):
    games = jload(os.path.join(DATA, "games_dbr.json"), {})
    et = t0 - dt.timedelta(hours=5)
    for k in range(-1, 3):  # أمس..بعد غد بتوقيت شرق أمريكا (تغطي 36 ساعة)
        day = (et + dt.timedelta(days=k)).strftime("%Y-%m-%d")
        j = dbr(f"/live/games?date={day}")
        if not j or "_err" in j:
            log.append(f"dbr games {day}: {j and j.get('_err')}")
            continue
        for g in j.get("data", []):
            games[str(g["id"])] = dict(
                id=g["id"], date=g.get("date"), start=g.get("datetime"), state=g.get("status_state"),
                home=g["home_team"]["abbreviation"], away=g["visitor_team"]["abbreviation"],
                postseason=g.get("postseason"))
    jsave(os.path.join(DATA, "games_dbr.json"), games)
    return games


def dbr_players(games, t0, log, bootstrap_days=21):
    """يبني خريطة لاعبي Databallr من صناديق نتائج المباريات المنتهية (مرة لكل مباراة)."""
    path = os.path.join(DATA, "players_dbr.json")
    pl = jload(path, {"players": {}, "done_games": []})
    done = set(pl["done_games"])
    # تمهيد: مباريات الأيام الماضية
    if not pl.get("bootstrapped"):
        et = t0 - dt.timedelta(hours=5)
        for k in range(bootstrap_days, 0, -1):
            day = (et - dt.timedelta(days=k)).strftime("%Y-%m-%d")
            j = dbr(f"/live/games?date={day}")
            for g in (j or {}).get("data", []) if j and "_err" not in j else []:
                games.setdefault(str(g["id"]), dict(id=g["id"], date=g.get("date"), start=g.get("datetime"),
                                                    state=g.get("status_state"), home=g["home_team"]["abbreviation"],
                                                    away=g["visitor_team"]["abbreviation"]))
        pl["bootstrapped"] = True
    n = 0
    for gid, g in games.items():
        if gid in done or g.get("state") not in ("final", "post", "completed") and not str(g.get("state", "")).startswith("fin"):
            continue
        j = dbr(f"/live/games/{gid}/box-score?date={g['date']}")
        if not j or "_err" in j:
            continue
        txt = json.dumps(j)
        # استخراج كل كائنات player
        def walk(o):
            if isinstance(o, dict):
                p = o.get("player")
                if isinstance(p, dict) and "id" in p:
                    pl["players"][str(p["id"])] = dict(name=f"{p.get('first_name','')} {p.get('last_name','')}".strip(),
                                                       nba_id=p.get("nba_id"), team=o.get("team", {}).get("abbreviation") if isinstance(o.get("team"), dict) else None)
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(j)
        done.add(gid)
        n += 1
    # لاعبو تقرير الإصابات (فيه لاعبون لم يلعبوا بعد)
    j = dbr(f"/injuries?date={(t0 - dt.timedelta(hours=5)).strftime('%Y-%m-%d')}")
    for it in (j or {}).get("data", []) if j and "_err" not in j else []:
        p = it.get("player") or {}
        if "id" in p and str(p["id"]) not in pl["players"]:
            pl["players"][str(p["id"])] = dict(name=f"{p.get('first_name','')} {p.get('last_name','')}".strip(), nba_id=p.get("nba_id"), team=None)
    pl["done_games"] = sorted(done)
    jsave(path, pl)
    jsave(os.path.join(DATA, "games_dbr.json"), games)
    log.append(f"dbr players +{n} boxscores, total {len(pl['players'])}")


def dbr_prices(games, t0, state, log):
    ts = iso(t0)
    day = t0.strftime("%Y-%m-%d")
    upcoming = []
    for gid, g in games.items():
        try:
            st = dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
        except Exception:
            continue
        if t0 - dt.timedelta(minutes=5) <= st <= t0 + dt.timedelta(hours=HORIZON_H) and g.get("state") == "scheduled":
            upcoming.append((st, gid, g))
    lines, props = [], []
    for st, gid, g in sorted(upcoming):
        if elapsed() > BUDGET:
            log.append("dbr time budget reached")
            break
        mins = int((st - t0).total_seconds() // 60)
        j = dbr(f"/odds/games/{gid}?date={g['date']}")
        for o in (j or {}).get("data", []) if j and "_err" not in j else []:
            for mk, l, a, b in (("ml", None, o.get("moneyline_home_odds"), o.get("moneyline_away_odds")),
                                ("spread", o.get("spread_home_value"), o.get("spread_home_odds"), o.get("spread_away_odds")),
                                ("total", o.get("total_value"), o.get("total_over_odds"), o.get("total_under_odds"))):
                key = f"L|{gid}|{o.get('vendor')}|{mk}"
                sig = f"{l}|{a}|{b}"
                if state.get(key) != sig:
                    state[key] = sig
                    lines.append([ts, gid, g["away"], g["home"], g["start"], mins, o.get("vendor"), mk, l, a, b, o.get("updated_at")])
        j = dbr(f"/odds/games/{gid}/props")
        for p in (j or {}).get("data", []) if j and "_err" not in j else []:
            m = p.get("market") or {}
            # المعرّف id يتغير مع كل طلب، فالمفتاح طبيعي: كتاب+لاعب+سوق+نوع+خط
            key = f"P|{gid}|{p.get('vendor')}|{p.get('player_id')}|{p.get('prop_type')}|{m.get('type')}|{p.get('line_value')}"
            sig = f"{p.get('line_value')}|{m.get('over_odds')}|{m.get('under_odds')}|{m.get('odds')}"
            if state.get(key) != sig:
                state[key] = sig
                props.append([ts, gid, g["away"], g["home"], g["start"], mins, p.get("vendor"), p.get("player_id"),
                              p.get("prop_type"), m.get("type"), p.get("line_value"), m.get("over_odds"), m.get("under_odds"),
                              m.get("odds"), p.get("updated_at"), p.get("id")])
    append_rows(day, "dbr_lines.csv.gz",
                ["fetched_utc", "game_id", "away", "home", "start_utc", "mins_to_start", "vendor", "market", "line",
                 "home_or_over_odds_us", "away_or_under_odds_us", "book_updated_utc"], lines)
    append_rows(day, "dbr_props.csv.gz",
                ["fetched_utc", "game_id", "away", "home", "start_utc", "mins_to_start", "vendor", "dbr_player_id",
                 "prop_type", "market_type", "line", "over_odds_us", "under_odds_us", "milestone_odds_us",
                 "book_updated_utc", "row_id"], props)
    log.append(f"dbr games_upcoming {len(upcoming)} lines+{len(lines)} props+{len(props)}")
    return [st for st, _, _ in upcoming]


# ---------------------------------------------------------------- 1xBet
def x1_events(v):
    out = []
    for grp in (v or {}).get("GE", []) or []:
        for sub in grp.get("E", []):
            for e in (sub if isinstance(sub, list) else [sub]):
                pl = e.get("PL") or {}
                out.append((e.get("G", grp.get("G")), e.get("T"), e.get("P"), pl.get("N"), pl.get("I"), e.get("C")))
    return out


def x1_prices(t0, state, log):
    ts = iso(t0)
    day = t0.strftime("%Y-%m-%d")
    gpath = os.path.join(DATA, "games_x1.json")
    games = jload(gpath, {})
    v = x1(f"Get1x2_VZip?sports=3&champs={NBA_CHAMP}&count=50&lng=en&mode=4&country=1")
    if v is None:
        log.append("x1 list FAILED")
        return []
    rows, starts = [], []
    skipped = 0
    for g in sorted(v, key=lambda g: g.get("S", 0)):   # الأقرب للبداية أولاً
        if elapsed() > BUDGET - 10:
            skipped += 1
            continue
        st = dt.datetime.fromtimestamp(g.get("S", 0), UTC)
        if not (t0 - dt.timedelta(minutes=5) <= st <= t0 + dt.timedelta(hours=HORIZON_H)):
            continue
        if "(" in (g.get("O1") or "") or not g.get("O1") or not g.get("O2"):
            continue  # مباريات وهمية مثل "Home (Points)"
        gid = str(g["I"])
        games[gid] = dict(id=g["I"], home=g.get("O1"), away=g.get("O2"), start=iso(st))
        starts.append(st)
        mins = int((st - t0).total_seconds() // 60)
        full = x1(f"GetGameZip?id={gid}&lng=en&isSubGames=true&GroupEvents=true&countevents=1000&country=1")
        if not full:
            continue
        parts = [("main", full)]
        want = []
        for sg in full.get("SG", []) or []:
            tg, pn = (sg.get("TG") or ""), (sg.get("PN") or "")
            if tg in X1_SG and not pn:
                want.append((tg, sg["I"]))                      # المباراة كاملة (كما كان)
            elif X1_PERIODS and pn and (tg in X1_SG or not tg):
                want.append((f"{tg or 'main'} | {pn}", sg["I"]))  # الأرباع والأشواط (رئيسية + إحصاء)
        if elapsed() <= BUDGET:
            parts += x1_subgames(want)
        for tg, pv in parts:
            for G, T, P, pn, pid, C in x1_events(pv):
                key = f"X|{gid}|{tg}|{G}|{T}|{P}|{pid}"
                if state.get(key) != C:
                    state[key] = C
                    rows.append([ts, gid, g.get("O2"), g.get("O1"), iso(st), mins, tg, G, T, P, pn, pid, C])
    jsave(gpath, games)
    append_rows(day, "x1_markets.csv.gz",
                ["fetched_utc", "x1_game_id", "away", "home", "start_utc", "mins_to_start", "submarket", "G", "T", "P",
                 "player", "x1_player_id", "odds_dec"], rows)
    log.append(f"x1 games {len(starts)} rows+{len(rows)}" + (f" (time-skipped {skipped})" if skipped else ""))
    return starts


# ---------------------------------------------------------------- run
class State(dict):
    """key -> [sig, last_seen_epoch]; يعامل كقاموس key -> sig."""
    def __init__(self, raw):
        super().__init__()
        self.raw = raw
        self.t = int(time.time())
    def get(self, k, d=None):
        v = self.raw.get(k)
        if v is not None:
            v[1] = self.t
            return v[0]
        return d
    def __setitem__(self, k, sig):
        self.raw[k] = [sig, self.t]
    def dump(self, path):
        cut = self.t - 3 * 86400
        jsave(path, {k: v for k, v in self.raw.items() if v[1] >= cut})


def run_once():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    t0 = now()
    RUN_TAG[0] = t0.strftime("%H%M")
    log = []
    spath = os.path.join(CACHE, "state.json")
    raw = jload(spath, {})
    if raw and not isinstance(next(iter(raw.values())), list):
        raw = {k: [v, int(time.time())] for k, v in raw.items()}
    state = State(raw)
    starts, x1_ok = [], True
    # 1) 1xBet أولاً: هو المصدر الأساسي
    try:
        st = x1_prices(t0, state, log) if USE_X1 else []
        x1_ok = not any(l.startswith("x1 list FAILED") for l in log)
        starts += st
    except Exception as e:
        x1_ok = False
        log.append(f"x1 ERROR {type(e).__name__}: {e}"[:300])
    state.dump(spath)
    # 2) Databallr: أسعار الكتب الأمريكية كمرجع للسعر العادل (اختياري)
    if USE_DBR and elapsed() < BUDGET - 25:
        try:
            games = dbr_games(t0, log)
            starts += dbr_prices(games, t0, state, log)
            if elapsed() < BUDGET - 20 and (t0.minute < 30 or not os.path.exists(os.path.join(DATA, "players_dbr.json"))):
                dbr_players(games, t0, log)
        except Exception as e:
            log.append(f"dbr ERROR {type(e).__name__}: {e}"[:300])
        state.dump(spath)
    line = f"{iso(t0)} took {int((now() - t0).total_seconds())}s | " + " | ".join(log)
    with open(os.path.join(DATA, "runs.log"), "a") as f:
        f.write(line + "\n")
    print(line, flush=True)
    return starts, x1_ok


def next_sleep(starts):
    t = now()
    soon = [s for s in starts if t <= s <= t + dt.timedelta(minutes=90)]
    return 600 if soon else 1800


if __name__ == "__main__":
    if "--loop" in sys.argv:
        while True:
            st, _ = run_once()
            time.sleep(next_sleep(st))
    else:
        _, ok = run_once()
        sys.exit(0 if ok else 1)   # علامة حمراء في GitHub إذا فشل 1xBet
