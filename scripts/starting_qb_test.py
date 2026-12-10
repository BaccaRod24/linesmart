#!/usr/bin/env python3
"""NFL starting quarterback selection. No network and no Odds API.

The game summary's passing leader is the season yards leader. These cases are the
ones that leader gets wrong:

  MIN  Kyler Murray leads passing yards; Kirk Cousins is the starter.
  NE   Drake Maye leads passing yards and is Out; Tommy DeVito is the starter.
  PIT  Aaron Rodgers leads passing yards and is off the roster; Mason Rudolph starts.

Run: env -u ODDS_API_KEY python3 scripts/starting_qb_test.py
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.pop("ODDS_API_KEY", None)
import build_data as BD  # noqa: E402

passed = failed = 0


def check(ok, msg):
    global passed, failed
    print(("PASS" if ok else "FAIL"), msg)
    if ok:
        passed += 1
    else:
        failed += 1


def athlete(pid, name, injuries=None, status=None):
    row = {"id": str(pid), "displayName": name, "position": {"abbreviation": "QB"}, "injuries": injuries or []}
    if status:
        row["status"] = status
    return row


def active(pid, name, injuries=None):
    return athlete(pid, name, injuries, {"id": "1", "name": "Active", "type": "active", "abbreviation": "Active"})


def depth(*qbs):
    return {"depthchart": [{"id": "1", "name": "3WR 1TE", "positions": {
        "lde": {"athletes": [{"id": "1", "displayName": "Not A QB"}]},
        "qb": {"athletes": list(qbs)},
    }}]}


def roster(*groups):
    """groups are (group name, athletes)."""
    return {"athletes": [{"position": name, "items": list(items)} for name, items in groups]}


def leaders(*rows):
    """rows are (id, displayValue)."""
    return {"id": "0", "name": "TOTAL", "categories": [
        {"name": "passingLeader", "displayName": "Passing Leader", "leaders": [
            {"displayValue": value, "value": 1, "athlete": {"$ref": f"http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/athletes/{pid}?lang=en&region=us"}}
            for pid, value in rows
        ]},
        {"name": "rushingLeader", "leaders": []},
    ]}


def ref(pid):
    return {"$ref": f"http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/athletes/{pid}"}


NFL = next(l for l in BD.LEAGUES if l["key"] == "nfl")
OUT = [{"status": "Out"}]
IR = [{"status": "Injured Reserve"}]

# ---------- parsers
min_depth = depth(athlete("14880", "Kirk Cousins"), athlete("3917315", "Kyler Murray"))
check([a["displayName"] for a in BD.depth_chart_qbs(min_depth)] == ["Kirk Cousins", "Kyler Murray"], "depth chart keeps QB order and skips other positions")
min_roster = roster(("offense", [active("14880", "Kirk Cousins"), active("3917315", "Kyler Murray")]))
rq = BD.parse_roster_qbs(min_roster)
check(rq["14880"]["active"] and rq["14880"]["player"] == "Kirk Cousins", "offense QB is on the active roster")
ps = BD.parse_roster_qbs(roster(("practiceSquad", [athlete("2574511", "Brandon Allen", status={"type": "practice-squad", "name": "Practice Squad"})])))
check(ps["2574511"]["active"] is False, "practice-squad QB is not on the active roster")
parsed = BD.parse_passing_leaders(leaders(("3917315", "100/154, 1022 YDS, 5 TD, 3 INT"), ("14880", "94/140, 1010 YDS, 5 TD, 4 INT")))
check([p["id"] for p in parsed] == ["3917315", "14880"] and parsed[0]["rank"] == 1 and parsed[1]["value"].startswith("94/140"), "passingLeader rank and stat line come from the core payload")
check(BD.parse_roster_qbs({"not": "a roster"}) is None, "a payload that is not a roster does not look like an empty roster")
check(BD.passing_prop_ids([
    {"type": {"name": "Total Passing Yards (incl. overtime)"}, "athlete": ref("14880")},
    {"type": {"name": "Total Passing Yards (incl. overtime)"}, "athlete": ref("14880")},
    {"type": {"name": "Total Rushing Yards"}, "athlete": ref("9")},
    {"type": {"name": "Total Passing Yards"}, "athlete": ref("4240391")},
]) == ["14880", "4240391"], "passing-yards props keep the first id per athlete")

# ---------- MIN: healthy backup leads passing yards; Cousins is the starter
min_pass = BD.label_passers(parsed, BD.depth_chart_qbs(min_depth), rq, [
    {"teamId": "16", "id": "3917315", "player": "Kyler Murray", "cat": "Passing Yards"},
], "16")
min_qb = BD.pick_starting_qb(BD.depth_chart_qbs(min_depth), rq, min_pass, [], None, "16")
check(min_qb["player"] == "Kirk Cousins" and min_qb["id"] == "14880" and min_qb["source"] == "depth", f"MIN starter is Cousins ({min_qb})")
check(min_qb["value"].startswith("94/140") and "1022" not in min_qb["value"], "MIN starter keeps Cousins' season line, not Murray's")
check(min_pass[0]["player"] == "Kyler Murray" and min_pass[0]["rank"] == 1 and min_pass[1]["player"] == "Kirk Cousins", "MIN ranked passers stay in yards order")

# ---------- NE: season leader is Out; DeVito is the healthy backup
ne_depth = depth(
    athlete("4431452", "Drake Maye", OUT),
    athlete("4240391", "Tommy DeVito"),
)
ne_roster = BD.parse_roster_qbs(roster(("offense", [
    active("4431452", "Drake Maye", OUT),
    active("4240391", "Tommy DeVito"),
])))
ne_pass = BD.parse_passing_leaders(leaders(("4431452", "181/276, 2330 YDS, 18 TD, 11 INT"), ("4240391", "52/79, 585 YDS, 5 TD, 2 INT")))
ne_labeled = BD.label_passers(ne_pass, BD.depth_chart_qbs(ne_depth), ne_roster, [], "17")
ne_inj = [{"player": "Drake Maye", "id": "4431452", "status": "Out", "pos": "QB"}]
ne_qb = BD.pick_starting_qb(BD.depth_chart_qbs(ne_depth), ne_roster, ne_labeled, ne_inj, None, "17")
check(ne_qb["player"] == "Tommy DeVito" and ne_qb["id"] == "4240391", f"NE starter is DeVito, not the Out leader ({ne_qb and ne_qb.get('player')})")
check(ne_qb["value"].startswith("52/79"), "NE starter uses DeVito's season line")

# ---------- PIT: season leader is off the roster
pit_depth = depth(athlete("3116407", "Mason Rudolph"), athlete("4429955", "Will Howard"))
pit_roster = BD.parse_roster_qbs(roster(("offense", [active("3116407", "Mason Rudolph"), active("4429955", "Will Howard")])))
pit_pass = BD.parse_passing_leaders(leaders(("8439", "220/361, 2241 YDS, 16 TD, 6 INT"), ("3116407", "30/48, 430 YDS, 2 TD, 1 INT")))
pit_labeled = BD.label_passers(pit_pass, BD.depth_chart_qbs(pit_depth), pit_roster, [
    {"teamId": "23", "id": "8439", "player": "Aaron Rodgers", "cat": "Passing Yards"},
], "23")
pit_qb = BD.pick_starting_qb(BD.depth_chart_qbs(pit_depth), pit_roster, pit_labeled, [], ["8439", "3116407"], "23")
check(pit_qb["player"] == "Mason Rudolph" and pit_qb["id"] == "3116407" and pit_qb["source"] == "depth", f"PIT starter is Rudolph ({pit_qb and pit_qb.get('player')})")
check(pit_labeled[0]["player"] == "Aaron Rodgers" and pit_labeled[0]["id"] == "8439", "PIT keeps Rodgers on the ranked passer list")
check(all(p["player"] != "Aaron Rodgers" for p in [pit_qb]), "Rodgers is not selected")

# A practice-squad name listed ahead of the starter does not win.
ps_depth = depth(athlete("2574511", "Brandon Allen"), athlete("4240391", "Tommy DeVito"))
ps_roster = BD.parse_roster_qbs(roster(
    ("offense", [active("4240391", "Tommy DeVito")]),
    ("practiceSquad", [athlete("2574511", "Brandon Allen", status={"type": "practice-squad", "name": "Practice Squad"})]),
))
ps_qb = BD.pick_starting_qb(BD.depth_chart_qbs(ps_depth), ps_roster, [], [], None, "17")
check(ps_qb["player"] == "Tommy DeVito", f"practice-squad QB is skipped ({ps_qb and ps_qb.get('player')})")

# Depth chart missing: the passing-yards prop QB who is active and healthy is the fallback.
# Rodgers has the prop and the yards lead, and he is not on the roster.
fallback = BD.pick_starting_qb([], pit_roster, pit_labeled, [], ["8439", "3116407"], "23")
check(fallback["player"] == "Mason Rudolph" and fallback["source"] == "prop", f"prop fallback skips the off-roster passer ({fallback and fallback.get('player')})")
ne_fallback = BD.pick_starting_qb([], ne_roster, ne_labeled, ne_inj, ["4431452", "4240391"], "17")
check(ne_fallback["player"] == "Tommy DeVito" and ne_fallback["source"] == "prop", f"prop fallback skips the Out passer ({ne_fallback and ne_fallback.get('player')})")

# ---------- attach: URLs, no Odds API, no prop fetch when the depth chart works, errors don't raise
check(BD.nfl_season_year(dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)) == 2026, "December 2026 is the 2026 season")
check(BD.nfl_season_year(dt.datetime(2027, 1, 15, 18, tzinfo=dt.timezone.utc)) == 2026, "January still belongs to the previous season")
check(BD.nfl_season_year(dt.datetime(2027, 3, 2, tzinfo=dt.timezone.utc)) == 2027, "March starts the next season label")

SEEN = []


def fetch(url):
    SEEN.append(url)
    if "the-odds-api" in url or "apiKey" in url or "propBets" in url:
        raise AssertionError(url)
    if url.endswith("/teams/16/depthcharts"):
        return min_depth
    if url.endswith("/teams/16/roster"):
        return min_roster
    if url.endswith("/teams/16/leaders"):
        return leaders(("3917315", "100/154, 1022 YDS, 5 TD, 3 INT"), ("14880", "94/140, 1010 YDS, 5 TD, 4 INT"))
    if url.endswith("/teams/17/depthcharts"):
        return ne_depth
    if url.endswith("/teams/17/roster"):
        return roster(("offense", [active("4431452", "Drake Maye", OUT), active("4240391", "Tommy DeVito")]))
    if url.endswith("/teams/17/leaders"):
        return leaders(("4431452", "181/276, 2330 YDS, 18 TD, 11 INT"), ("4240391", "52/79, 585 YDS, 5 TD, 2 INT"))
    raise OSError(f"unexpected {url}")


game = {"id": "401873109", "home": {"id": "17"}, "away": {"id": "16"}}
details = {"401873109": {"leaders": [
    {"teamId": "16", "cat": "Passing Yards", "player": "Kyler Murray", "id": "3917315", "value": "1022"},
    {"teamId": "17", "cat": "Passing Yards", "player": "Drake Maye", "id": "4431452", "value": "2330"},
], "injuries": {"17": [{"player": "Drake Maye", "id": "4431452", "status": "Out", "pos": "QB"}]}}}
rep = BD.attach_starting_qbs(NFL, [game], details, fetch=fetch, season=2026)
starter = (details["401873109"].get("startingQB") or {}).get("16")
home_qb = (details["401873109"].get("startingQB") or {}).get("17")
check(rep["starters"] == 2 and starter and starter["player"] == "Kirk Cousins" and home_qb and home_qb["player"] == "Tommy DeVito",
      f"attach stores Cousins and DeVito ({starter and starter.get('player')}, {home_qb and home_qb.get('player')})")
check((details["401873109"].get("passers") or {}).get("16", [{}])[0].get("player") == "Kyler Murray", "attach keeps ranked passers")
want_leaders = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/types/2/teams/16/leaders"
want_depth = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/16/depthcharts"
check(want_leaders in SEEN and want_depth in SEEN, f"leaders and depth-chart URLs ({[u for u in SEEN if '16' in u]})")
check(not any("the-odds-api" in u or "apiKey" in u or "propBets" in u for u in SEEN), "no Odds API call and no prop fetch when the depth chart works")
check(rep["failed"] == 0, f"both teams resolved ({rep})")

blown = {"id": "g", "home": {"id": "23"}, "away": {"id": "16"}}
blown_details = {"g": {"leaders": [], "injuries": {}}}


def down(_url):
    raise ConnectionError("network down")


rep2 = BD.attach_starting_qbs(NFL, [blown], blown_details, fetch=down, season=2026)
check(rep2["starters"] == 0 and "startingQB" not in blown_details["g"] and rep2["failed"] == 2, f"every fetch failing leaves the detail alone ({rep2})")
check(BD.attach_starting_qbs(next(l for l in BD.LEAGUES if l["key"] == "nba"), [game], details, fetch=down)["teams"] == 0, "non-NFL leagues are not fetched")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
