#!/usr/bin/env python3
"""UFC builder tests (offline, ESPN fixtures in scripts/fixtures/ufc). Never calls the network or The Odds API.
   python3 scripts/ufc_test.py"""
import datetime as dt, json, os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ufc as UF, line_history as LH, weather as WX
FX = os.path.join(HERE, "fixtures", "ufc")
J = lambda n: json.load(open(os.path.join(FX, n + ".json")))
ok = fail = 0
def check(name, cond, info=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, info)

# ---------- pure helpers
check("rounds_of 5", UF.rounds_of("5 Rnd (5-5-5-5-5)") == 5)
check("rounds_of 3", UF.rounds_of("3 Rnd (5-5-5)") == 3)
check("elapsed KO R2 4:54", UF.elapsed_rounds(2, "4:54") == 1.98)
check("elapsed R3 2:30 = 2.5", UF.elapsed_rounds(3, "2:30") == 2.5)
check("decision goes the distance", UF.elapsed_rounds(3, "5:00", "Decision", 3) == 3.0)
check("elapsed missing clock", UF.elapsed_rounds(1, None) is None)
now = dt.datetime(2026, 10, 26, 15, 0, tzinfo=dt.timezone.utc)
cal = J("sb_next")["leagues"][0]["calendar"]
picks = UF.pick_events(cal, now)
ids = [p[0] for p in picks]
check("pick 2 recent + 4 upcoming", len(picks) == 6, ids)
check("recent includes UFC 333", "600061267" in ids[:2], ids)
check("next card is Moicano vs Nolan", ids[2] == "600061420", ids)
check("picks: past before upcoming, chronological", [p[2] for p in picks] == sorted(p[2] for p in picks))

# odds mapped by athlete id (ESPN's home/away athlete odds don't follow the card's corners)
od = J("odds_next")["items"][0]
o = UF.parse_odds(od, "3028863", "5144007")
check("odds provider", o and o["provider"] == "DraftKings", o)
spaced = json.loads(json.dumps(od))
spaced["provider"]["name"] = "Draft Kings"
check("espn Draft Kings spelling", UF.parse_odds(spaced, "3028863", "5144007")["provider"] == "DraftKings")
check("odds Moicano open +102", o["awayMLOpen"] == 102, o)
check("odds Nolan open -122", o["homeMLOpen"] == -122, o)
check("odds total rounds 1.5", o["total"] == 1.5 and o["overOdds"] == -210 and o["underOdds"] == 160, o)
o2 = UF.parse_odds(od, "5144007", "3028863")
check("odds swap corners", o2["awayMLOpen"] == -122 and o2["homeMLOpen"] == 102)
check("odds unknown fighters -> None", UF.parse_odds(od, "1", "2") is None)
check("odds none", UF.parse_odds(None, "1", "2") is None)

# results
st = J("st_post")
r = UF.parse_result(st, dict(winner=True), dict(winner=False), 5)
check("result winner away", r["winner"] == "away" and r["outcome"] == "win", r)
check("result method", r["method"] == "KO/TKO" and r["detail"] == "Punches", r)
check("result round/clock", r["round"] == 2 and r["clock"] == "4:54" and r["rounds"] == 1.98, r)
check("pre status -> no result", UF.parse_result(J("st_pre"), {}, {}, 3) is None)
dr = dict(st, result=dict(displayName="Draw", description="Majority"))
check("draw outcome", UF.parse_result(dr, {}, {}, 3)["outcome"] == "draw")
nc = dict(st, result=dict(displayName="No Contest", description="Overturned"))
check("no contest outcome", UF.parse_result(nc, {}, {}, 3)["outcome"] == "nc")

# ---------- full build against fixtures (fake ESPN)
calls = []
SBN, SBP, EVN, EVP = J("sb_next"), J("sb_past"), J("ev_next"), J("ev_past")
SB_ALL = dict(SBN, events=SBN["events"] + SBP["events"])
PAST_COMPS = {c["id"]: c for c in EVP["competitions"]}
# the eventlog's earlier fights (other events): synthetic competitions, alternating W / L for the logged fighter
ELOG = {re.search(r"/competitions/(\d+)", i["competition"]["$ref"]).group(1): (re.search(r"/events/(\d+)", i["event"]["$ref"]).group(1), n)
        for n, i in enumerate(J("elog")["events"]["items"]) if i.get("played")}
