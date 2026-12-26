"""Offline tests for the paid Odds API upgrade: budget/throttle (odds_budget.py), Hard Rock + FanDuel + DraftKings game-line pull,
props pull + parse (odds_props.py), props merge next to DraftKings (props.py), key scrubbing, apply-odds merge.
Never calls The Odds API: every request goes to a fake `get`. Usage: env -u ODDS_API_KEY python3 scripts/odds_paid_test.py"""
import datetime as dt, json, os, sys, tempfile, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.pop("ODDS_API_KEY", None)
import odds_budget as OB, odds_props as OP, props as PR, line_history as LH
import build_data as BD

fails = []
def check(ok, msg, tag="paid"):
    print(f"{'PASS' if ok else 'FAIL'} {tag}: {msg}")
    if not ok: fails.append(f"{tag}: {msg}")
UTC = dt.timezone.utc
T = lambda *a: dt.datetime(*a, tzinfo=UTC)

# ================================================================ throttle (odds_budget.plan)
s, e = OB.cycle_bounds(T(2026, 10, 26, 15), 26)
check(s == T(2026, 10, 26) and e == T(2026, 11, 26), f"cycle 26th->26th: {s} {e}", "budget")
s, e = OB.cycle_bounds(T(2026, 11, 3), 26)
check(s == T(2026, 10, 26) and e == T(2026, 11, 26), "before the billing day -> previous month's cycle", "budget")
s, e = OB.cycle_bounds(T(2027, 2, 10), 31)
check(s == T(2027, 1, 31) and e == T(2027, 2, 28), f"billing day 31 clamps to Feb 28: {s} {e}", "budget")
s, e = OB.cycle_bounds(T(2026, 12, 30), 26)
check(s == T(2026, 12, 26) and e == T(2027, 1, 26), "December rolls into January", "budget")

now = T(2026, 10, 26, 16)   # day 0 of the cycle (30.33 days left)
p = OB.plan(100000, 0, now, games_per_run=27, props_per_run=40, floor=300)
check(p["level"] == "full" and p["gameInterval"] == 30 and p["props"], f"fresh plan -> full {p['allowancePerDay']}/day", "budget")
check(p["needGamesPerDay"] == 1296 and p["needPropsPerDay"] == 480, "need = 27x48 games + 40x12 props per day", "budget")
# halfway through the month with 55K of the 80K budget used: 24.7K left / 15.3 days = 1612/day < 1296+480 -> props off
mid = T(2026, 11, 10, 16)
p = OB.plan(45000, 55000, mid, games_per_run=27, props_per_run=40, floor=300)
check(p["level"] == "no-props" and p["gameInterval"] == 30 and not p["props"], f"behind pace -> step 1: props paused ({p['reason']})", "budget")
p = OB.plan(30000, 70000, mid, games_per_run=27, props_per_run=40, floor=300)   # 9.7K / 15.3d = 634/day -> 27*1440/i <= 634 -> 90 min
check(p["level"] == "slow-games" and p["gameInterval"] == 90 and not p["props"], f"far behind -> step 2: game lines every {p['gameInterval']} min", "budget")
p = OB.plan(21000, 79000, mid, games_per_run=27, props_per_run=40, floor=300)  # 700 left -> 46/day -> slowest step
check(p["level"] == "slow-games" and p["gameInterval"] == 360, "nearly out -> slowest step (6 h)", "budget")
p = OB.plan(20100, 79900, mid, games_per_run=27, props_per_run=40, floor=300)
check(p["level"] == "stop" and not p["props"] and p["gameInterval"] is None, "budget minus floor exhausted -> stop", "budget")
p = OB.plan(250, 10000, mid, games_per_run=27, props_per_run=40, floor=300)
check(p["level"] == "stop", "remaining below the floor (even if 'used' looks low) -> stop", "budget")
check(OB.plan(None, None, now, games_per_run=27)["level"] == "stop", "unknown balance -> stop (no blind spending)", "budget")
p = OB.plan(100000, None, now, games_per_run=27, props_per_run=40)
check(p["level"] == "full" and p["used"] is None, "used header missing -> derived from plan size", "budget")
p = OB.plan(50000, 50000, T(2026, 11, 25, 23, 30), games_per_run=27, props_per_run=40)
check(p["level"] == "full" and p["daysLeft"] == round(1 / 24, 2), "last hour of the cycle: days_left floored at 1h, plenty left -> full", "budget")
check(OB.plan(100000, 0, now, games_per_run=0, props_per_run=0)["level"] == "full", "no events anywhere -> full (costs 0)", "budget")
check(OB.due(None, 30, now) and OB.due("2026-10-26T15:30:00+00:00", 30, now) and not OB.due("2026-10-26T15:45:00Z", 30, now),
      "30-min gate: missing stamp or 30 min is due; 15 min is not", "budget")
check(OB.due("2026-10-26T15:35:00Z", 30, now) and not OB.due("2026-10-26T15:36:00Z", 30, now),
      "30-min gate: due at 25 min, not at 24", "budget")
check(OB.due("2026-10-26T15:02:00Z", 60, now) and not OB.due("2026-10-26T15:03:00Z", 60, now),
      "60-min gate keeps 2 min slack (due at 58, not at 57)", "budget")
check(OB.due("2026-10-26T14:02:00Z", 120, now) and not OB.due("2026-10-26T14:03:00Z", 120, now),
      "120-min props cadence keeps 2 min slack", "budget")
# Delayed refresh (2026-12-13): the :45 run pulled at 02:49:02Z, and the :15 run checked at 03:15:22Z.
check(OB.due("2026-12-14T02:49:02Z", 30, T(2026, 12, 14, 3, 15, 22)),
      "incident: last 02:49:02Z, now 03:15:22Z -> due", "gate")
check(OB.due("2026-12-14T03:15:30Z", 30, T(2026, 12, 14, 3, 45, 20)),
      "normal: last 03:15:30Z, now 03:45:20Z -> due", "gate")
check(not OB.due("2026-12-14T03:15:30Z", 30, T(2026, 12, 14, 3, 20, 31)),
      "quick follow-up: last 03:15:30Z, now 03:20:31Z -> not due", "gate")
check(not OB.due("2026-12-14T03:15:30Z", 30, T(2026, 12, 14, 3, 40, 0))
      and OB.due("2026-12-14T03:15:30Z", 30, T(2026, 12, 14, 3, 45, 20)),
      "early run: last 03:15:30Z, now 03:40:00Z -> not due (the 03:45:20Z run is the one pull in that cycle)", "gate")
