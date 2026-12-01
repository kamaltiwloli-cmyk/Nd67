"""جامع أسعار 1xBet قبل المباراة — الدوريات الخمسة الكبرى لكرة القدم.

python3 collect_football.py      -> تشغيل واحد (لـ GitHub Actions)
- كل مباراة تبدأ خلال 36 ساعة: الأسواق الرئيسية + أسواق الإحصاء الفرعية للمباراة كاملة
  (ركنيات، بطاقات صفراء، بطاقات، أخطاء، تسلل، تسديدات على المرمى، تسديدات نحو المرمى، إحصاءات اللاعبين...).
- يحفظ فقط ما تغيّر منذ اللقطة السابقة: data_football/YYYY-MM-DD/HHMM_x1_football.csv.gz
- حد زمني لكل تشغيل (RUN_BUDGET_S، افتراضي 95 ث) والأقرب للبداية أولاً.
"""
import os, sys, datetime as dt
import collect as C   # نفس أدوات جامع NBA (الطلبات، التحليل، الحد الزمني، إزالة التكرار)

ROOT = os.path.dirname(os.path.abspath(__file__))
C.DATA = os.path.join(ROOT, "data_football")
CACHE = os.path.join(ROOT, "cache_fb")
LEAGUES = {"EPL": 88637, "Bundesliga": 96463, "LaLiga": 127733, "SerieA": 110163, "Ligue1": 12821}
HORIZON_H = 36
# كل الأقسام الفرعية التي يعرضها الموقع تُجمع (المطابقة بلا حساسية لحالة الأحرف، مثل "Goal kicks").
# FB_ALL_SG=0 يعيد السلوك القديم (القائمة أدناه فقط).
SG_KEEP = {s.lower() for s in ("Corners", "Yellow Cards", "Cards", "Cards. Stats", "Fouls", "Offsides", "Shots On Target",
           "Shots Towards The Goal", "Players' stats", "Throw-ins", "Goal kicks", "Saves", "Tackles")}
ALL_SG = os.environ.get("FB_ALL_SG", "1") == "1"
PSEUDO = {"home", "away", "hosts", "guests"}
PERIODS = os.environ.get("FB_PERIODS", "0") == "1"   # أسواق الشوطين أيضاً


def run_once():
    os.makedirs(C.DATA, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    t0 = C.now()
    C.RUN_TAG[0] = t0.strftime("%H%M")
    ts, day = C.iso(t0), t0.strftime("%Y-%m-%d")
    spath = os.path.join(CACHE, "state.json")
    state = C.State(C.jload(spath, {}))
    log, ok = [], True
    games = []
    for lg, champ in LEAGUES.items():
        v = C.x1(f"Get1x2_VZip?sports=1&champs={champ}&count=50&lng=en&mode=4&country=1")
        if v is None:
            log.append(f"{lg} list FAILED")
            continue
        for g in v:
            o1, o2 = (g.get("O1") or ""), (g.get("O2") or "")
            if not o1 or not o2 or "(" in o1 or o1.lower() in PSEUDO or o2.lower() in PSEUDO:
                continue   # مباريات وهمية مثل "Home"
            st = dt.datetime.fromtimestamp(g.get("S", 0), C.UTC)
            if t0 - dt.timedelta(minutes=5) <= st <= t0 + dt.timedelta(hours=HORIZON_H):
                games.append((st, lg, g))
    if len([l for l in log if "FAILED" in l]) == len(LEAGUES):
        ok = False
    rows, done, skipped, sgs = [], 0, 0, 0
    for st, lg, g in sorted(games, key=lambda x: x[0]):   # الأقرب للبداية أولاً
        if C.elapsed() > C.BUDGET - 8:
            skipped += 1
            continue
        gid = str(g["I"])
        mins = int((st - t0).total_seconds() // 60)
        full = C.x1(f"GetGameZip?id={gid}&lng=en&isSubGames=true&GroupEvents=true&countevents=1000&country=1")
        if not full:
            continue
        parts = [("main", full)]
        want = []
        for sg in full.get("SG", []) or []:
            tg, pn = (sg.get("TG") or ""), (sg.get("PN") or "")
            if not pn:
                ok_sg = bool(tg) and (ALL_SG or tg.lower() in SG_KEEP)
            else:
                ok_sg = PERIODS and (ALL_SG or tg.lower() in SG_KEEP) and (ALL_SG or pn in ("1st half", "2nd half"))
            if ok_sg:
                want.append((f"{tg or 'main'} | {pn}" if pn else tg, sg["I"]))
        if C.elapsed() <= C.BUDGET:
            got = C.x1_subgames(want)
            parts += got
            sgs += len(got)
        for tg, pv in parts:
            for G, T, P, pn, pid, Cc in C.x1_events(pv):
                key = f"F|{gid}|{tg}|{G}|{T}|{P}|{pid}"
                if state.get(key) != Cc:
                    state[key] = Cc
                    rows.append([ts, lg, gid, g.get("O1"), g.get("O2"), C.iso(st), mins, tg, G, T, P, pn, pid, Cc])
        done += 1
    C.append_rows(day, "x1_football.csv.gz",
                  ["fetched_utc", "league", "x1_game_id", "home", "away", "start_utc", "mins_to_start", "submarket",
                   "G", "T", "P", "player", "x1_player_id", "odds_dec"], rows)
    state.dump(spath)
    log.append(f"games {done}/{len(games)} sub {sgs} rows+{len(rows)}" + (f" (time-skipped {skipped})" if skipped else ""))
    line = f"{ts} took {int(C.elapsed())}s | " + " | ".join(log)
    with open(os.path.join(C.DATA, "runs.log"), "a") as f:
        f.write(line + "\n")
    print(line, flush=True)
    return ok


if __name__ == "__main__":
    sys.exit(0 if run_once() else 1)