def elog_comp(cid):
    eid, n = ELOG[cid]
    return {"$ref": f"http://x/events/{eid}/competitions/{cid}", "id": cid, "date": f"2026-0{9 - min(n, 8)}-01T00:00Z", "type": {"text": "Lightweight"},
            "competitors": [{"id": "3028863", "winner": n % 2 == 0}, {"id": str(9000 + n), "winner": n % 2 == 1}]}
def fake(url):
    calls.append(url)
    assert "the-odds-api" not in url, "Odds API must not be called"
    if "/scoreboard" in url: return SB_ALL if "dates=" in url else SBN
    m = re.search(r"/events/(\d+)(?:/competitions/(\d+)(/status|/odds)?)?\?", url)
    if "/eventlog" in url: return J("elog")
    if re.search(r"/athletes/(\d+)\?", url): return dict(displayName="Fighter " + re.search(r"/athletes/(\d+)\?", url).group(1))
    if not m: raise RuntimeError("unexpected " + url)
    eid, cid, sub = m.groups()
    if cid in ELOG and eid != "600061420": return J("st_post") if sub == "/status" else elog_comp(cid)
    if eid not in ("600061420", "600061267"): raise RuntimeError("404 " + eid)
    if not cid: return EVN if eid == "600061420" else EVP
    if sub == "/status":
        if eid == "600061420": return J("st_pre")
        return J("st_post") if cid == "401911632" else J("st_post2")
    if sub == "/odds": return J("odds_next") if cid == "401921310" else dict(items=[])
    if cid in PAST_COMPS: return PAST_COMPS[cid]
    raise RuntimeError("404 competition " + cid)
tmp = tempfile.mkdtemp(prefix="ufc_test_")
out, sdir, hdir, cdir = (os.path.join(tmp, x) for x in ("data", "data/search", "hist", "cache"))
lg = dict(key="ufc", name="UFC", full="UFC (Mixed Martial Arts)", path="mma/ufc", params="", kind="mma", odds_key="mma_mixed_martial_arts", odds_markets="h2h", odds_cost=1)
pulled = []
rep = UF.build_ufc(lg, fake, out, sdir, LH, pull=None, odds_pull=lambda *a: pulled.append(a), hist_dir=hdir, cache_dir=cdir, log=lambda *a: None, now=now,
                   odds_off_reason="off (flag)")