check(OB.due("2026-12-14T02:55:00Z", 30, T(2026, 12, 14, 3, 16, 0))
      and not OB.due("2026-12-14T03:00:00Z", 30, T(2026, 12, 14, 3, 16, 0)),
      "next :45 would be 50 min stale -> due; exactly 45 min is not", "gate")
# Same clocks as the normal due case, on a stretched step. Old rule: due at interval-2, not sooner.
check(not OB.due("2026-12-14T03:15:30Z", 60, T(2026, 12, 14, 3, 45, 20))
      and not OB.due("2026-12-14T02:49:02Z", 60, T(2026, 12, 14, 3, 15, 22))
      and OB.due("2026-12-14T02:47:20Z", 60, T(2026, 12, 14, 3, 45, 20))
      and not OB.due("2026-12-14T02:48:20Z", 60, T(2026, 12, 14, 3, 45, 20)),
      "stretched 60 min cadence unchanged: 29m50s and the incident gap are not due; 58 min is, 57 min is not", "gate")
check(OB.detect_reset(70000, 12) and not OB.detect_reset(10, 40) and not OB.detect_reset(None, 5), "reset = used counter went down", "budget")
# 2026-12-25 evening ET: calendar cycle rolls at 00:00 UTC on the 26th (7:00 PM ET on the 25th)
# while the Odds API used counter is still the old cycle's total. games_per_run=18, props_per_run=47.3
# matches the committed 00:45 UTC quota reason (allowance 1145/day < 1432 needed).
ROLL_GAMES, ROLL_PROPS = 18, 47.3
before_roll = OB.plan(55781, 44219, T(2026, 12, 25, 23, 45, 20), games_per_run=ROLL_GAMES, props_per_run=ROLL_PROPS,
                      prev_used=44167, prev_now="2026-12-25T23:15:25Z")
check(before_roll["level"] == "full" and before_roll["props"] and before_roll["budgetLeft"] == 35481
      and before_roll["daysLeft"] == round(1 / 24, 2) and not before_roll["awaitingReset"],
      f"before rollover 23:45Z: {before_roll['level']} budget_left {before_roll['budgetLeft']} days {before_roll['daysLeft']} allowance {before_roll['allowancePerDay']} props {before_roll['props']}", "budget")
held = OB.plan(55763, 44237, T(2026, 12, 26, 0, 15, 23), games_per_run=ROLL_GAMES, props_per_run=ROLL_PROPS,
               prev_used=44219, prev_now="2026-12-25T23:45:20Z")
# Calendar-only pacing (the 00:15Z bug): new cycle end 2027-01-26, 30.99 days, 35463/30.99 = 1144/day.
_cal_start, _cal_end = OB.cycle_bounds(T(2026, 12, 26, 0, 15, 23), 26)
_cal_days = (_cal_end - T(2026, 12, 26, 0, 15, 23)).total_seconds() / 86400
_cal_left = min(55763, 80000 - 44237) - 300
_cal_allow = _cal_left / _cal_days
check(_cal_left == 35463 and round(_cal_days, 2) == 30.99 and round(_cal_allow) == 1144
      and _cal_allow < before_roll["needGamesPerDay"] + before_roll["needPropsPerDay"],
      f"calendar-only 00:15Z math pauses props: budget_left {_cal_left} days {round(_cal_days, 2)} allowance {round(_cal_allow)}", "budget")
check(held["level"] == "full" and held["props"] and held["awaitingReset"] and held["budgetLeft"] == 35463
      and held["daysLeft"] == round(1 / 24, 2) and held["cycleEnd"].startswith("2026-12-26"),
      f"00:15Z waits for used drop: {held['level']} budget_left {held['budgetLeft']} days {held['daysLeft']} allowance {held['allowancePerDay']} props {held['props']}", "budget")
held_later = OB.plan(55745, 44255, T(2026, 12, 26, 0, 45, 40), games_per_run=ROLL_GAMES, props_per_run=ROLL_PROPS,
                     prev_used=44237, prev_now="2026-12-26T00:15:23Z", awaiting_reset=True)
check(held_later["level"] == "full" and held_later["props"] and held_later["awaitingReset"]
      and held_later["budgetLeft"] == 35445 and held_later["daysLeft"] == round(1 / 24, 2),
      f"00:45Z still waiting: {held_later['level']} budget_left {held_later['budgetLeft']} allowance {held_later['allowancePerDay']}", "budget")
# Recovery with no previous stamp: old used count cannot belong to a cycle that started 15 min ago.
recovered = OB.plan(55763, 44237, T(2026, 12, 26, 0, 15, 23), games_per_run=ROLL_GAMES, props_per_run=ROLL_PROPS)
check(recovered["awaitingReset"] and recovered["props"] and recovered["level"] == "full",
      "used count too high for a fresh cycle -> hold previous cycle even without prev stamp", "budget")
low = OB.plan(20100, 79900, T(2026, 12, 26, 0, 15, 23), games_per_run=27, props_per_run=40,
              prev_used=79880, prev_now="2026-12-25T23:45:20Z")
check(low["level"] == "stop" and not low["props"] and low["awaitingReset"],
      "credits really low at a delayed reset still stop", "budget")
low_mid = OB.plan(30000, 70000, T(2026, 11, 10, 16), games_per_run=27, props_per_run=40, floor=300,
                  prev_used=69980, prev_now="2026-11-10T15:45:00Z")
check(low_mid["level"] == "slow-games" and low_mid["gameInterval"] == 90 and not low_mid["awaitingReset"],
      "mid-cycle low credits still slow game lines", "budget")
after_reset = OB.plan(99970, 30, T(2026, 12, 26, 1, 15, 0), games_per_run=ROLL_GAMES, props_per_run=ROLL_PROPS,
                      prev_used=44273, prev_now="2026-12-26T00:45:40Z", awaiting_reset=True)
check(after_reset["level"] == "full" and after_reset["props"] and not after_reset["awaitingReset"]
      and after_reset["cycleEnd"].startswith("2027-01-26") and after_reset["daysLeft"] > 30,
      f"used drop starts the new cycle: days {after_reset['daysLeft']} end {after_reset['cycleEnd']}", "budget")
