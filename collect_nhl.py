"""جامع أسعار 1xBet قبل المباراة — NHL (هوكي الجليد).

python3 collect_nhl.py      -> تشغيل واحد (لـ GitHub Actions)
- كل مباراة NHL تبدأ خلال 36 ساعة: الأسواق الرئيسية + أسواق الإحصاء الفرعية:
  التسديدات على المرمى، دقائق العقوبات، الفوز بالمواجهات، أهداف التفوق العددي، إحصاءات اللاعبين
  (للمباراة كاملة ولكل شوط حين يعرضها 1xBet).
- يحفظ فقط ما تغيّر منذ اللقطة السابقة: data_nhl/YYYY-MM-DD/HHMM_x1_nhl.csv.gz
- حد زمني لكل تشغيل (RUN_BUDGET_S) والأقرب للبداية أولاً.
"""
import os, sys, datetime as dt
import collect as C   # نفس أدوات جامع NBA (الطلبات، التحليل، الحد الزمني، إزالة التكرار)

ROOT = os.path.dirname(os.path.abspath(__file__))
C.DATA = os.path.join(ROOT, "data_nhl")
CACHE = os.path.join(ROOT, "cache_nhl")
NHL_CHAMP = 30619
HORIZON_H = 36
SG_KEEP = {"Shots On Goal", "Time Penalty", "Face-offs won", "Powerplay goals", "Players' stats",
           "Hits", "Blocked Shots", "Saves", "Penalties"}
PSEUDO = {"home", "away", "hosts", "guests"}
PERIODS = os.environ.get("NHL_PERIODS", "1") == "1"   # أسواق الأشواط الثلاثة أيضاً


def run_once():
    os.makedirs(C.DATA, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    t0 = C.now()
    C.RUN_TAG[0] = t0.strftime("%H%M")
    ts, day = C.iso(t0), t0.strftime("%Y-%m-%d")
    spath = os.path.join(CACHE, "state.json")
    state = C.State(C.jload(spath, {}))
    log, ok, games = [], True, []
    v = C.x1(f"Get1x2_VZip?sports=2&champs={NHL_CHAMP}&count=50&lng=en&mode=4&country=1")
    if v is None:
        log.append("NHL list FAILED")
        ok = False
        v = []
    for g in v:
        o1, o2 = (g.get("O1") or ""), (g.get("O2") or "")
        if not o1 or not o2 or "(" in o1 or o1.lower() in PSEUDO or o2.lower() in PSEUDO:
            continue   # مباريات وهمية مثل "Home - Away"
        st = dt.datetime.fromtimestamp(g.get("S", 0), C.UTC)
        if t0 - dt.timedelta(minutes=5) <= st <= t0 + dt.timedelta(hours=HORIZON_H):
            games.append((st, g))
    rows, done, skipped, sgs = [], 0, 0, 0
    for st, g in sorted(games, key=lambda x: x[0]):   # الأقرب للبداية أولاً
        if C.elapsed() > C.BUDGET - 8:
            skipped += 1
            continue
        gid = str(g["I"])
        mins = int((st - t0).total_seconds() // 60)
        full = C.x1(f"GetGameZip?id={gid}&lng=en&isSubGames=true&GroupEvents=true&countevents=1000&country=1")
        if not full:
            continue
        parts = [("main", full)]
        for sg in full.get("SG", []) or []:
            if C.elapsed() > C.BUDGET:
                break
            tg, pn = (sg.get("TG") or ""), (sg.get("PN") or "")
            if tg in SG_KEEP and (not pn or PERIODS):
                sv = C.x1(f"GetGameZip?id={sg['I']}&lng=en&isSubGames=true&GroupEvents=true&countevents=1000&country=1")
                if sv:
                    parts.append((f"{tg} | {pn}" if pn else tg, sv))
                    sgs += 1
        for tg, pv in parts:
            for G, T, P, pn, pid, Cc in C.x1_events(pv):
                key = f"H|{gid}|{tg}|{G}|{T}|{P}|{pid}"
                if state.get(key) != Cc:
                    state[key] = Cc
                    rows.append([ts, gid, g.get("O1"), g.get("O2"), C.iso(st), mins, tg, G, T, P, pn, pid, Cc])
        done += 1
    C.append_rows(day, "x1_nhl.csv.gz",
                  ["fetched_utc", "x1_game_id", "home", "away", "start_utc", "mins_to_start", "submarket",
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
