/* LineSmart player matchups: pure logic (no DOM). Loaded in the browser as window.MatchCore and in Node tests via require().
 * Input is ESPN's athlete gamelog (site.web.api common/v3 .../athletes/{id}/gamelog[?season=YYYY]) and our own
 * data/<lg>/index.json games + data/matchups/<lg>.json (opponent defense vs position, built by scripts/matchups.py). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.MatchCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const isNum = v => v !== null && v !== undefined && v !== "" && !isNaN(v) && isFinite(v);
  const r1 = v => (isNum(v) ? Math.round(v * 10) / 10 : null);
  // Same rule as GeoCore.displayBook. Kept here so matchup lines work before that script, and in Node.
  function displayBook(name) {
    const G = typeof GeoCore !== "undefined" ? GeoCore : (typeof globalThis !== "undefined" ? globalThis.GeoCore : null);
    if (G && G.displayBook) return G.displayBook(name);
    if (name == null) return name;
    const raw = String(name);
    const key = raw.trim().toLowerCase().replace(/[^a-z]/g, "");
    if (key === "draftkings") return "DraftKings";
    if (key === "hardrock" || key === "hardrockbet") return "Hard Rock Bet";
    if (key === "fanduel") return "FanDuel";
    if (raw.indexOf("Draft Kings") >= 0) return raw.split("Draft Kings").join("DraftKings");
    return raw;
  }

  // "1,077" -> 1077, "-" / "" -> null
  const num = s => { if (s === null || s === undefined) return null; const t = String(s).replace(/,/g, "").trim(); return t === "" || t === "-" || t === "--" || isNaN(t) ? null : Number(t); };

  /** Flatten one gamelog into rows, newest first. Preseason / All-Star blocks are dropped.
   *  Paired columns ("fieldGoalsMade-fieldGoalsAttempted": "4-11") are split into both names. */
  function parseLog(gl, seasonKey) {
    if (!gl || !gl.events) return [];
    const sk = String(seasonKey || currentSeason(gl) || "");
    const names = gl.names || [], out = {};
    for (const st of gl.seasonTypes || []) {
      const label = st.displayName || "";
      if (/pre.?season|all.?star/i.test(label)) continue;
      const post = /post|playoff/i.test(label);
      for (const c of st.categories || []) for (const e of c.events || []) {
        const ev = gl.events[e.eventId];
        if (!e.eventId || !ev || !ev.gameDate || out[e.eventId]) continue;
        const v = {};
        (e.stats || []).forEach((raw, i) => {
          const n = names[i]; if (!n) return;
          if (n.includes("-") && /^\s*\d+\s*-\s*\d+\s*$/.test(String(raw))) {
            const [a, b] = n.split("-"), [x, y] = String(raw).split("-").map(Number);
            v[a] = x; v[b] = y;
          } else v[n] = num(raw);
        });
        const o = ev.opponent || {};
        const home = ev.atVs === "@" ? false : ev.atVs === "vs" ? true : null;
        out[e.eventId] = { id: String(e.eventId), date: ev.gameDate, oppId: String(o.id || ""), opp: o.abbreviation || o.displayName || "", oppName: o.displayName || "",
          oppLogo: o.logo || "", home, atVs: ev.atVs || "", res: ev.gameResult || "", score: ev.score || "", post, season: label, seasonKey: sk, v };
      }
    }
    return Object.values(out).sort((a, b) => String(b.date).localeCompare(String(a.date)));
  }
  /** Merge several parsed logs (different seasons), de-duplicated by event id, newest first. */
  function mergeRows(...lists) {
    const m = {}; lists.flat().forEach(r => { if (r && !m[r.id]) m[r.id] = r; });
    return Object.values(m).sort((a, b) => String(b.date).localeCompare(String(a.date)));
  }
  /** Season values listed in a gamelog's filter (newest first), e.g. ["2027","2026",...] */
  const seasonsOf = gl => (((gl && gl.filters) || []).find(f => f.name === "season") || {}).options?.map(o => String(o.value)) || [];
  const currentSeason = gl => String((((gl && gl.filters) || []).find(f => f.name === "season") || {}).value || "");

  // ---------- positions and the stats we headline
  const NFL_POS = { QB: "QB", RB: "RB", FB: "RB", HB: "RB", WR: "WR", TE: "TE" };
  const NBA_POS = { PG: "G", SG: "G", G: "G", SF: "F", PF: "F", F: "F", C: "C", "G-F": "G", "F-G": "F", "F-C": "F", "C-F": "C" };
  function posBucket(lg, pos) {
    const p = String(pos || "").toUpperCase();
    if (lg === "nfl") return NFL_POS[p] || null;
    if (lg === "nba") return NBA_POS[p] || null;
    return null;
  }
  // [gamelog stat name, label, defense-vs-position key (data/matchups) or null]
  const STATS = {
    nfl: {
      QB: [["passingYards", "Pass yds", "py"], ["passingTouchdowns", "Pass TD", "ptd"], ["interceptions", "INT", "int"], ["rushingYards", "Rush yds", "ry"], ["completions", "Cmp", null]],
      RB: [["rushingYards", "Rush yds", "ry"], ["rushingAttempts", "Carries", null], ["receptions", "Rec", "rec"], ["receivingYards", "Rec yds", "recy"], ["rushingTouchdowns", "Rush TD", "rtd"]],
      WR: [["receptions", "Rec", "rec"], ["receivingYards", "Rec yds", "recy"], ["receivingTouchdowns", "Rec TD", "rectd"], ["receivingTargets", "Targets", "tgt"]],
      TE: [["receptions", "Rec", "rec"], ["receivingYards", "Rec yds", "recy"], ["receivingTouchdowns", "Rec TD", "rectd"], ["receivingTargets", "Targets", "tgt"]],
    },
    nba: { _: [["points", "Pts", "pts"], ["totalRebounds", "Reb", "reb"], ["assists", "Ast", "ast"], ["threePointFieldGoalsMade", "3PM", "tpm"], ["minutes", "Min", null]] },
    nhl: { _: [["goals", "G", null], ["assists", "A", null], ["points", "Pts", null], ["shotsTotal", "SOG", null]] },
  };
  /** Headline stats for a player: league/position table, else the first few numeric columns of the log. */
  function statDefs(lg, pos, gl, rows) {
    const L = STATS[lg] || {}, b = posBucket(lg, pos);
    let defs = (b && L[b]) || L._ || null;
    const have = k => (rows || []).some(r => isNum(r.v[k]));
    if (defs) { defs = defs.filter(d => have(d[0])); if (defs.length) return defs; }
    const labels = (gl && gl.labels) || [], names = (gl && gl.names) || [];
    return names.map((n, i) => [n.includes("-") ? n.split("-")[0] : n, labels[i] || n, null]).filter(d => have(d[0]) && !/pct|percent|avg|long|rating|qbr/i.test(d[0])).slice(0, 4);
  }

  // ---------- averages, form, splits, hit rate
  function avg(rows, key) {
    const v = (rows || []).map(r => r.v[key]).filter(isNum);
    return v.length ? r1(v.reduce((s, x) => s + x, 0) / v.length) : null;
  }
  const lastN = (rows, n) => (rows || []).slice(0, n);
  /** "up" / "down" / "flat" comparing a recent average to the baseline (±tol relative, with a small absolute floor). */
  function trend(recent, base, tol = 0.1) {
    if (!isNum(recent) || !isNum(base)) return null;
    const d = recent - base, band = Math.max(Math.abs(base) * tol, 0.5);
    return d > band ? "up" : d < -band ? "down" : "flat";
  }
  function splitHA(rows, key) {
    const h = (rows || []).filter(r => r.home === true), a = (rows || []).filter(r => r.home === false);
    return { home: avg(h, key), away: avg(a, key), nh: h.length, na: a.length };
  }
  const vsOpp = (rows, oppId) => (rows || []).filter(r => oppId && r.oppId === String(oppId));
  /** Share of the last n games where the stat went over `line` (games without the stat are skipped). */
  function hitRate(rows, key, line, n = 10) {
    const g = (rows || []).filter(r => isNum(r.v[key])).slice(0, n);
    if (!g.length || !isNum(line)) return { n: g.length, over: 0, push: 0, pct: null, games: [] };
    const over = g.filter(r => r.v[key] > line).length, push = g.filter(r => r.v[key] === Number(line)).length;
    return { n: g.length, over, push, pct: Math.round(100 * over / g.length), games: g.map(r => ({ id: r.id, date: r.date, opp: r.opp, val: r.v[key], over: r.v[key] > line, push: r.v[key] === Number(line) })) };
  }
  /** Neutral default threshold: the season average rounded down to the nearest .5 below it (e.g. 72.4 -> 71.5). */
  const defaultLine = a => (isNum(a) ? Math.max(0.5, Math.floor(a - 0.5) + 0.5) : 0.5);

  /** Baseline "season" rows: this season's games (regular + post); if there are none yet, the latest season with games. */
  function seasonRows(rows, cur) {
    const by = {}; (rows || []).forEach(r => (by[r.seasonKey] ||= []).push(r));
    if (cur && by[cur] && by[cur].length) return { key: cur, rows: by[cur] };
    const first = (rows || [])[0];
    return first ? { key: first.seasonKey, rows: by[first.seasonKey], fallback: true } : { key: null, rows: [] };
  }

  // ---------- next game + opponent defense
  /** The team's next game (not finished) from our data/<lg>/index.json games list. */
  function nextGame(games, teamId) {
    const id = String(teamId || "");
    if (!id) return null;
    const g = (games || []).filter(x => x.state !== "post" && (String(x.home.id) === id || String(x.away.id) === id)).sort((a, b) => String(a.date).localeCompare(String(b.date)))[0];
    if (!g) return null;
    const home = String(g.home.id) === id;
    return { game: g, home, team: home ? g.home : g.away, opp: home ? g.away : g.home };
  }
  /** Spread (for the player's team) and total per book for a game, from ESPN odds + tracked books. */
  function linesFor(g, home) {
    if (!g) return [];
    const side = home ? "home" : "away", out = [];
    const add = (name, o, asOf, key) => { if (o && (isNum(o[side + "Spread"]) || isNum(o.total) || isNum(o[side + "ML"]))) out.push({ book: name, key: key || null, spread: isNum(o[side + "Spread"]) ? Number(o[side + "Spread"]) : null, ml: isNum(o[side + "ML"]) ? Number(o[side + "ML"]) : null, total: isNum(o.total) ? Number(o.total) : null, asOf: asOf || null }); };
    const B = g.books || {};
    if (B.draftkings && !B.draftkings.stale) add("DraftKings", B.draftkings, B.draftkings.asOf, "draftkings");
    if (B.hardrockbet && !B.hardrockbet.stale) add("Hard Rock Bet", B.hardrockbet, B.hardrockbet.asOf, "hardrockbet");
    if (B.fanduel && !B.fanduel.stale) add("FanDuel", B.fanduel, B.fanduel.asOf, "fanduel");
    if (!out.length && g.odds) add(displayBook(g.odds.provider) || "ESPN", g.odds);
    return out;
  }
  const ordinal = n => { const s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
  /** Defense tier from a rank (1 = fewest allowed): "tough" top third, "soft" bottom third. */
  function tier(rank, n) {
    if (!isNum(rank) || !isNum(n) || n < 3) return null;
    return rank <= Math.ceil(n / 3) ? "tough" : rank > n - Math.ceil(n / 3) ? "soft" : "mid";
  }
  /** Opponent's allowed stats for a position bucket: [{key,label,val,rank,tier}] (or team-level when no bucket). */
  function oppDefense(mu, oppId, bucket) {
    const t = mu && mu.teams && mu.teams[String(oppId)];
    if (!t) return null;
    const n = mu.nTeams || Object.keys(mu.teams).length;
    const mk = (defs, src) => (defs || []).map(([k, label]) => { const x = src && src[k]; return x ? { key: k, label, val: x[0], rank: x[1], tier: k === "pace" ? null : tier(x[1], n) } : null; }).filter(Boolean);
    return { gp: t.gp, n, bucket: bucket && t.pos[bucket] ? bucket : null, pos: bucket && t.pos[bucket] ? mk(mu.posStats[bucket], t.pos[bucket]) : [], team: mk(mu.teamStats, t.team) };
  }
  /** The defense-vs-position stat behind a "season leaders" category on the game page. */
  function leaderKey(lg, cat, bucket) {
    const c = String(cat || "").toLowerCase();
    if (lg === "nfl") return /pass/.test(c) ? ["QB", "py"] : /rush/.test(c) ? ["RB", "ry"] : /rec/.test(c) ? [bucket === "TE" ? "TE" : "WR", "recy"] : null;
    if (lg === "nba") return !bucket ? null : /point/.test(c) ? [bucket, "pts"] : /rebound/.test(c) ? [bucket, "reb"] : /assist/.test(c) ? [bucket, "ast"] : null;
    return null;
  }

  // Injury report vs season leaders. Keep this classifier in sync with injury_availability() in scripts/previews.py.
  // "skip"  = do not show (Out, Doubtful, Injured Reserve / IR, IL, Suspended, PUP, Reserve/..., Inactive)
  // "badge" = show, with the q badge (Questionable, Day-To-Day)
  // "ok"    = show with no badge
  function injuryAvailability(status) {
    const raw = String(status == null ? "" : status).trim();
    if (!raw) return "ok";
    const s = raw.toLowerCase().replace(/[^a-z0-9]+/g, " ").replace(/\s+/g, " ").trim();
    const compact = s.replace(/ /g, "");
    if (/(^| )out( |$)/.test(s) || compact === "o") return "skip";
    if (/(^| )doubtful( |$)/.test(s)) return "skip";
    if (compact === "ir" || compact === "il" || s === "i r" || s === "i l" || /\binjured reserve\b/.test(s) || /\binjured list\b/.test(s) || /\bir\b/.test(s) || /\bil\b/.test(s)) return "skip";
    if (/\bsuspended\b/.test(s)) return "skip";
    if (compact === "pup" || /\bpup\b/.test(s) || /\bphysically unable to perform\b/.test(s)) return "skip";
    if (/\breserve\b/.test(s)) return "skip";
    if (/\binactive\b/.test(s)) return "skip";
    if (/\bquestionable\b/.test(s) || /\bday to day\b/.test(s) || compact === "dtd" || /\bdtd\b/.test(s)) return "badge";
    return "ok";
  }
  /** Strictest hold on an ESPN roster athlete. injuries[].status wins over the roster status name,
   *  so Day-To-Day + Injured Reserve is a skip (the summary injury list leaves IR players off). */
  function rosterHoldStatus(athlete) {
    if (!athlete || typeof athlete !== "object") return "";
    const names = [];
    for (const inj of athlete.injuries || []) if (inj && inj.status) names.push(inj.status);
    const st = athlete.status;
    if (st && typeof st === "object") {
      if (st.name) names.push(st.name);
      if (st.abbreviation && st.abbreviation !== st.name) names.push(st.abbreviation);
    } else if (st) names.push(st);
    let badge = "";
    for (const n of names) {
      const av = injuryAvailability(n);
      if (av === "skip") return String(n);
      if (av === "badge" && !badge) badge = String(n);
    }
    return badge;
  }
  /** ESPN team roster JSON -> injury rows for athletes who are a hold. Active players are omitted. */
  function injuriesFromRoster(roster) {
    const ath = (roster && roster.athletes) || [];
    const items = ath.length && ath[0] && Array.isArray(ath[0].items) ? ath.flatMap(g => g.items || []) : ath;
    const out = [];
    for (const a of items) {
      if (!a) continue;
      const status = rosterHoldStatus(a);
      const name = a.displayName || a.fullName || "";
      if (!status || !name) continue;
      out.push({ player: name, pos: (a.position || {}).abbreviation || "", status, id: a.id != null && a.id !== "" ? String(a.id) : "" });
    }
    return out;
  }
  function availabilityRank(status) {
    const av = injuryAvailability(status);
    return av === "skip" ? 2 : av === "badge" ? 1 : 0;
  }
  /** Summary rows plus roster rows. The same player keeps the stricter status (skip over a badge). */
  function combineInjuryRows(summary, roster) {
    const by = new Map(), order = [];
    for (const r of [...(summary || []), ...(roster || [])]) {
      if (!r || !r.player) continue;
      const k = String(r.player).toLowerCase();
      const prev = by.get(k);
      if (!prev) { by.set(k, r); order.push(k); continue; }
      if (availabilityRank(r.status) > availabilityRank(prev.status)) by.set(k, r);
    }
    return order.map(k => by.get(k));
  }
  /** Id match, else exact name. When both lists name him, the stricter status wins. */
  function injuryForLeader(leader, rows) {
    const id = leader && leader.id != null && String(leader.id) !== "" ? String(leader.id) : "";
    const name = String((leader && (leader.player || leader.name)) || "").toLowerCase();
    let best = null, bestRank = -1;
    for (const r of rows || []) {
      if (!r) continue;
      const idHit = id && r.id != null && String(r.id) !== "" && String(r.id) === id;
      const nameHit = name && r.player && String(r.player).toLowerCase() === name;
      if (!idHit && !nameHit) continue;
      const rank = availabilityRank(r.status);
      if (rank > bestRank) { best = r; bestRank = rank; }
    }
    return best;
  }
  /** Case-insensitive exact name match, the same comparison injuryFor() uses on player pages. */
  function injuryByName(name, rows) {
    const n = String(name || "").toLowerCase();
    if (!n) return null;
    return (rows || []).find(r => r && r.player && String(r.player).toLowerCase() === n) || null;
  }
  function injuryRows(injuries, teamId) {
    if (!injuries) return [];
    if (Array.isArray(injuries)) return injuries;
    const id = String(teamId);
    return injuries[id] || injuries[teamId] || [];
  }
  function decorateLeader(leader, inj, av) {
    const name = leader.player || leader.name || "";
    return {
      id: leader.id != null && leader.id !== "" ? String(leader.id) : "",
      pos: leader.pos || (inj && inj.pos) || "",
      name, player: name,
      cat: leader.cat || "",
      value: leader.value != null && leader.value !== "" ? String(leader.value) : "",
      teamId: leader.teamId != null ? String(leader.teamId) : "",
      status: inj && inj.status ? String(inj.status) : "",
      badge: av === "badge" && inj && inj.status ? String(inj.status) : "",
      tone: av === "badge" ? "q" : "",
    };
  }
  /**
   * Season-leader rows with Out / Doubtful / IR (and roster holds such as Suspended, PUP, Reserve) removed.
   * `rosterInjuries` is the same shape as `injuries` ({teamId: rows}) and is how IR players the game summary
   * leaves off still get filtered. One row per category: if the top name is unavailable, the next leader
   * stored for that category fills the line. Questionable and day-to-day stay, with a badge.
   */
  function visibleLeaders(leaders, injuries, rosterInjuries) {
    const byTeam = new Map(), order = [];
    for (const l of leaders || []) {
      if (!l) continue;
      const tid = String(l.teamId);
      if (!byTeam.has(tid)) { byTeam.set(tid, []); order.push(tid); }
      byTeam.get(tid).push(l);
    }
    const out = [];
    for (const tid of order) {
      const rows = combineInjuryRows(injuryRows(injuries, tid), injuryRows(rosterInjuries, tid));
      const cats = [], byCat = new Map();
      for (const l of byTeam.get(tid)) {
        const c = String(l.cat || "");
        if (!byCat.has(c)) { byCat.set(c, []); cats.push(c); }
        byCat.get(c).push(l);
      }
      for (const c of cats) {
        for (const l of byCat.get(c)) {
          const name = l.player || l.name || "";
          if (!hasStatLine(l)) continue;
          const inj = injuryForLeader(l, rows);
          const av = injuryAvailability(inj && inj.status);
          if (av === "skip") continue;
          out.push(decorateLeader(l, inj, av));
          break;
        }
      }
    }
    return out;
  }
  /** A season-leader row with a category and a stat line. Injury-report names are not leaders. */
  function hasStatLine(l) {
    if (!l) return false;
    const cat = String(l.cat || "").trim();
    const value = l.value == null ? "" : String(l.value).trim();
    return !!(cat && (l.player || l.name) && value);
  }
  function teamStarter(opts, teamId) {
    const map = opts && opts.startingQB;
    if (!map || typeof map !== "object") return null;
    const row = Object.prototype.hasOwnProperty.call(map, String(teamId)) ? map[String(teamId)] : map[teamId];
    return row && typeof row === "object" ? row : null;
  }
  function samePlayer(a, b) {
    if (!a || !b) return false;
    const ida = a.id != null && String(a.id) !== "" ? String(a.id) : "";
    const idb = b.id != null && String(b.id) !== "" ? String(b.id) : "";
    if (ida && idb && ida === idb) return true;
    const na = String(a.player || a.name || "").toLowerCase();
    const nb = String(b.player || b.name || "").toLowerCase();
    return !!(na && na === nb);
  }
  /** Passing category, or any row already marked as a quarterback. */
  function isQbLeader(l) {
    const pos = String((l && l.pos) || "").toUpperCase();
    const cat = String((l && l.cat) || "").toLowerCase();
    return pos === "QB" || /pass/.test(cat);
  }
  function asStarterRow(starter, teamId) {
    const name = starter.player || starter.name || "";
    const value = starter.value != null && String(starter.value).trim() !== "" ? String(starter.value) : "—";
    return {
      id: starter.id != null && starter.id !== "" ? String(starter.id) : "",
      pos: starter.pos || "QB",
      player: name,
      name,
      cat: starter.cat || "Passing Yards",
      value,
      teamId: String(teamId),
    };
  }
  /**
   * Up to `limit` key players for one team (default 3). Skips Out, Doubtful, IR and the same roster
   * holds (Suspended, PUP, Reserve/..., Inactive). opts.rosterInjuries is {teamId: rows} from the
   * ESPN roster when the game summary left those players off the injury list.
   * A spot is filled only by a leader who has a stat line: the next leader in that category,
   * then a leader from another category. Questionable and day-to-day leaders stay, with a badge.
   * Names that appear only on the injury report are not used. Returns fewer than `limit` when
   * no eligible leader is left.
   * NFL: opts.startingQB[teamId] fills the quarterback slot, so a benched or off-roster passing
   * leader is not shown and an injured season leader falls through to the current starter.
   * Running backs and receivers still use the injury and roster-hold filter above.
   */
  function pickKeyPlayers(lg, leaders, injuries, teamId, opts) {
    const limit = (opts && opts.limit) || 3;
    const rows = combineInjuryRows(injuryRows(injuries, teamId), injuryRows(opts && opts.rosterInjuries, teamId));
    const mine = (leaders || []).filter(l => l && String(l.teamId) === String(teamId) && hasStatLine(l));
    const cats = [], byCat = new Map();
    for (const l of mine) {
      const c = String(l.cat || "");
      if (!byCat.has(c)) { byCat.set(c, []); cats.push(c); }
      byCat.get(c).push(l);
    }
    const starter = lg === "nfl" ? teamStarter(opts, teamId) : null;
    const starterRow = starter ? asStarterRow(starter, teamId) : null;
    const seen = new Set(), out = [];
    const nameKey = n => "n:" + String(n || "").toLowerCase();
    const idKey = id => (id != null && id !== "" ? "i:" + String(id) : "");
    function consider(l) {
      if (out.length >= limit) return false;
      const name = l.player || l.name || "";
      if (!hasStatLine(l)) return false;
      if (starterRow && isQbLeader(l) && !samePlayer(l, starterRow)) return false;
      const ik = idKey(l.id), nk = nameKey(name);
      if ((ik && seen.has(ik)) || seen.has(nk)) return false;
      const inj = injuryForLeader(l, rows);
      const av = injuryAvailability(inj && inj.status);
      if (av === "skip") return false;
      const pos = l.pos || (inj && inj.pos) || "";
      if (lg && !leaderKey(lg, l.cat, posBucket(lg, pos))) return false;
      if (ik) seen.add(ik);
      seen.add(nk);
      out.push(decorateLeader({ ...l, pos, teamId }, inj, av));
      return true;
    }
    if (starterRow) consider(starterRow);
    for (const c of cats) for (const l of byCat.get(c)) if (consider(l)) break;
    if (out.length < limit) for (const c of cats) for (const l of byCat.get(c)) consider(l);
    return out;
  }

  /**
   * NFL efficiency row: use detail.startingQB when that quarterback is in the nflverse map.
   * Do not fall back to the season passing leader when a starter is named.
   * starter is {id, player}. qbs is the nflverse map. teamQb is the file's default quarterback id.
   */
  function qbForMatchup(teamQb, starter, qbs) {
    qbs = qbs && typeof qbs === "object" ? qbs : {};
    const sid = starter && starter.id != null && String(starter.id) !== "" ? String(starter.id) : "";
    const name = starter && (starter.player || starter.name) ? String(starter.player || starter.name) : "";
    if (sid && qbs[sid]) return { id: sid, q: qbs[sid], name: name || qbs[sid].n || "" };
    if (sid) return { id: sid, q: null, name };
    const tid = teamQb != null && String(teamQb) !== "" ? String(teamQb) : "";
    if (tid && qbs[tid]) return { id: tid, q: qbs[tid], name: qbs[tid].n || "" };
    return { id: tid, q: null, name: "" };
  }
  /** Replace a team's passing leader with detail.startingQB so Player stats shows the current starter. */
  function applyStartingQB(leaders, startingQB) {
    const out = (leaders || []).map(l => Object.assign({}, l));
    const map = startingQB && typeof startingQB === "object" ? startingQB : {};
    for (const [tid, st] of Object.entries(map)) {
      if (!st || !(st.player || st.name)) continue;
      const row = {
        teamId: String(tid),
        cat: st.cat || "Passing Yards",
        player: st.player || st.name,
        value: st.value != null && String(st.value).trim() !== "" && !/^[—–-]$/.test(String(st.value).trim()) ? String(st.value).trim() : "",
        pos: st.pos || "QB",
        id: st.id != null ? String(st.id) : "",
      };
      const idx = out.findIndex(x => String(x.teamId) === String(tid) && (String(x.pos || "").toUpperCase() === "QB" || /pass/i.test(String(x.cat || ""))));
      if (idx >= 0) out[idx] = Object.assign({}, out[idx], row);
      else out.unshift(row);
    }
    return out;
  }

  return { isNum, num, parseLog, mergeRows, seasonsOf, currentSeason, posBucket, STATS, statDefs, avg, lastN, trend, splitHA, vsOpp, hitRate, defaultLine,
    seasonRows, nextGame, linesFor, ordinal, tier, oppDefense, leaderKey, injuryAvailability, injuryByName, rosterHoldStatus, injuriesFromRoster, combineInjuryRows, injuryForLeader, visibleLeaders, pickKeyPlayers, qbForMatchup, applyStartingQB };
});