rows, tot = OB.monthly_estimate(props=[("NBA", 4, 7.2, 18), ("NFL", 5, 16 / 7, 18)])
check(round(rows[0][1]) == 39398 and 55000 < tot < 80000, f"old 36h props math still sums under 80K ({tot:.0f})", "budget")
cm = OP.credit_model()
check(round(cm["oldPerDay"], 2) == 724.11 and round(cm["extraPerDay"], 2) == 506.51, f"extra credits/day {cm['extraPerDay']:.2f}", "budget")
check(round(cm["extraPerMonth"]) == 15398 and round(rows[0][1] + cm["perMonth"]) == 76810, f"new month {rows[0][1] + cm['perMonth']:.0f}", "budget")
check(70000 < rows[0][1] + cm["perMonth"] < 80000, "split cadence stays inside the 80K budget", "budget")

# ================================================================ key scrubbing
K = "sekret+Key/123"
msg = BD.scrub(f"HTTP 401 for https://api.the-odds-api.com/v4/sports/?apiKey={urllib.parse.quote(K)}&x=1 key={K}", K)
check(K not in msg and urllib.parse.quote(K) not in msg and "apiKey=***" in msg, f"scrub: {msg}", "scrub")
check("abc" not in BD.scrub("…?apiKey=abc&regions=us", None), "scrub masks apiKey= even without the key", "scrub")

# ================================================================ game lines: Hard Rock + FanDuel + DraftKings in ONE request
L = {l["key"]: l for l in BD.LEAGUES}
games = [dict(id="501", date="2026-10-27T00:15Z", state="pre", home=dict(name="Kansas City Chiefs", abbr="KC"), away=dict(name="Washington Commanders", abbr="WSH")),
         dict(id="502", date="2026-10-26T17:00Z", state="in", home=dict(name="Buffalo Bills", abbr="BUF"), away=dict(name="Miami Dolphins", abbr="MIA"))]
def bk(key, ml, sp, tot):
    return dict(key=key, last_update="2026-10-26T15:00:00Z", markets=[
        dict(key="h2h", outcomes=[dict(name="Kansas City Chiefs", price=ml[0]), dict(name="Washington Commanders", price=ml[1])]),
        dict(key="spreads", outcomes=[dict(name="Kansas City Chiefs", price=-110, point=sp), dict(name="Washington Commanders", price=-110, point=-sp)]),
        dict(key="totals", outcomes=[dict(name="Over", price=-108, point=tot), dict(name="Under", price=-112, point=tot)])])
EV = [dict(id="ev1", commence_time="2026-10-27T00:15:00Z", home_team="Kansas City Chiefs", away_team="Washington Commanders",
           bookmakers=[bk("hardrockbet", (-190, 160), -4.0, 47.5), bk("fanduel", (-180, 152), -3.5, 48.0), bk("draftkings", (-185, 155), -3.5, 47.5), bk("betmgm", (-200, 170), -4.5, 47.0)])]
urls = []
def fake_get(url):
    urls.append(url)
    if "/odds/" in url: return EV, {"x-requests-remaining": "99970", "x-requests-used": "30", "x-requests-last": "3"}
    raise AssertionError(url)
BD.get = fake_get
pull = dict(key=K, remaining=100000, used=0, spent=0, pulled=[], skipped=[], errors=[], due={"nfl"}, floor=300, cap=250)
entry, msg = BD.odds_pull_league(L["nfl"], games, pull, "2026-10-26T16:00:00Z")
q = urllib.parse.parse_qs(urllib.parse.urlparse(urls[-1]).query)
check(q["bookmakers"] == ["hardrockbet,fanduel,draftkings"] and q["markets"] == ["h2h,spreads,totals"] and "commenceTimeTo" in q, f"one request, three books: {sorted(q)}", "games")
check(len(q["bookmakers"][0].split(",")) <= 10, "<= 10 bookmakers = 1 region (v4 docs): cost = 3 markets x 1", "games")
g = entry["games"]["501"]
check(set(g["lines"]) == {"hardrockbet", "fanduel", "draftkings"} and g["line"] == g["lines"]["hardrockbet"], "three books stored (BetMGM dropped); v1 'line' = Hard Rock", "games")
check(g["lines"]["draftkings"]["homeML"] == -185 and g["lines"]["draftkings"]["awayML"] == 155 and g["lines"]["draftkings"]["overOdds"] == -108, "DraftKings prices parsed", "games")
check(g["lines"]["fanduel"]["homeML"] == -180 and g["lines"]["fanduel"]["homeSpread"] == -3.5 and g["lines"]["fanduel"]["total"] == 48.0, "FanDuel prices parsed", "games")
check(pull["spent"] == 3 and pull["spentBy"] == {"games": 3} and pull["remaining"] == 99970 and pull["used"] == 30, "still 3 credits for all three books, headers tracked", "games")
pull2 = dict(pull, due={"nba"}, spent=0, pulled=[], skipped=[])
e2, m2 = BD.odds_pull_league(L["nfl"], games, pull2, "t")
check(e2 is None and "not due" in m2 and len(urls) == 1, "interval gate: league not due -> no request", "games")
pull3 = dict(pull, spent=249, pulled=[], skipped=[])
e3, m3 = BD.odds_pull_league(L["nfl"], games, pull3, "t")
check(e3 is None and "cap" in m3 and len(urls) == 1, "per-run cap stops the request", "games")
pull4 = dict(pull, remaining=301, spent=0, pulled=[], skipped=[])
e4, m4 = BD.odds_pull_league(L["nfl"], games, pull4, "t")
check(e4 is None and len(urls) == 1, "reserve floor stops the request", "games")
def boom(url): raise RuntimeError(f"HTTP Error 401 for {url}")
BD.get = boom
pull5 = dict(pull, spent=0, pulled=[], skipped=[], errors=[])
e5, m5 = BD.odds_pull_league(L["nfl"], games, pull5, "t")
check(e5 is None and K not in m5 and urllib.parse.quote(K) not in m5 and pull5["errors"] == ["nfl"], f"error message scrubbed: {m5[:90]}", "games")
check(L["ufc"].get("odds_books") == "hardrockbet" and BD.ODDS_MMA is False, "UFC untouched: ODDS_MMA off, Hard Rock only if ever enabled", "games")