check("odds api off -> never pulled", not pulled and rep["oddsApi"] == "off (flag)", rep.get("oddsApi"))
check("no odds api urls", not any("odds-api" in u for u in calls))
idx = json.load(open(os.path.join(out, "ufc", "index.json")))
check("2 events built (4 others 404 gracefully)", len(idx["events"]) == 2, [e["name"] for e in idx["events"]])
check("event errors reported", len(rep["endpoints"].get("eventErrors", [])) == 4, rep["endpoints"].get("eventErrors"))
check("27 bouts", len(idx["games"]) == 27, len(idx["games"]))
G = {g["id"]: g for g in idx["games"]}
nx = next(e for e in idx["events"] if e["id"] == "600061420")
check("next card segments", [s["key"] for s in nx["segments"]] == ["main", "prelims1"], nx["segments"])
check("main event first", nx["bouts"][0] == "401921310" and G["401921310"]["mainEvent"], nx["bouts"][:2])
check("bout order by matchNo", [G[b]["matchNo"] for b in nx["bouts"]] == sorted(G[b]["matchNo"] for b in nx["bouts"]))
g = G["401921310"]
check("corners: order 1 = away (Moicano)", g["away"]["id"] == "3028863" and g["home"]["id"] == "5144007")
check("fighter names/records", g["away"]["name"] == "Renato Moicano" and re.match(r"\d+-\d+-\d+", g["away"]["record"] or ""), g["away"])
check("flag", (g["away"]["logo"] or "").endswith(".png") and g["away"]["country"], g["away"])
check("weight class / rounds", g["weightClass"] == "Lightweight" and g["rounds"] == 5, (g["weightClass"], g["rounds"]))
check("game odds + DK book", g["odds"]["awayMLOpen"] == 102 and g["books"]["draftkings"]["total"] == 1.5)
check("no weather on bouts", all("weather" not in x for x in idx["games"]))
check("indoor", all(x["indoor"] for x in idx["games"]))
pe = next(e for e in idx["events"] if e["id"] == "600061267")
check("UFC 333 segments incl. early prelims", [s["key"] for s in pe["segments"]] == ["main", "prelims1", "prelims2"], pe["segments"])
check("UFC 333 is post", pe["state"] == "post")
m = G["401911632"]
check("past bout result", m["state"] == "post" and m["result"]["method"] == "KO/TKO" and m["result"]["round"] == 2, m.get("result"))
check("past bout scores 1/0 for grading", m["away"]["score"] == 1 and m["home"]["score"] == 0, (m["away"].get("score"), m["home"].get("score")))
check("past bout rounds elapsed", m["result"]["rounds"] == 1.98)
check("title / main event flag", m["mainEvent"])
gd = json.load(open(os.path.join(out, "ufc", "games", "401921310.json")))
check("game file shape", gd["league"] == "ufc" and gd["game"]["id"] == "401921310" and gd["hasSummary"] is False and gd["event"]["id"] == "600061420")
check("line history recorded", os.path.exists(os.path.join(hdir, "ufc.json")) and gd["history"], rep.get("history"))
fj = json.load(open(os.path.join(out, "ufc", "fighters.json")))["fighters"]
check("fighters index", "3028863" in fj and fj["3028863"]["bouts"] == ["401921310"], fj.get("3028863"))
h = fj["3028863"].get("hist") or []
check("fighter form from eventlog", 1 <= len(h) <= 5 and all(x["res"] in ("W", "L", "D", "NC") for x in h), h[:2])
check("form W/L from winners", [x["res"] for x in h][:2] in (["W", "L"], ["L", "W"]), [x["res"] for x in h])
check("form opponent names", all(x["opp"] for x in h), h[:1])
check("form method from status", h and h[0]["method"] == "KO/TKO", h[:1])
check("form newest first", [x["date"] for x in h] == sorted((x["date"] for x in h), reverse=True))
check("form string on bout", isinstance(g["away"].get("form"), str))
check("fight cache saved", os.path.exists(os.path.join(cdir, UF.CACHE_FILE)))
n1 = len(calls); calls.clear()
UF.build_ufc(lg, fake, out, sdir, LH, hist_dir=hdir, cache_dir=cdir, log=lambda *a: None, now=now)
check("second run reuses cached fights", not any(re.search(r"/competitions/\d+\?", u) and "/events/600061267/" in u and "status" not in u for u in calls if "eventlog" not in u) or len(calls) < n1, (len(calls), n1))
sd = json.load(open(os.path.join(sdir, "ufc.json")))
check("search doc", sd["kind"] == "mma" and len(sd["players"]) >= 50 and sd["hs"].startswith("https://a.espncdn.com/i/headshots/mma"), (len(sd["players"]),))
check("search players unique", len({p[0] for p in sd["players"]}) == len(sd["players"]))
check("fight props reported as unavailable", "none" in rep["fightProps"])
check("report counts", rep["games"] == 27 and rep["withOdds"] >= 1 and rep["providers"] == ["DraftKings"], rep)

