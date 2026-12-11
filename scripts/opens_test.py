#!/usr/bin/env python3
"""First-recorded lines are kept after the history file prunes a game.

pages/opens-<league>.json stores one line per book (DraftKings, FanDuel, Hard
Rock Bet): the first point in that book's series. A stored book is never
replaced, including after the game starts. The first run backfills whatever
the history file still has. A missing or malformed history file does nothing.

Offline: no network, no Odds API.

    env -u ODDS_API_KEY python3 scripts/opens_test.py
"""
import inspect
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import line_history as LH

os.environ.pop("ODDS_API_KEY", None)

ok = fail = 0
NOW = "2026-12-11T18:00:00Z"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check(c, msg):
    global ok, fail
    if c:
        ok += 1
    else:
        fail += 1
        print("FAIL:", msg)


def point(t, hs=None, tot=None, hml=None, aml=None, **extra):
    pt = dict(extra)
    for k, v in (("hs", hs), ("tot", tot), ("hml", hml), ("aml", aml)):
        if v is not None:
            pt[k] = v
    return [t, pt]


def game(date, books):
    return {"date": date, "home": "H", "away": "A", "books": books}


def series(first, later):
    return [point("2026-12-10T12:00:00Z", **first), point("2026-12-11T16:00:00Z", **later)]


# The history window: two games already started, one still ahead. A book the
# file does not track (an ESPN fallback) is not an opener we keep.
DK = series({"hs": -3, "tot": 43.5, "hml": -150, "aml": 130}, {"hs": -6, "tot": 41, "hml": -220, "aml": 180})
FD = series({"hs": -3.5, "tot": 44, "hml": -155, "aml": 134}, {"hs": -4, "tot": 44.5, "hml": -160, "aml": 138})
HR = series({"hs": -2.5, "tot": 43, "hml": -145, "aml": 125}, {"hs": -3, "tot": 42, "hml": -150, "aml": 130})
HIST = {
    "v": 1, "league": "nfl", "updated": NOW,
    "games": {
        "started": game("2026-12-11T17:00:00Z", {"draftkings": DK, "fanduel": FD, "hardrockbet": HR, "espn-other": DK}),
        "yesterday": game("2026-12-10T00:20:00Z", {"draftkings": DK, "fanduel": FD}),
        "upcoming": game("2026-12-12T01:00:00Z", {"fanduel": FD, "hardrockbet": HR}),
        "empty": game("2026-12-11T20:00:00Z", {}),
    },
}


def logged(fn):
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        result = fn()
    finally:
        sys.stdout = old
    return result, buf.getvalue()


# --- first recorded value, per book, from the first point (not a later move) ---
fresh, n = LH.update_opens({}, HIST, NOW)
check(n == 7, f"backfill records every book in the window ({n})")
st = fresh["started"]
dk = st["draftkings"]
check(dk == {"hs": -3, "tot": 43.5, "hml": -150, "aml": 130, "t": "2026-12-10T12:00:00Z"},
      f"DraftKings first point, not the later move ({dk})")
check(st["fanduel"]["hs"] == -3.5 and st["fanduel"]["t"] == "2026-12-10T12:00:00Z", "FanDuel first point")
check(st["hardrockbet"]["hs"] == -2.5 and st["hardrockbet"]["aml"] == 125, "Hard Rock Bet first point")
check("espn-other" not in st and set(st) <= set(LH.OPEN_BOOKS), f"only the three books are stored ({sorted(st)})")
check("as" not in st["draftkings"] and "hso" not in st["draftkings"], "prices and the away spread are not stored")

# --- existing entries are never overwritten after the game starts ---
kept = {"hs": -2.5, "tot": 44, "hml": -140, "aml": 120, "t": "2026-12-09T00:00:00Z"}
started_only = {"v": 1, "league": "nfl", "games": {"started": HIST["games"]["started"]}}
frozen, n_frozen = LH.update_opens({"started": {"draftkings": dict(kept)}}, started_only, NOW)
check(n_frozen == 2, f"missing books on a started game are still filled ({n_frozen})")
check(frozen["started"]["draftkings"] == kept, "a stored DraftKings line is not overwritten after the game starts")
check(frozen["started"]["fanduel"]["hs"] == -3.5, "FanDuel is added beside the frozen DraftKings line")

# Write once before the start as well: the first point does not get replaced.
ahead = {"v": 1, "league": "nfl", "games": {"upcoming": HIST["games"]["upcoming"]}}
pre_kept = {"hs": -1, "tot": 41, "hml": -120, "aml": 100, "t": "2026-12-08T00:00:00Z"}
pre, n_pre = LH.update_opens({"upcoming": {"fanduel": dict(pre_kept)}}, ahead, NOW)
check(n_pre == 1 and pre["upcoming"]["fanduel"] == pre_kept, "a stored line is not overwritten before the game starts")
check(pre["upcoming"]["hardrockbet"]["hs"] == -2.5, "a new book is still recorded before the start")

# --- backfill from the current window, and lines already saved stay ---
old = {"draftkings": {"hs": 7, "tot": 51, "hml": 180, "aml": -220, "t": "2026-12-01T18:00:00Z"}}
backfill, n_back = LH.update_opens({"already-pruned": {"draftkings": old}}, HIST, NOW)
check(n_back == 7, f"backfill adds the window and does not recount stored games ({n_back})")
check(set(backfill) >= {"started", "yesterday", "upcoming", "already-pruned"}, f"window games plus older saved games ({sorted(backfill)})")
check("empty" not in backfill, "a game with no book points is not stored")
check(backfill["already-pruned"]["draftkings"] == old, "a game that has left the history file stays in the opens file")
check(backfill["yesterday"]["draftkings"]["hs"] == -3 and "hardrockbet" not in backfill["yesterday"],
      "yesterday's game is backfilled from the books it actually has")