# apply: fresh game gets both books (overriding ESPN's FanDuel copy), started game gets stale markers; v1 cache still works
cache = dict(v=1, leagues={"nfl": dict(entry, games=dict(entry["games"], **{"502": dict(date=games[1]["date"], lines=g["lines"])}))})
gs = [dict(x, books={"fanduel": dict(homeML=-999, source="ESPN (FanDuel)")}) for x in games]
fresh, stale = BD.apply_cached_odds(L["nfl"], gs, cache, T(2026, 10, 26, 16))
check(fresh == 1 and stale == 1 and gs[0]["books"]["fanduel"]["homeML"] == -180 and gs[0]["books"]["fanduel"]["source"] == "The Odds API", "fresh: FanDuel from the Odds API", "apply")
check(gs[1]["books"]["hardrockbet"]["stale"] and gs[1]["books"]["fanduel"]["stale"] and "homeML" not in gs[1]["books"]["fanduel"], "started: stale markers, no numbers", "apply")
# DraftKings: paid prices replace ESPN's numbers but keep ESPN's opening line; ESPN fallback when the pull lacks DraftKings
espn_dk = dict(homeML=-170, awayML=145, homeMLOpen=-160, awayMLOpen=135, homeSpreadOpen=-3.0, totalOpen=46.5, homeSpread=-3.5, source="ESPN (DraftKings)", provider="DraftKings")
gs = [dict(x, books={"draftkings": dict(espn_dk)}) for x in games]
BD.apply_cached_odds(L["nfl"], gs, cache, T(2026, 10, 26, 16))
d0 = gs[0]["books"]["draftkings"]
check(d0["homeML"] == -185 and d0["source"] == "The Odds API" and d0["asOf"] == entry["pulledAt"], "fresh: DraftKings prices from the Odds API", "apply")
check(d0["homeMLOpen"] == -160 and d0["totalOpen"] == 46.5 and d0["openSource"] == "ESPN (DraftKings)", "ESPN opening line kept on the paid DraftKings entry", "apply")
check(gs[1]["books"]["draftkings"] == espn_dk, "started game: ESPN DraftKings entry left as it was", "apply")
nodk = dict(v=1, leagues={"nfl": dict(entry, games={"501": dict(entry["games"]["501"], lines={k: v for k, v in g["lines"].items() if k != "draftkings"})})})
gs = [dict(games[0], books={"draftkings": dict(espn_dk)})]
BD.apply_cached_odds(L["nfl"], gs, nodk, T(2026, 10, 26, 16))
check(gs[0]["books"]["draftkings"] == espn_dk and gs[0]["books"]["hardrockbet"]["source"] == "The Odds API", "pull without DraftKings: ESPN DraftKings fallback", "apply")
snap = LH.snapshot_from_games([dict(games[0], books={"draftkings": d0})])
check(snap["501"]["open"]["draftkings"] and snap["501"]["bt"]["draftkings"] == entry["pulledAt"], "line history: paid DraftKings point at pull time, ESPN open kept", "apply")
v1 = dict(v=1, leagues={"nfl": dict(pulledAt="2026-10-25T15:10:00Z", games={"501": dict(date=games[0]["date"], line=dict(homeML=-150))})})
gs = [dict(games[0], books={})]
BD.apply_cached_odds(L["nfl"], gs, v1, T(2026, 10, 26, 16))
check(gs[0]["books"] == {"hardrockbet": dict(homeML=-150, asOf="2026-10-25T15:10:00Z", source="The Odds API")}, "old v1 cache (Hard Rock only) still applies", "apply")

# ================================================================ run planning (free calls only) with a fake API
def fake_plan_get(evmap, rem="99000", used="1000"):
    def _get(url):
        urls.append(url)
        if "/v4/sports/?" in url: return [], {"x-requests-remaining": rem, "x-requests-used": used}
        for sk, evs in evmap.items():
            if f"/sports/{sk}/events?" in url: return evs, {"x-requests-remaining": rem, "x-requests-used": used, "x-requests-last": "0"}
        return [], {"x-requests-remaining": rem, "x-requests-used": used, "x-requests-last": "0"}
    return _get