# ---------- weather / build_data wiring
wr = WX.attach(lg, [dict(g)], fetch=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no weather fetch for mma")))
check("weather skips mma", wr.get("skipped") == "mma")
os.environ.pop("ODDS_MMA", None)
import importlib, build_data as BD; importlib.reload(BD)
L = {l["key"]: l for l in BD.LEAGUES}
check("ufc league registered", "ufc" in L and L["ufc"]["kind"] == "mma" and L["ufc"]["path"] == "mma/ufc")
check("ufc odds: h2h only, 1 credit", L["ufc"]["odds_markets"] == "h2h" and L["ufc"]["odds_cost"] == 1)
check("ODDS_MMA off by default", BD.ODDS_MMA is False)
check("other leagues keep 3-market pull", all(l.get("odds_cost", BD.ODDS_COST) == 3 for l in BD.LEAGUES if l["key"] != "ufc"))
# Hard Rock (The Odds API) matching for MMA, against a fake API response: swapped corners, accents, card-level start time
ng = [x for x in idx["games"] if x["state"] == "pre"]
t0 = min(x["date"] for x in ng)
fold = lambda n: n.replace("é", "e").replace("á", "a")
def fake_odds(ev_list):
    def _get(url):
        assert "markets=h2h&" in url and "mma_mixed_martial_arts" in url, url
        return ev_list, {"x-requests-remaining": "470", "x-requests-last": "1"}
    return _get
evs = []
for i, x in enumerate(ng):
    h, a = (x["away"], x["home"]) if i % 2 else (x["home"], x["away"])   # every other bout listed the other way round
    evs.append(dict(id=f"e{i}", commence_time=t0, home_team=fold(h["name"]), away_team=fold(a["name"]), bookmakers=[dict(key="hardrockbet", last_update=t0,
                markets=[dict(key="h2h", outcomes=[dict(name=fold(h["name"]), price=-150 - i), dict(name=fold(a["name"]), price=130 + i)])])]))
evs.append(dict(id="pfl", commence_time=t0, home_team="Someone Else", away_team="Nobody Known", bookmakers=[dict(key="hardrockbet", markets=[])]))
BD.get = fake_odds(evs)
pull = dict(key="k", remaining=470, spent=0, pulled=[], skipped=[], errors=[])
entry, msg = BD.odds_pull_league(L["ufc"], ng, pull, "2026-10-26T15:30:00Z")
check("hard rock: every listed bout matched", entry and entry["matched"] == len(ng) and entry["unmatched"] == 1, msg)
check("hard rock: 1 credit spent", pull["spent"] == 1 and pull["remaining"] == 470, pull)
ok_sides = all(entry["games"][x["id"]]["line"][("away" if i % 2 else "home") + "ML"] == -150 - i and entry["games"][x["id"]]["line"][("home" if i % 2 else "away") + "ML"] == 130 + i for i, x in enumerate(ng))
check("hard rock: prices land on the right fighter (swapped corners too)", ok_sides)
import matchups as MU, props as PR
check("matchups / props skip ufc", "ufc" not in MU.SUPPORTED and "ufc" not in PR.SUPPORTED)

# ---------- PR #60 method stubs ({s, c:{id}}) must not blank fighter form
def _stub(cid, method, period=2, clock="3:11"):
    return {"s": {"period": period, "displayClock": clock, "type": {"completed": True},
                  "result": {"displayName": method, "description": "Rear Naked Choke"}}, "c": {"id": cid}}
def _full(cid, date, opp, method="Decision"):
    return {"c": {"$ref": f"http://x/events/1/competitions/{cid}", "id": cid, "date": date, "type": {"text": "Lightweight"},
                  "competitors": [{"id": "3028863", "winner": True}, {"id": opp, "winner": False}]},
            "s": {"period": 3, "displayClock": "5:00", "type": {"completed": True, "name": "STATUS_FINAL"},
                  "result": {"displayName": method, "description": "Unanimous"}}}
STUB, FULL, OTHER = "401861581", "401772650", "999000111"
seed = dict(v=1, names={"9001": "Cached Opp"}, fights={
    STUB: _stub(STUB, "Submission"),
    FULL: _full(FULL, "2026-07-01T00:00Z", "9001"),
    OTHER: _stub(OTHER, "KO/TKO", 1, "0:42")})
seen = []
def thin_status(url):
    seen.append(url)
    assert "the-odds-api" not in url and "odds-api" not in url
    if f"/competitions/{STUB}/status" in url:
        return {"type": {"completed": True, "name": "STATUS_FINAL"}, "period": None, "displayClock": None, "result": {}}
    return fake(url)
raised = None
try:
    form_s, form_calls = UF.fighter_form(["3028863"], thin_status, seed, log=lambda *a: None, workers=4)
except Exception as e:
    form_s, form_calls, raised = {}, {}, e
hist = (form_s or {}).get("3028863") or []
by_id = {x["id"]: x for x in hist}
check("stub rows do not raise", raised is None, raised)
check("form/hist still builds beside a method stub", 1 <= len(hist) <= 5 and all(x["res"] in ("W", "L", "D", "NC") for x in hist), hist[:2])
check("method stub refetched into hist", STUB in by_id and by_id[STUB]["res"] == "L", by_id.get(STUB))
check("refetch keeps the stub finish when status omits it",
      by_id.get(STUB, {}).get("method") == "Submission" and by_id.get(STUB, {}).get("round") == 2 and by_id.get(STUB, {}).get("clock") == "3:11",
      by_id.get(STUB))
check("stub row gains competitors without dropping the method",
      "competitors" in ((seed["fights"].get(STUB) or {}).get("c") or {}) and UF.methods_from_cache(seed).get(STUB, {}).get("method") == "Submission")
check("complete cached fight kept (not refetched)",
      by_id.get(FULL, {}).get("method") == "Decision" and by_id.get(FULL, {}).get("oppId") == "9001" and by_id.get(FULL, {}).get("opp") == "Cached Opp",
      by_id.get(FULL))
check("complete fight was not fetched again", not any(f"/competitions/{FULL}?" in u and "/status" not in u for u in seen))
check("unrelated method stub still supplies its finish", UF.methods_from_cache(seed).get(OTHER, {}).get("method") == "KO/TKO" and "competitors" not in (seed["fights"][OTHER].get("c") or {}))
check("form fetch had no errors", form_calls.get("err") == 0, form_calls)
cdir2 = tempfile.mkdtemp(prefix="ufc_stub_")
with open(os.path.join(cdir2, UF.CACHE_FILE), "w") as fh:
    json.dump(dict(v=1, names={"9001": "Cached Opp"}, fights={STUB: _stub(STUB, "Submission"), FULL: _full(FULL, "2026-07-01T00:00Z", "9001"), OTHER: _stub(OTHER, "KO/TKO", 1, "0:42")}), fh)
out2, sdir2, hdir2 = (os.path.join(cdir2, x) for x in ("data", "data/search", "hist"))
rep2 = UF.build_ufc(lg, fake, out2, sdir2, LH, hist_dir=hdir2, cache_dir=cdir2, log=lambda *a: None, now=now)
h2 = (json.load(open(os.path.join(out2, "ufc", "fighters.json")))["fighters"].get("3028863") or {}).get("hist") or []
saved = json.load(open(os.path.join(cdir2, UF.CACHE_FILE)))
check("build form does not fail on method stubs", not str((rep2.get("endpoints") or {}).get("fighterForm", "")).startswith("failed"), rep2.get("endpoints", {}).get("fighterForm"))
check("fighters.json hist built from a stub cache", len(h2) >= 1 and all(x.get("opp") for x in h2), [x.get("id") for x in h2])
check("saved cache keeps the unrelated stub method", UF.methods_from_cache(saved).get(OTHER, {}).get("method") == "KO/TKO")
check("saved cache replaced the stub with competitors and a finish",
      "competitors" in ((saved["fights"].get(STUB) or {}).get("c") or {}) and bool(UF.methods_from_cache(saved).get(STUB, {}).get("method")))

# ---------- core competitor shape: linescores/records are $ref objects (not lists).
# Iterating those used to call .get on the key strings and drop the whole card. The Dec 5 card
# (still the live card on Dec 7) is 14 fights.
def core_fighter(fid, order, winner, name=None):
    row = {
        "id": str(fid), "order": order, "winner": winner,
        "athlete": {"$ref": f"http://sports.core.api.espn.com/v2/sports/mma/athletes/{fid}?lang=en"},
        "linescores": {"$ref": f"http://sports.core.api.espn.com/v2/x/competitors/{fid}/linescores"},
        "records": {"$ref": f"http://sports.core.api.espn.com/v2/x/athletes/{fid}/records"},
    }
    if name:
        row["athlete"]["displayName"] = name
        row["athlete"]["shortName"] = name.split(" ")[-1]
        row["athlete"]["flag"] = {"href": "https://a.espncdn.com/flag.png", "alt": "USA"}
        row["records"] = [{"name": "overall", "type": "total", "summary": "10-1-0"}]
    return row
parsed, raised_n = [], 0
for i in range(14):
    try:
        parsed.append(UF.fighter_brief(core_fighter(5000 + i, 1 if i % 2 == 0 else 2, i % 2 == 0)))
    except Exception:
        raised_n += 1
check("14 core-shaped fighters parse", raised_n == 0 and len(parsed) == 14 and parsed[0]["id"] == "5000" and parsed[0]["winner"] is True and parsed[1]["name"] == "", raised_n)
named = UF.fighter_brief(core_fighter(5212599, 1, True, "Anvarbek Daniyalbekov"))
check("name and record still read when linescores is a $ref", named["name"] == "Anvarbek Daniyalbekov" and named["record"] == "10-1-0" and named["country"] == "USA", named)
id_only = {"order": 2, "winner": False, "athlete": {"$ref": "http://sports.core.api.espn.com/v2/sports/mma/athletes/4341572?lang=en"},
           "linescores": {"$ref": "http://x/linescores"}, "records": {"$ref": "http://x/records"}}
check("athlete id comes from athlete.$ref when the row has none", UF.fighter_id(id_only) == "4341572" and UF.fighter_brief(id_only)["id"] == "4341572")
ev14 = {"id": "600062700", "name": "UFC Fight Night", "date": "2026-12-05T18:00Z", "shortName": "FN"}
built = 0
for i in range(14):
    away, home = core_fighter(6000 + i, 1, True, f"Fighter {i}A"), core_fighter(7000 + i, 2, False, f"Fighter {i}B")
    comp = {"id": str(401900000 + i), "date": "2026-12-05T14:50Z", "competitors": [away, home],
            "cardSegment": {"name": "main", "description": "Main Card"}, "type": {"text": "Welterweight"}, "matchNumber": i + 1, "description": "3 Rnd"}
    sb = {"id": comp["id"], "competitors": [away, home], "status": {"type": {"state": "post", "completed": True, "name": "STATUS_FINAL", "shortDetail": "Final"}}}
    try:
        g = UF.bout_game(ev14, comp, sb, {"type": {"completed": True, "state": "post", "name": "STATUS_FINAL"}, "period": 3, "displayClock": "5:00", "result": {"displayName": "Decision"}}, None)
        if g["away"]["name"].startswith("Fighter") and g["home"]["id"] == str(7000 + i): built += 1
    except Exception as e:
        check("bout did not raise", False, e)
        break
check("14 bouts build from core-shaped scoreboard rows", built == 14, built)

def ref_get(url):
    assert "the-odds-api" not in url and "odds-api" not in url
    if "/eventlog" in url:
        return {"events": {"items": [{"played": True, "competition": {"$ref": "http://sports.core.api.espn.com/v2/sports/mma/leagues/ufc/events/9/competitions/401937586"}}]}}
    if "/competitors" in url:
        return {"items": [
            {"winner": True, "athlete": {"$ref": "http://sports.core.api.espn.com/v2/sports/mma/athletes/3028863"}},
            {"winner": False, "athlete": {"$ref": "http://sports.core.api.espn.com/v2/sports/mma/athletes/9001"}},
        ]}
    if "/status" in url:
        return {"type": {"completed": True, "name": "STATUS_FINAL"}, "period": 3, "displayClock": "5:00", "result": {"displayName": "Decision"}}
    if "/athletes/" in url:
        return {"displayName": "Named " + re.search(r"/athletes/(\d+)", url).group(1)}
    if "/competitions/401937586" in url:
        return {"id": "401937586", "date": "2026-12-05T14:50Z", "type": {"text": "Middleweight"},
                "$ref": "http://sports.core.api.espn.com/v2/sports/mma/leagues/ufc/events/9/competitions/401937586",
                "competitors": {"$ref": "http://sports.core.api.espn.com/v2/sports/mma/leagues/ufc/events/9/competitions/401937586/competitors"}}
    raise RuntimeError(url)
form_r, calls_r = UF.fighter_form(["3028863"], ref_get, dict(v=1, fights={}, names={}), log=lambda *a: None, workers=2)
hr = form_r.get("3028863") or []
check("$ref competitors are followed instead of failing the fight", calls_r.get("err") == 0 and len(hr) == 1 and hr[0]["res"] == "W" and hr[0]["oppId"] == "9001" and hr[0]["opp"] == "Named 9001", (calls_r, hr[:1]))

print(f"ufc_test: {ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