again, n_again = LH.update_opens(backfill, HIST, NOW)
check(n_again == 0 and again == backfill, "a second pass adds nothing and changes nothing")

# A partial first point (moneyline only, the UFC shape) keeps just those fields.
ml_hist = {"v": 1, "games": {"b1": game("2026-12-12T03:00:00Z", {"draftkings": [point("2026-12-11T01:00:00Z", hml=-150, aml=130)]})}}
ml, n_ml = LH.update_opens({}, ml_hist, NOW)
check(n_ml == 1 and ml["b1"]["draftkings"] == {"aml": 130, "hml": -150, "t": "2026-12-11T01:00:00Z"},
      f"a moneyline-only first point stores those fields ({ml.get('b1')})")
check(LH.first_recorded_line([["2026-12-11T01:00:00Z", {}]]) is None, "a first point with no line is skipped")
check(LH.first_recorded_line("nope") is None and LH.first_recorded_line([]) is None, "a bad series is skipped")

# --- missing / malformed history is a no-op ---
with tempfile.TemporaryDirectory() as tmp:
    opens_path = os.path.join(tmp, "pages", "opens-nfl.json")
    hist_path = os.path.join(tmp, "history", "nfl.json")
    os.makedirs(os.path.dirname(opens_path))
    prior = {"kept": {"draftkings": kept}}
    with open(opens_path, "w", encoding="utf-8") as fh:
        json.dump(prior, fh, sort_keys=True, separators=(",", ":"))
    before = open(opens_path, encoding="utf-8").read()

    n_miss, log_miss = logged(lambda: LH.persist_opens(hist_path, opens_path, NOW, league="nfl", hist=HIST))
    check(n_miss == 0 and open(opens_path, encoding="utf-8").read() == before, "missing history does not change the opens file")
    check("history missing" in log_miss, f"missing history logs a line ({log_miss.strip()})")

    os.makedirs(os.path.dirname(hist_path))
    with open(hist_path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    n_bad, log_bad = logged(lambda: LH.persist_opens(hist_path, opens_path, NOW, league="nfl", hist=HIST))
    check(n_bad == 0 and open(opens_path, encoding="utf-8").read() == before, "malformed history does not change the opens file")
    check("history malformed" in log_bad, f"malformed history logs a line ({log_bad.strip()})")

    with open(hist_path, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "games": []}, fh)
    n_shape, log_shape = logged(lambda: LH.persist_opens(hist_path, opens_path, NOW, league="nfl", hist=HIST))
    check(n_shape == 0 and open(opens_path, encoding="utf-8").read() == before, "a history file with the wrong shape is a no-op")
    check("history malformed" in log_shape, "wrong shape is logged as malformed")

    with open(opens_path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    broken = open(opens_path, encoding="utf-8").read()
    with open(hist_path, "w", encoding="utf-8") as fh:
        json.dump(HIST, fh)
    n_opens, log_opens = logged(lambda: LH.persist_opens(hist_path, opens_path, NOW, league="nfl", hist=HIST))
    check(n_opens == 0 and open(opens_path, encoding="utf-8").read() == broken, "an unreadable opens file is left untouched")
    check("openers file unreadable" in log_opens, f"unreadable opens file logs a line ({log_opens.strip()})")

    # Valid history on disk, plus an in-memory game the file is about to prune.
    disk = {"v": 1, "league": "nfl", "games": {"yesterday": HIST["games"]["yesterday"]}}
    with open(hist_path, "w", encoding="utf-8") as fh:
        json.dump(disk, fh)
    os.remove(opens_path)
    mem = {"v": 1, "league": "nfl", "games": {"yesterday": HIST["games"]["yesterday"], "started": HIST["games"]["started"]}}
    n_mem, log_mem = logged(lambda: LH.capture_before_prune(os.path.dirname(hist_path), "nfl", mem, NOW))
    written = os.path.join(os.path.dirname(os.path.dirname(hist_path)), "pages", "opens-nfl.json")
    check(n_mem == 5 and os.path.isfile(written), f"capture writes pages/opens-nfl.json before prune ({n_mem}, {log_mem.strip()})")
    saved = json.load(open(written, encoding="utf-8"))
    check("started" in saved and saved["started"]["draftkings"]["hs"] == -3, "the in-memory game about to be pruned is captured")
    check(saved["yesterday"]["fanduel"]["hs"] == -3.5, "the game still on disk is captured from the same pass")
    first_bytes = open(written, encoding="utf-8").read()
    n_second, _ = logged(lambda: LH.capture_before_prune(os.path.dirname(hist_path), "nfl", mem, NOW))
    check(n_second == 0 and open(written, encoding="utf-8").read() == first_bytes, "a second capture does not rewrite the file")

# The build records openers before prune, and the page builder never reads the file.
def src(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        return fh.read()

for label, name in (("build_data", "scripts/build_data.py"), ("ufc", "scripts/ufc.py")):
    text = src(name)
    cap = text.find("LH.capture_before_prune")
    prune_at = text.find("LH.prune", cap if cap != -1 else 0)
    check(cap != -1 and prune_at > cap, f"{label} records openers before prune")
check("opens-" not in src("scripts/seo_pages.py"), "the page builder does not read opener files")
body = "".join(inspect.getsource(fn) for fn in (LH.update_opens, LH.persist_opens, LH.capture_before_prune, LH.first_recorded_line))
check("urlopen" not in body and "ODDS_API" not in body and "the-odds-api" not in body, "recording openers does not call the Odds API")

print(f"opens_test: {ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