nowz = dt.datetime.now(UTC)
soon = (nowz + dt.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"); later = (nowz + dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
urls.clear()
BD.get = fake_plan_get({"americanfootball_nfl": [dict(id="a", commence_time=soon), dict(id="b", commence_time=later)],
                        "basketball_nba": [dict(id="c", commence_time=soon)]})
cache = dict(v=1, leagues={"nba": dict(pulledAt=(nowz - dt.timedelta(minutes=10)).isoformat())}, checks=[])
pull, chk, budget, pev = BD.odds_plan_run(K, ["nfl", "nba", "mlb", "ufc"], cache, None, "t0")
check(all("/events?" in u or "/v4/sports/?" in u for u in urls), "planning makes only free calls (/sports, /events)", "plan")
check(not any("mma" in u for u in urls), "planning never touches MMA while ODDS_MMA is off", "plan")
check(budget["level"] == "full" and budget["gamesPerRun"] == 6 and abs(budget["propsPerRun"] - 14) < 1e-9,
      f"estimates from live events: {budget['gamesPerRun']} game, {budget['propsPerRun']} props credits/run", "plan")
check(pull["due"] == {"nfl"} and "not due" in pull["why"]["nba"] and "no events" in pull["why"]["mlb"], f"due {pull['due']} why {pull['why']}", "plan")
check([e["id"] for e in pev["nfl"]] == ["a", "b"] and [e["id"] for e in pev["nba"]] == ["c"],
      "props candidates: NBA stays 36h; NFL includes the 3-day event (ESPN window)", "plan")
check(cache["quota"]["remaining"] == 99000 and cache["quota"]["level"] == "full", "quota persisted in the cache", "plan")
check(K not in json.dumps(cache) and K not in json.dumps(chk), "key never stored", "plan")
os.environ["ODDS_PAUSE"] = "1"; urls.clear()
pull, chk, budget, pev = BD.odds_plan_run(K, ["nfl"], cache, None, "t1")
check(pull is None and not urls and "paused" in chk["action"], "ODDS_PAUSE=1 kill switch: no calls at all", "plan")
del os.environ["ODDS_PAUSE"]
BD.get = fake_plan_get({}, rem="250", used="99750")
pull, chk, budget, pev = BD.odds_plan_run(K, ["nfl"], dict(v=1, leagues={}, checks=[]), None, "t2")
check(pull is None and budget["level"] == "stop", "below floor -> stop, no paid calls", "plan")
u = dict(v=1, leagues={}, checks=[])
BD.odds_usage_update(u, dict(t="t", used=100, usedAfter=130, spent=30, spentBy=dict(games=18, props=12)))
BD.odds_usage_update(u, dict(t="t2", used=130, usedAfter=133, spent=3, spentBy=dict(games=3)))
check(u["usage"]["games"] == 21 and u["usage"]["props"] == 12 and u["usage"]["runs"] == 2 and u["usage"]["paidRuns"] == 2, "usage tally per cycle", "plan")
BD.odds_usage_update(u, dict(t="t3", used=5, usedAfter=5, spent=0, spentBy={}))
check(u["usage"]["games"] == 0 and u["usage"]["runs"] == 1, "usage resets when the used counter drops", "plan")
held_usage = dict(v=1, leagues={}, checks=[dict(t="2026-12-25T23:45:20Z", used=44219, usedAfter=44237)],
                  quota=dict(t="2026-12-26T00:15:23Z", used=44237, awaitingReset=True),
                  usage=dict(cycleStart="2026-11-26T00:00:00+00:00", cycleEnd="2026-12-26T00:00:00+00:00",
                             games=100, props=50, futures=0, runs=10, paidRuns=10, days={}, usedAtLastRun=44237))
held_usage["checks"].append(dict(t="2026-12-26T00:15:23Z", used=44237, usedAfter=44255, spent=18, spentBy=dict(games=18)))
BD.odds_usage_update(held_usage, held_usage["checks"][-1], now=T(2026, 12, 26, 0, 15, 23))
check(held_usage["usage"]["cycleStart"].startswith("2026-11-26") and held_usage["usage"]["games"] == 118,
      "usage tally stays on the old cycle until the used count drops", "plan")
held_usage["quota"]["awaitingReset"] = False
held_usage["checks"].append(dict(t="2026-12-26T01:15:00Z", used=30, usedAfter=48, spent=18, spentBy=dict(games=18)))
BD.odds_usage_update(held_usage, held_usage["checks"][-1], now=T(2026, 12, 26, 1, 15, 0))
check(held_usage["usage"]["cycleStart"].startswith("2026-12-26") and held_usage["usage"]["games"] == 18,
      "usage tally starts the new cycle after the used count drops", "plan")

# ================================================================ props: parse + pull
def oc(name, who, price, point=None):
    d = dict(name=name, description=who, price=price)
    if point is not None: d["point"] = point
    return d
PEV = dict(id="pe1", bookmakers=[
    dict(key="hardrockbet", markets=[
        dict(key="player_points", outcomes=[oc("Over", "Luka Dončić", -115, 31.5), oc("Under", "Luka Dončić", -105, 31.5),
                                            oc("Over", "Luka Dončić", +150, 35.5), oc("Under", "Luka Dončić", -190, 35.5),   # alt line: dropped
                                            oc("Over", "Jaren Jackson Jr.", -110, 18.5), oc("Under", "Jaren Jackson Jr.", -110, 18.5)]),
        dict(key="player_rebounds", outcomes=[oc("Over", "Luka Dončić", -120, 8.5)]),                                          # one side only
        dict(key="player_blocks", outcomes=[oc("Over", "Jaren Jackson Jr.", -110, 1.5)])]),                                      # market we don't use
    dict(key="fanduel", markets=[dict(key="player_points", outcomes=[oc("Over", "Luka Doncic", -112, 32.5), oc("Under", "Luka Doncic", -108, 32.5)])]),
    dict(key="draftkings", markets=[dict(key="player_points", outcomes=[oc("Over", "Luka Doncic", -110, 30.5)])])])
P = OP.parse_event_odds("nba", PEV)
check(set(P) == {"hardrockbet", "fanduel", "draftkings"}, "Hard Rock + FanDuel + DraftKings kept", "props")
check(P["draftkings"]["points"]["Luka Doncic"] == [30.5, -110, None], "DraftKings prop with price", "props")
check(P["hardrockbet"]["points"]["Luka Dončić"] == [31.5, -115, -105], "main line = most balanced over/under pair", "props")
check(P["hardrockbet"]["rebounds"]["Luka Dončić"] == [8.5, -120, None] and "blocks" not in P["hardrockbet"], "one-sided line kept, unused market ignored", "props")
TD = dict(bookmakers=[dict(key="fanduel", markets=[dict(key="player_anytime_td", outcomes=[oc("Yes", "Kenneth Walker III", +120), oc("No", "Kenneth Walker III", -160)])])])
check(OP.parse_event_odds("nfl", TD) == {"fanduel": {"anytime_td": {"Kenneth Walker III": [0.5, 120, -160]}}}, "anytime TD yes/no -> 0.5 line", "props")
check(OP.norm_player("Kenneth Walker III") == "kenneth walker" and OP.norm_player("Luka Dončić") == "luka doncic" and OP.norm_player("D'Andre Swift") == "dandre swift", "name normalization", "props")

idx_games = [dict(id="901", state="pre", date=soon, home=dict(id="1", name="Dallas Mavericks", abbr="DAL"), away=dict(id="2", name="Memphis Grizzlies", abbr="MEM")),
             dict(id="902", state="pre", date=later, home=dict(id="3", name="A", abbr="AAA"), away=dict(id="4", name="B", abbr="BBB"))]
pev = [dict(id="pe1", commence_time=soon, home_team="Dallas Mavericks", away_team="Memphis Grizzlies"),
       dict(id="pe2", commence_time=later, home_team="A", away_team="B")]
urls.clear()
def fake_props_get(url):
    urls.append(url); return PEV, {"x-requests-remaining": "98996", "x-requests-used": "1004", "x-requests-last": "3"}
pull = dict(key=K, remaining=99000, used=1000, spent=0, pulled=[], skipped=[], errors=[], floor=300, cap=250)
prev = dict(pulledAt="old", games={"900": dict(date=soon, at="old", books={}), "901": dict(date=soon, at="old", books={"fanduel": {}})})
ent, msg = OP.pull_league(dict(key="nba", odds_key="basketball_nba"), pev, idx_games, pull, "t9", fake_props_get, BD.match_event,
                          BD.odds_note_headers, BD.scrub, nowz, BD.ODDS_API, prev=prev)
q = urllib.parse.parse_qs(urllib.parse.urlparse(urls[0]).query)
nba_mk = ",".join(api for api, _ in OP.market_rows("nba"))
check(len(urls) == 1 and "/events/pe1/odds" in urls[0] and q["bookmakers"] == ["hardrockbet,fanduel,draftkings"] and q["markets"] == [nba_mk],
      f"per-event endpoint, three books, every NBA card market: {q.get('markets')}", "props")
check(nba_mk == "player_points,player_rebounds,player_assists,player_threes,player_points_rebounds,player_points_assists,player_rebounds_assists,player_points_rebounds_assists",
      "NBA market order is core then the four combos", "props")
check(pull["spentBy"] == {"props": 3} and ent["cost"] == 3, "cost tracked from x-requests-last", "props")
check(ent["games"]["901"]["at"] == "t9" and ent["games"]["900"]["at"] == "old", "refreshed game replaced, others kept from previous pull", "props")
check(K not in json.dumps(ent) and K not in msg, "key not in props entry/message", "props")
pull_cap = dict(pull, spent=248)
urls.clear()
ent2, msg2 = OP.pull_league(dict(key="nba", odds_key="basketball_nba"), pev, idx_games, pull_cap, "t10", fake_props_get, BD.match_event,
                            BD.odds_note_headers, BD.scrub, nowz, BD.ODDS_API)
check(not urls and ent2 is None and "skipped" in msg2, "per-run cap: props skipped before any request", "props")

# market map: every prop the site shows, and the Odds API key it is priced under
NFL_API = {"pass_yds": "player_pass_yds", "pass_tds": "player_pass_tds", "pass_cmp": "player_pass_completions",
           "pass_att": "player_pass_attempts", "pass_int": "player_pass_interceptions", "pass_rush_yds": "player_pass_rush_yds",
           "rush_yds": "player_rush_yds", "rush_att": "player_rush_attempts", "receptions": "player_receptions",
           "rec_yds": "player_reception_yds", "rush_rec_yds": "player_rush_reception_yds", "anytime_td": "player_anytime_td"}
NBA_API = {"points": "player_points", "rebounds": "player_rebounds", "assists": "player_assists", "threes": "player_threes",
           "pts_reb": "player_points_rebounds", "pts_ast": "player_points_assists", "reb_ast": "player_rebounds_assists",
           "pra": "player_points_rebounds_assists"}
check({mk: api for api, mk in OP.MARKETS["nfl"]} == NFL_API, "NFL Odds API keys", "props")
check({mk: api for api, mk in OP.MARKETS["nba"]} == NBA_API, "NBA Odds API keys", "props")
check({m[0] for m in PR.NFL_MARKETS} == set(NFL_API) and {m[0] for m in PR.NBA_MARKETS} == set(NBA_API),
      "every NFL and NBA market on the prop cards is priced", "props")
check(OP.window_hours("nfl") == PR.WINDOW_H["nfl"] == 192 and OP.window_hours("nba") == PR.WINDOW_H["nba"] == 36,
      "NFL props window matches ESPN (8 days); NBA stays 36h", "props")
ALLEN = dict(bookmakers=[dict(key="hardrockbet", markets=[
    dict(key="player_pass_completions", outcomes=[oc("Over", "Josh Allen", -115, 20.5), oc("Under", "Josh Allen", -105, 20.5)]),
    dict(key="player_pass_attempts", outcomes=[oc("Over", "Josh Allen", -110, 30.5), oc("Under", "Josh Allen", -110, 30.5)]),
    dict(key="player_pass_interceptions", outcomes=[oc("Over", "Josh Allen", -120, 0.5), oc("Under", "Josh Allen", 100, 0.5)]),
    dict(key="player_rush_attempts", outcomes=[oc("Over", "James Cook", -115, 18.5), oc("Under", "James Cook", -105, 18.5)]),
    dict(key="player_rush_reception_yds", outcomes=[oc("Over", "James Cook", -110, 98.5), oc("Under", "James Cook", -110, 98.5)]),
    dict(key="player_pass_tds", outcomes=[oc("Over", "Josh Allen", -105, 1.5), oc("Under", "Josh Allen", -115, 1.5)])])])
A = OP.parse_event_odds("nfl", ALLEN)["hardrockbet"]
check(A["pass_cmp"]["Josh Allen"] == [20.5, -115, -105] and A["pass_att"]["Josh Allen"][0] == 30.5 and A["pass_int"]["Josh Allen"][0] == 0.5, "completions, attempts, interceptions", "props")
check(A["rush_att"]["James Cook"] == [18.5, -115, -105] and A["rush_rec_yds"]["James Cook"][0] == 98.5 and A["pass_tds"]["Josh Allen"][0] == 1.5, "carries, rush+rec, pass TDs", "props")
PRA = dict(bookmakers=[dict(key="hardrockbet", markets=[
    dict(key="player_points_rebounds_assists", outcomes=[oc("Over", "Luka Doncic", -110, 45.5), oc("Under", "Luka Doncic", -110, 45.5)]),
    dict(key="player_points_rebounds", outcomes=[oc("Over", "Luka Doncic", -115, 40.5), oc("Under", "Luka Doncic", -105, 40.5)])])])
R = OP.parse_event_odds("nba", PRA)["hardrockbet"]
check(R["pra"]["Luka Doncic"][0] == 45.5 and R["pts_reb"]["Luka Doncic"] == [40.5, -115, -105], "NBA combo markets map to pra and pts_reb", "props")
# early-week NFL is inside the 8-day window; a second pass 3h later refreshes only core markets and keeps the extra line
far = (nowz + dt.timedelta(hours=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
too_far = (nowz + dt.timedelta(hours=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
nfl_games = [dict(id="801", state="pre", date=far, home=dict(id="1", name="New York Giants", abbr="NYG"), away=dict(id="2", name="Washington Commanders", abbr="WSH")),
             dict(id="802", state="pre", date=too_far, home=dict(id="3", name="A", abbr="AAA"), away=dict(id="4", name="B", abbr="BBB"))]
nfl_ev = [dict(id="fe1", commence_time=far, home_team="New York Giants", away_team="Washington Commanders"),
          dict(id="fe2", commence_time=too_far, home_team="A", away_team="B")]
urls.clear()
def fake_nfl_get(url):
    urls.append(url)
    return dict(id="fe1", bookmakers=[dict(key="hardrockbet", markets=[
        dict(key="player_pass_completions", outcomes=[oc("Over", "Jayden Daniels", -110, 21.5), oc("Under", "Jayden Daniels", -110, 21.5)]),
        dict(key="player_pass_yds", outcomes=[oc("Over", "Jayden Daniels", -115, 230.5), oc("Under", "Jayden Daniels", -105, 230.5)])])]), {"x-requests-remaining": "98000", "x-requests-used": "2000", "x-requests-last": "2"}
pull = dict(key=K, remaining=99000, used=1000, spent=0, pulled=[], skipped=[], errors=[], floor=300, cap=250)
ent, msg = OP.pull_league(dict(key="nfl", odds_key="americanfootball_nfl"), nfl_ev, nfl_games, pull, "t-far", fake_nfl_get, BD.match_event,
                          BD.odds_note_headers, BD.scrub, nowz, BD.ODDS_API)
q = urllib.parse.parse_qs(urllib.parse.urlparse(urls[0]).query)
check(len(urls) == 1 and "/events/fe1/odds" in urls[0] and "fe2" not in "".join(urls), "NFL 100h event is priced; 200h is outside the ESPN window", "props")
check("player_pass_completions" in q["markets"][0] and "player_rush_attempts" in q["markets"][0] and q["markets"][0].count(",") == 11, "early-week pull asks for all 12 NFL markets", "props")
check(ent["games"]["801"]["books"]["hardrockbet"]["pass_cmp"]["Jayden Daniels"][0] == 21.5, "Hard Rock completions stored on the early-week game", "props")
# 3h later the near-window NBA game only re-asks for core markets; the combo from the first pull is kept
urls.clear()
recent = (nowz - dt.timedelta(hours=3)).isoformat()
prev_combo = dict(games={"901": dict(date=soon, at=recent, atBy={"core": (nowz - dt.timedelta(hours=3)).isoformat(), "extra": recent},
                                     books={"hardrockbet": {"points": {"Luka Doncic": [28.5, -110, -110]}, "pra": {"Luka Doncic": [44.5, -105, -115]}}})})
def fake_core_get(url):
    urls.append(url)
    return dict(id="pe1", bookmakers=[dict(key="hardrockbet", markets=[
        dict(key="player_points", outcomes=[oc("Over", "Luka Doncic", -112, 29.5), oc("Under", "Luka Doncic", -108, 29.5)])])]), {"x-requests-remaining": "97996", "x-requests-used": "2004", "x-requests-last": "1"}
ent, msg = OP.pull_league(dict(key="nba", odds_key="basketball_nba"), pev, idx_games, dict(key=K, remaining=99000, used=1000, spent=0, pulled=[], skipped=[], errors=[], floor=300, cap=250),
                          "t-core", fake_core_get, BD.match_event, BD.odds_note_headers, BD.scrub, nowz, BD.ODDS_API, prev=prev_combo)
q = urllib.parse.parse_qs(urllib.parse.urlparse(urls[0]).query)
kept = ent["games"]["901"]["books"]["hardrockbet"]
check(q["markets"] == ["player_points,player_rebounds,player_assists,player_threes"] and "player_points_rebounds" not in q["markets"][0],
      "inside 6h only the core NBA markets are re-requested", "props")
check(kept["points"]["Luka Doncic"][0] == 29.5 and kept["pra"]["Luka Doncic"] == [44.5, -105, -115], "core line replaced, combo kept", "props")
# a far game pulled an hour ago is not fetched again
urls.clear()
prev_far = dict(games={"801": dict(date=far, at=(nowz - dt.timedelta(hours=1)).isoformat(), atBy={"far": (nowz - dt.timedelta(hours=1)).isoformat(), "core": (nowz - dt.timedelta(hours=1)).isoformat(), "extra": (nowz - dt.timedelta(hours=1)).isoformat()},
                                   books={"hardrockbet": {"pass_yds": {"Jayden Daniels": [230.5, -110, -110]}}})})
ent, msg = OP.pull_league(dict(key="nfl", odds_key="americanfootball_nfl"), nfl_ev, nfl_games, dict(key=K, remaining=99000, used=1000, spent=0, pulled=[], skipped=[], errors=[], floor=300, cap=250),
                          "t-hold", fake_nfl_get, BD.match_event, BD.odds_note_headers, BD.scrub, nowz, BD.ODDS_API, prev=prev_far)
check(not urls and ent and ent["games"]["801"]["books"]["hardrockbet"]["pass_yds"]["Jayden Daniels"][0] == 230.5 and "not due" in msg,
      "early-week game inside 18h is kept, not re-fetched", "props")

# ================================================================ props merge next to DraftKings
def item(pid, typ, cur, opn=None):
    return dict(athlete={"$ref": f"http://x/athletes/{pid}"}, type=dict(name=typ), current=dict(target=dict(value=cur)),
                open=dict(target=dict(value=opn)) if opn is not None else {}, lastUpdated="2026-10-26T12:00Z")
hist_games = {"g1": dict(d="2026-10-22T23:00Z", h="1", a="5", b={"1": dict(p=[["100", "G", 33, 9, 8, 4]]), "5": dict(p=[])}),
              "g2": dict(d="2026-10-24T23:00Z", h="2", a="6", b={"2": dict(p=[["200", "F", 20, 5, 1, 2]]), "6": dict(p=[])})}
def getj(url):
    if "/events/901/" in url: return dict(pageCount=1, items=[item("100", "Total Points", 30.5, 29.5)])
    raise RuntimeError("404")
extra = dict(pulledAt="t9", games={"901": dict(date=soon, at="2026-10-26T16:00:00Z", books={
    "hardrockbet": {"points": {"Luka Dončić": [31.5, -115, -105], "Jaren Jackson Jr.": [18.5, -110, -110], "Nobody Here": [5.5, -110, -110]},
                    "rebounds": {"Luka Doncic": [8.5, -120, None]}},
    "fanduel": {"points": {"Luka Doncic": [30.5, -112, -108]}}}),
    "902": dict(date=later, at="x", books={"fanduel": {"points": {"Luka Doncic": [1.5, 100, 100]}}})})
with tempfile.TemporaryDirectory() as td:
    sd = os.path.join(td, "search"); os.makedirs(sd)
    json.dump(dict(teams=[["1", "Mavericks", "DAL"], ["2", "Grizzlies", "MEM"]],
                   players=[["100", "Luka Dončić", 0, "G"], ["200", "Jaren Jackson Jr.", 1, "F"], ["300", "Bench Guy", 1, "G"]]), open(os.path.join(sd, "nba.json"), "w"))
    rep = PR.build_props(dict(key="nba", path="basketball/nba"), getj, os.path.join(td, "props"), sd, games=hist_games,
                         index=dict(games=idx_games), now=nowz, log=lambda *a: None, extra=extra)
    doc = json.load(open(os.path.join(td, "props", "nba.json")))
rows = {(r[0], r[1]): r for r in doc["games"]["901"]["props"]}
r = rows[("100", "points")]
check(r[2] == 30.5 and r[3] == 29.5 and r[5]["draftkings"] == [30.5, None, None, None], "no Odds API DraftKings: ESPN DraftKings fallback (line only) stays the row line, with its open", "merge")
check(r[5]["hardrockbet"][:3] == [31.5, -115, -105] and r[5]["hardrockbet"][3] == [1, 0, 0, 1], "Hard Rock line + prices + its own tally (33 > 31.5)", "merge")
check(r[5]["fanduel"] == [30.5, -112, -108, None], "FanDuel same line as DraftKings -> tally null (reuse row's)", "merge")
r = rows[("200", "points")]
check(r[2] == 18.5 and r[3] is None and "draftkings" not in r[5] and r[4] == [1, 0, 0, 1], "Hard Rock-only player: row uses Hard Rock's line, accents/Jr. matched", "merge")
check(rows[("100", "rebounds")][5] == {"hardrockbet": [8.5, -120, None, None]}, "Hard Rock-only market added", "merge")
check("902" not in doc["games"] or all(len(x) < 6 for x in doc["games"]["902"]["props"]), "games outside the props window aren't invented (902 not in index window)", "merge")
check(rep["altUnmatchedNames"] == 2 and rep["hardrockFanduelRows"] == 3, f"unmatched names counted (Nobody Here + Luka listed under a game he is not in): {rep['altUnmatchedNames']}", "merge")
check(doc["books"] == ["draftkings", "hardrockbet", "fanduel"] and doc["altAt"] == "2026-10-26T16:00:00Z" and "Hard Rock Bet" in doc["book"], f"doc books {doc['books']}", "merge")
check("200" in doc["players"] and doc["players"]["200"]["ta"] == "MEM", "Hard Rock-only player gets his history", "merge")
check(doc["dkPriced"] == 0, "dkPriced 0 without Odds API DraftKings", "merge")
# Odds API DraftKings present: it becomes the row line (with prices); ESPN open kept; tallies follow
extra_dk = json.loads(json.dumps(extra)); extra_dk["games"]["901"]["books"]["draftkings"] = {"points": {"Luka Doncic": [31.5, -118, -102]}, "assists": {"Jaren Jackson Jr.": [1.5, -130, 110]}}
with tempfile.TemporaryDirectory() as td:
    sd = os.path.join(td, "search"); os.makedirs(sd)
    json.dump(dict(teams=[["1", "Mavericks", "DAL"], ["2", "Grizzlies", "MEM"]],
                   players=[["100", "Luka Dončić", 0, "G"], ["200", "Jaren Jackson Jr.", 1, "F"]]), open(os.path.join(sd, "nba.json"), "w"))
    rep_dk = PR.build_props(dict(key="nba", path="basketball/nba"), getj, os.path.join(td, "props"), sd, games=hist_games,
                            index=dict(games=idx_games), now=nowz, log=lambda *a: None, extra=extra_dk)
    ddk = json.load(open(os.path.join(td, "props", "nba.json")))
rk = {(r[0], r[1]): r for r in ddk["games"]["901"]["props"]}
r = rk[("100", "points")]
check(r[2] == 31.5 and r[3] == 29.5 and r[5]["draftkings"] == [31.5, -118, -102, None] and r[4] == [1, 0, 0, 1], "Odds API DraftKings: row line + prices, ESPN open kept, tally vs 31.5", "merge")
check(r[5]["fanduel"][3] == [1, 0, 0, 1] and r[5]["hardrockbet"][3] is None, "other books' tallies relative to the new row line", "merge")
r = rk[("200", "assists")]
check(r[2] == 1.5 and r[3] is None and r[5] == {"draftkings": [1.5, -130, 110, None]}, "DraftKings-only (Odds API) market added with prices, no open", "merge")
check(ddk["dkPriced"] == 2 and rep_dk["draftkingsPricedRows"] == 2 and ddk["books"][0] == "draftkings" and ddk["books"].count("draftkings") == 1, f"dkPriced counted, books {ddk['books']}", "merge")
# no extra -> identical to the DraftKings-only format
with tempfile.TemporaryDirectory() as td:
    sd = os.path.join(td, "search"); os.makedirs(sd)
    json.dump(dict(teams=[["1", "Mavericks", "DAL"], ["2", "Grizzlies", "MEM"]], players=[["100", "Luka Dončić", 0, "G"]]), open(os.path.join(sd, "nba.json"), "w"))
    PR.build_props(dict(key="nba", path="basketball/nba"), getj, os.path.join(td, "props"), sd, games=hist_games, index=dict(games=idx_games), now=nowz, log=lambda *a: None)
    d0 = json.load(open(os.path.join(td, "props", "nba.json")))
check(all(len(r) == 5 for r in d0["games"]["901"]["props"]) and d0["books"] == ["draftkings"] and d0["altAt"] is None, "keyless/no-cache build: DraftKings-only rows", "merge")

# ================================================================ apply-odds (push-race merge) keeps quota/usage + props file
with tempfile.TemporaryDirectory() as td:
    src, dst = os.path.join(td, "s"), os.path.join(td, "d"); os.makedirs(src); os.makedirs(dst)
    json.dump(dict(v=1, leagues={"nfl": dict(pulledAt="2026-10-26T16:00Z")}, checks=[dict(t="b")], quota=dict(t="2026-10-26T16:00Z", remaining=5)), open(os.path.join(src, "hardrockbet.json"), "w"))
    json.dump(dict(v=1, leagues={"nfl": dict(pulledAt="2026-10-26T15:30Z"), "nba": dict(pulledAt="x")}, checks=[dict(t="a")], quota=dict(t="2026-10-26T15:30Z", remaining=9)), open(os.path.join(dst, "hardrockbet.json"), "w"))
    json.dump(dict(v=1, book="props", leagues={"nba": dict(pulledAt="2026-10-26T16:00Z", games={})}, checks=[]), open(os.path.join(src, "props_oddsapi.json"), "w"))
    LH.apply_odds(src, dst)
    m = json.load(open(os.path.join(dst, "hardrockbet.json"))); pp = json.load(open(os.path.join(dst, "props_oddsapi.json")))
check(m["leagues"]["nfl"]["pulledAt"] == "2026-10-26T16:00Z" and "nba" in m["leagues"] and m["quota"]["remaining"] == 5 and len(m["checks"]) == 2, "apply-odds: newer league + quota win", "apply")
check(pp["leagues"]["nba"]["pulledAt"] == "2026-10-26T16:00Z", "apply-odds: props cache merged too", "apply")

print(f"\nodds_paid_test: {'ALL PASS' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
