// B2 game-page score strip: live, pregame, final, tie, halftime, OT, possession, and no sportsbook names.
// Markup checks are pure. The layout check loads styles.css in Chromium (the .sw legend swatch must not shrink the score).
// No network and no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/score_strip_test.mjs
import { createRequire } from "module";
import { spawnSync } from "child_process";
import { chromium } from "playwright";
import http from "http";
import fs from "fs";
import path from "path";
const require = createRequire(import.meta.url);
const S = require("../site/assets/score-strip-core.js");

let pass = 0, fail = 0;
const fails = [];
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} strip: ${msg}`); if (ok) pass++; else { fail++; fails.push(msg); } };

const BOOKS = ["DraftKings", "Draft Kings", "FanDuel", "FanDuel", "Hard Rock", "Hard Rock Bet", "BetMGM", "Caesars", "ESPN BET", "the-odds-api"];
const PRICES = ["-110", "+137", "51.5", "−110"];

const buf = {
  id: "2", abbr: "BUF", name: "Buffalo Bills", short: "Bills",
  logo: "https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/buf.png",
  record: "10-2", awayRecord: "5-1", form: "LWWWW", score: "13",
};
const gb = {
  id: "9", abbr: "GB", name: "Green Bay Packers", short: "Packers",
  logo: "https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/gb.png",
  record: "7-5", homeRecord: "3-2", form: "WLLWW", score: "23",
};
const odds = {
  provider: "DraftKings", details: "GB -3.5", homeML: -137, awayML: 110, homeSpread: -3.5, total: 51.5,
  overOdds: -110, underOdds: -110,
};
const books = {
  draftkings: { provider: "DraftKings", homeML: -137, awayML: 110, total: 51.5 },
  fanduel: { provider: "FanDuel", homeML: -140, awayML: 118 },
  hardrockbet: { provider: "Hard Rock Bet", homeML: -135, awayML: 114 },
  betmgm: { provider: "BetMGM", homeSpread: -3 },
};

function game(over) {
  return Object.assign({
    id: "401", date: "2026-12-14T01:20:00.000Z", state: "in", statusDetail: "15:00 - 3rd",
    venue: "Lambeau Field", city: "Green Bay", broadcasts: ["NBC"], neutral: false, note: null,
    away: Object.assign({}, buf), home: Object.assign({}, gb),
    odds, books, oddsSource: "ESPN",
    live: {
      situation: {
        text: "1st & 10 at GB 31 · GB ball",
        possession: "9",
        lastPlay: "T.Doman kicks 57 yards from BUF 35 to GB 8.",
      },
    },
  }, over || {});
}
const opt = { lg: "nfl", kind: "football", tz: "America/New_York", tzLabel: "ET" };
const html = g => S.html(g, Object.assign({}, opt, g && g._opt));
const text = h => h.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();

function noBooks(h, label) {
  const blob = h + " " + text(h);
  const hit = BOOKS.find(b => blob.includes(b)) || PRICES.find(p => blob.includes(p));
  check(!hit, `${label}: no sportsbook name or price in the strip${hit ? " (found " + hit + ")" : ""}`);
}

const live = html(game());
noBooks(live, "live");
check(live.includes('class="sr-only"') && live.includes("Packers 23, Bills 13, 3rd quarter 15:00, Green Bay has the ball, 1st and 10 at GB 31"), "live summary, home team first, possession and down");
check(/class="bar live"/.test(live) && live.includes(">LIVE<") && live.includes("3rd<em>·</em>15:00"), "live bubble is LIVE plus 3rd · 15:00");
check((live.match(/class="fb pos"/g) || []).length === 1 && live.includes('class="side r"') && live.indexOf('class="fb pos"') > live.indexOf('class="side r"'), "one strip football, on the home side");
check(live.includes('class="s trail"') && live.includes(">13<") && live.includes('class="s lead"') && live.includes(">23<") && (live.match(/class="cue"/g) || []).length === 1, "leader is white with one cue, trailer is dimmed");
check(live.includes("1st &amp; 10") && live.includes("<b>at GB 31</b>") && (live.match(/<svg /g) || []).length === 2, "down-and-distance keeps its football and bolds the spot");
check(live.includes("T.Doman kicks") && live.includes("Lambeau Field, Green Bay") && live.includes("NBC"), "play text, venue and network");
check(!/DraftKings|FanDuel|Hard Rock|BetMGM|-110|51\.5/.test(live), "live markup has none of the odds payload");
check(live.includes('class="bar live" aria-hidden="true"'), "scores and the bubble are hidden from the screen reader");
check(!live.includes('tabindex="-1"') && live.includes('href="#/t/nfl/2"') && live.includes('href="#/t/nfl/9"') && /<div class="tn">/.test(live), "team name links stay focusable under the strip");

const away = html(game({ live: { situation: { text: "1st & 10 at GB 31 · BUF ball", possession: "2", lastPlay: "Carry." } } }));
noBooks(away, "away ball");
check((away.match(/class="fb pos"/g) || []).length === 1 && away.indexOf('class="fb pos"') < away.indexOf('class="mid"'), "possession flip puts the football on the away side");
check(away.includes("Buffalo has the ball"), "summary names the away team that has the ball");

const tie = html(game({
  away: Object.assign({}, buf, { score: "13" }),
  home: Object.assign({}, gb, { score: "13" }),
  live: { situation: { text: null, possession: null, lastPlay: null } },
}));
noBooks(tie, "tie");
check((tie.match(/class="s tie"/g) || []).length === 2 && !tie.includes('class="cue"') && !tie.includes('class="fb pos"') && !tie.includes('class="s lead"'), "tie: both scores white, no cue, no football");
check(tie.includes("Packers 13, Bills 13, 3rd quarter 15:00") && !/has the ball/.test(tie), "tie summary is the scores and the clock");

const half = html(game({
  statusDetail: "Halftime",
  live: { situation: { text: null, possession: null, lastPlay: "End of the half." } },
}));
noBooks(half, "halftime");
check(half.includes(">LIVE<") && half.includes(">Half<") && !half.includes('class="fb pos"') && !half.includes('class="dn') && half.includes("End of the half."), "halftime keeps LIVE and the play, hides the football and the down line");

const ot = html(game({ statusDetail: "8:12 - OT", away: Object.assign({}, buf, { score: "20" }), home: Object.assign({}, gb, { score: "20" }) }));
noBooks(ot, "ot");
check(ot.includes("OT<em>·</em>8:12") && ot.includes(">LIVE<") && (ot.match(/class="s tie"/g) || []).length === 2, "overtime clock is OT · 8:12 and a tied score has no cue");
const ot2 = html(game({ statusDetail: "4:00 - 2OT" }));
check(ot2.includes("OT2<em>·</em>4:00"), "a second overtime uses OT2");

const unknown = html(game({ live: { situation: { text: "2nd & 5 at BUF 40", possession: null, lastPlay: "Run." } } }));
noBooks(unknown, "no possession");
check(!unknown.includes('class="fb pos"') && !unknown.includes("<svg ") && unknown.includes("2nd &amp; 5") && unknown.includes("<b>at BUF 40</b>"), "unknown possession removes both footballs and leaves the down text");

const pre = html(game({ state: "pre", statusDetail: "Sun, 8:20 PM", live: null, away: Object.assign({}, buf, { score: "0" }), home: Object.assign({}, gb, { score: "0" }) }));
noBooks(pre, "pregame");
check(!/class="s(?: |")/.test(pre) && !pre.includes('class="fb') && !pre.includes(">LIVE<") && !pre.includes('class="dn') && !pre.includes('class="play"'), "pregame has no scores, football, LIVE, down or play");
check(pre.includes(">SUN<") && pre.includes(">8:20 PM<") && pre.includes(">ET<") && pre.includes("Bills at Packers, Sunday 8:20 PM Eastern"), "pregame bubble is SUN, 8:20 PM, ET");
check(pre.includes('class="side l pre"') && pre.includes('class="side r pre"'), "pregame sides are the horizontal logo row");

const fin = html(game({
  state: "post", statusDetail: "Final", completed: true, live: null,
  away: Object.assign({}, buf, { score: "24" }), home: Object.assign({}, gb, { score: "31" }),
}));
noBooks(fin, "final");
check(fin.includes(">FINAL<") && !fin.includes(">LIVE<") && !fin.includes('class="fb') && !fin.includes('class="dn') && !fin.includes('class="play"'), "final bubble is FINAL, with no football, down or play");
check(fin.includes('class="s trail"') && fin.includes(">24<") && fin.includes('class="s lead"') && fin.includes(">31<") && (fin.match(/class="cue"/g) || []).length === 1, "final winner has the cue and the loser is dimmed");
check(fin.includes("Packers 31, Bills 24, final"), "final summary");

const finOt = html(game({ state: "post", statusDetail: "Final/OT", completed: true, live: null }));
check(finOt.includes(">FINAL/OT<") && finOt.includes("final/ot"), "overtime final reads FINAL/OT");

const blank = html(game({
  state: "post", statusDetail: "Final", completed: true, live: null,
  away: Object.assign({}, buf, { record: "", awayRecord: "", form: "" }),
  home: Object.assign({}, gb, { record: "", homeRecord: "", form: "" }),
}));
check(!blank.includes("\u2014") && (blank.match(/form-hold/g) || []).length === 2, "a final with no record and no form keeps the rows and does not print a dash");

// ESPN summary shape for a finished game that left the league file:
// logos live on team.logos (not team.logo), records on record (singular), venue on gameInfo.
const espnSummary = {
  header: {
    id: "401873122",
    competitions: [{
      date: "2026-12-14T01:20:00.000Z",
      neutralSite: false,
      status: { type: { state: "post", completed: true, shortDetail: "Final", detail: "Final" } },
      broadcasts: [{ media: { shortName: "NBC" } }],
      competitors: [
        {
          homeAway: "away", id: "2", score: "40", winner: true,
          team: { id: "2", abbreviation: "BUF", displayName: "Buffalo Bills", name: "Bills", logos: [{ href: "https://a.espncdn.com/i/teamlogos/nfl/500/buf.png", rel: ["full", "default"] }] },
          record: [{ type: "total", summary: "11-2" }, { type: "road", summary: "6-1" }],
        },
        {
          homeAway: "home", id: "9", score: "37", winner: false,
          team: { id: "9", abbreviation: "GB", displayName: "Green Bay Packers", name: "Packers", logos: [{ href: "https://a.espncdn.com/i/teamlogos/nfl/500/gb.png", rel: ["full", "default"] }] },
          record: [{ type: "total", summary: "7-6" }, { type: "home", summary: "3-3" }],
        },
      ],
    }],
  },
  gameInfo: { venue: { fullName: "Lambeau Field", address: { city: "Green Bay", state: "WI" } } },
  pickcenter: [{ provider: { name: "DraftKings" }, overUnder: 51.5, overOdds: -110 }],
};
const summed = S.fromSummary(espnSummary, { id: "401873122", home: {}, away: {}, state: "post", broadcasts: [] });
const sumHtml = S.html(summed, opt);
noBooks(sumHtml, "summary fallback");
check(sumHtml.includes("buf.png") && sumHtml.includes("gb.png"), "summary fallback keeps both team logos");
check(sumHtml.includes("11-2") && sumHtml.includes("Away 6-1") && sumHtml.includes("7-6") && sumHtml.includes("Home 3-3"), "summary fallback keeps records and the home/road split");
check(sumHtml.includes("Lambeau Field, Green Bay") && sumHtml.includes("NBC"), "summary fallback keeps the venue row and the network");
check(sumHtml.includes(">FINAL<") && sumHtml.includes('class="s lead"') && sumHtml.includes(">40<") && sumHtml.includes('class="s trail"') && sumHtml.includes(">37<") && (sumHtml.match(/class="cue"/g) || []).length === 1, "summary fallback is a final strip with the winner marked");
check((sumHtml.match(/form-hold/g) || []).length === 2 && !sumHtml.includes("\u2014") && !sumHtml.includes('class="f-'), "summary without last five hides form dots and does not print a dash");
check(!/DraftKings|FanDuel|Hard Rock|-110|51\.5/.test(sumHtml), "summary odds are not copied into the strip");

const withFive = S.fromSummary(Object.assign({}, espnSummary, {
  lastFiveGames: [
    { team: { id: "2" }, events: [{ gameResult: "W" }, { gameResult: "L" }] },
    { team: { id: "9" }, events: [{ gameResult: "L" }, { gameResult: "W" }] },
  ],
}), { id: "401873122", home: {}, away: {}, state: "post" });
check(withFive.away.form === "LW" && withFive.home.form === "WL", "last five is oldest-first in the summary and most recent first on the strip");
const fiveHtml = S.html(withFive, opt);
check(fiveHtml.includes('class="f-L"') && fiveHtml.includes('class="f-W"') && !fiveHtml.includes("form-hold"), "last five fills the form dots");
check(S.formFromRecent([{ res: "W" }, { res: "L" }, { res: "T" }, { res: "" }]) === "WLT", "league-index recent results become form dots, most recent first");

const sbShape = S.fromSummary({
  header: { id: "9", competitions: [{
    venue: { fullName: "Highmark Stadium", address: { city: "Orchard Park" } },
    status: { type: { state: "post", completed: true, shortDetail: "Final" } },
    competitors: [
      { homeAway: "away", id: "2", score: "10", team: { abbreviation: "BUF", displayName: "Buffalo Bills", shortDisplayName: "Bills", logo: "https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/buf.png" }, records: [{ type: "total", summary: "5-1" }] },
      { homeAway: "home", id: "33", score: "7", team: { abbreviation: "BAL", displayName: "Baltimore Ravens", shortDisplayName: "Ravens", logo: "https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/bal.png" }, records: [{ type: "total", summary: "4-3" }] },
    ],
  }] },
}, {});
const sbHtml = S.html(sbShape, opt);
check(sbHtml.includes("scoreboard/buf.png") && sbHtml.includes("5-1") && sbHtml.includes("Highmark Stadium, Orchard Park"), "a scoreboard-shaped summary still fills logo, record and venue");

const appJs = fs.readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
check(appJs.includes("S.fromSummary") && appJs.includes("formFromRecent") && appJs.includes("viewBoxRemote(key, id, idx)"), "the box fallback reads the summary and the league index for form");
const viewMain = appJs.slice(appJs.indexOf("async function viewGame"), appJs.indexOf("function matchupJump"));
check(viewMain.includes("scoreStrip(g, kind, key)") && viewMain.indexOf("scoreStrip(g, kind, key)") > viewMain.indexOf('focus === "box"'), "the SPA game view, not only the box tab, renders the B2 strip");

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const py = spawnSync("python3", ["-c", `
import sys
sys.path.insert(0, "scripts")
import seo_pages as SP
buf = {"id":"2","abbr":"BUF","name":"Buffalo Bills","short":"Bills","logo":"https://a.espncdn.com/i/teamlogos/nfl/500/buf.png","record":"11-2","awayRecord":"6-1","form":"LWWWW","score":40}
gb = {"id":"9","abbr":"GB","name":"Green Bay Packers","short":"Packers","logo":"https://a.espncdn.com/i/teamlogos/nfl/500/gb.png","record":"7-6","homeRecord":"3-3","form":"WLLWW","score":37}
g = {"id":"401873122","date":"2026-12-14T01:20:00+00:00","state":"post","statusDetail":"Final","completed":True,"venue":"Lambeau Field","city":"Green Bay","broadcasts":["NBC"],"away":buf,"home":gb,"odds":{"provider":"DraftKings","homeML":-137,"total":51.5},"books":{"fanduel":{"provider":"FanDuel","homeML":-140},"hardrockbet":{"provider":"Hard Rock Bet","homeML":-135}}}
class L:
    lg = "nfl"
    kind = "football"
    ev = {}
    def is_final(self, g):
        return g.get("state") == "post" and g.get("completed") is not False and "postpon" not in str(g.get("statusDetail") or "").lower()
    def score_known(self, g):
        return g.get("away", {}).get("score") not in (None, "") and g.get("home", {}).get("score") not in (None, "")
    def team_link(self, t, label=None):
        return '<a class="tlink" href="nfl/teams/%s/">%s</a>' % (t.get("id"), SP.esc(label or t.get("name")))
    def final_label(self, g):
        return g.get("finalLabel") or g.get("statusDetail") or "Final"
L = L()
print("FINAL\\n" + SP.hero(L, g))
print("OT\\n" + SP.hero(L, dict(g, statusDetail="Final/OT", finalLabel="Final/OT")))
print("POST\\n" + SP.hero(L, dict(g, statusDetail="Postponed", completed=False, away=dict(buf, score=None), home=dict(gb, score=None))))
`], { cwd: root, encoding: "utf8" });
check(py.status === 0, "finished-game main page helper ran" + (py.status ? " (" + (py.stderr || "").slice(0, 240) + ")" : ""));
const pyOut = py.stdout || "";
const pyPart = name => { const i = pyOut.indexOf(name + "\n"); const rest = pyOut.slice(i + name.length + 1); const n = rest.search(/\n(?:FINAL|OT|POST)\n/); return n < 0 ? rest : rest.slice(0, n); };
const pageFinal = pyPart("FINAL"), pageOt = pyPart("OT"), pagePost = pyPart("POST");
noBooks(pageFinal, "finished main page");
check(pageFinal.includes('class="match sb2"') && !pageFinal.includes("pv-match") && pageFinal.includes(">FINAL<"), "finished main page uses the B2 strip instead of the old score header");
check(pageFinal.includes("buf.png") && pageFinal.includes("gb.png") && pageFinal.includes("11-2") && pageFinal.includes("7-6") && pageFinal.includes("Lambeau Field, Green Bay") && pageFinal.includes("NBC"), "finished main page keeps logos, records and the venue row");
check(pageFinal.includes('class="s lead"') && pageFinal.includes(">40<") && pageFinal.includes('class="s trail"') && pageFinal.includes(">37<") && (pageFinal.match(/class="cue"/g) || []).length === 1, "finished main page marks the winner and dims the loser");
check(pageFinal.includes('class="f-L"') && pageFinal.includes('class="f-W"') && pageFinal.includes('href="nfl/teams/2/"') && !/DraftKings|FanDuel|Hard Rock|-110|51\.5/.test(pageFinal), "finished main page keeps form dots and team links, and no sportsbook");
check(pageOt.includes(">FINAL/OT<") && pageOt.includes('class="match sb2"'), "finished main page overtime reads FINAL/OT");
check(pagePost.includes("pv-match") && pagePost.includes("Postponed") && !pagePost.includes('class="match sb2"'), "a postponed page keeps the old header");

const delayed = html(game({ statusDetail: "Delayed", live: { situation: { text: null, possession: null, lastPlay: null } } }));
check(delayed.includes(">LIVE<") && delayed.includes(">Delayed<") && !delayed.includes('class="fb pos"'), "a delay keeps LIVE and puts the status in the clock slot");

const nba = {
  state: "in", statusDetail: "6:00 - 1st",
  away: { id: "1", abbr: "BOS", name: "Boston Celtics", short: "Celtics", score: "102", record: "20-5" },
  home: { id: "2", abbr: "NYK", name: "New York Knicks", short: "Knicks", score: "98", record: "18-7" },
  live: { situation: { possession: "1", text: "BOS ball", lastPlay: null } },
  odds, books, venue: "Madison Square Garden", city: "New York", broadcasts: ["ESPN"],
};
const hoop = S.html(nba, { lg: "nba", kind: "basketball", tz: "America/New_York", tzLabel: "ET" });
noBooks(hoop, "basketball");
check(/class="bar live s3"/.test(hoop) && !hoop.includes('class="fb') && hoop.includes(">102<") && hoop.includes(">98<"), "three-digit scores step down and basketball draws no football");
check(hoop.includes('class="s lead"') && hoop.includes('class="s trail"'), "basketball still marks the leader");

const held = S.html(game({ state: "post", statusDetail: "Postponed", completed: false, live: null }), Object.assign({}, opt, { held: true, heldText: "Postponed" }));
noBooks(held, "postponed");
check(held.includes(">POSTPONED<") && !/class="s(?: |")/.test(held) && !held.includes(">FINAL<"), "a postponed game shows the status and no score");

check(S.splitStatus("15:00 - 4th").period === "4th" && S.splitStatus("15:00 - 4th").clock === "15:00", "ESPN clock-first detail flips to period then clock");
check(S.splitStatus("End of 3rd").period === "End of 3rd" && !S.splitStatus("End of 3rd").clock, "end of quarter keeps the feed label");
check(S.possSide(game(), "football") === "home" && S.possSide(game(), "basketball") === null, "possession is football-only");

const css = fs.readFileSync(new URL("../site/assets/styles.css", import.meta.url), "utf8");
const swRule = css.slice(css.indexOf(".match.sb2 .sw{"), css.indexOf(".match.sb2 .sw{") + 220);
check(/\.match\.sb2 \.sw\{[^}]*width:auto/.test(swRule) && /height:auto/.test(swRule) && /margin-right:0/.test(swRule), "score wrapper resets the 10px legend swatch");
check(/^\.sw\{display:inline-block;width:10px;height:10px/.test(css.match(/\.sw\{[^}]+\}/)[0]), "global legend swatch stays 10px");

const site = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "site");
const types = { ".css": "text/css", ".woff2": "font/woff2", ".html": "text/html" };
const srv = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  if (u.pathname === "/") {
    res.writeHead(200, { "content-type": "text/html" });
    return res.end("<!doctype html><html><head><link rel=\"stylesheet\" href=\"/assets/styles.css\"></head><body><div id=\"host\"></div></body></html>");
  }
  const f = path.join(site, decodeURIComponent(u.pathname));
  if (!f.startsWith(site) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0, "127.0.0.1");
await new Promise(r => srv.on("listening", r));
const base = `http://127.0.0.1:${srv.address().port}/`;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
await page.goto(base, { waitUntil: "networkidle" });
const strips = { live, hoop };
await page.evaluate(strips => { window.__strips = strips; }, strips);

async function layout(width, key) {
  await page.setViewportSize({ width, height: 800 });
  return page.evaluate(k => {
    document.getElementById("host").innerHTML = window.__strips[k];
    const card = document.querySelector(".match.sb2");
    const mid = card.querySelector(".mid").getBoundingClientRect();
    const rows = [...card.querySelectorAll(".sw")].map(sw => {
      const cs = getComputedStyle(sw);
      const r = sw.getBoundingClientRect();
      const gap = r.right <= mid.left + 0.5 ? mid.left - r.right : mid.right <= r.left + 0.5 ? r.left - mid.right : 0;
      return { w: cs.width, h: cs.height, gap: Math.round(gap * 10) / 10 };
    });
    return { rows };
  }, key);
}

for (const width of [390, 1280]) {
  for (const key of ["live", "hoop"]) {
    const m = await layout(width, key);
    const bad = m.rows.filter(r => r.w === "10px" || r.h === "10px" || !(parseFloat(r.w) > 10) || !(parseFloat(r.h) > 10));
    const tight = m.rows.filter(r => r.gap < 10);
    check(m.rows.length === 2 && !bad.length, `${width}px ${key}: score wrapper is content-sized, not the 10px swatch (${m.rows.map(r => r.w + "×" + r.h).join(", ")})`);
    check(!tight.length, `${width}px ${key}: score-to-bubble gap is at least 10px (${m.rows.map(r => r.gap).join(", ")})`);
  }
}
await browser.close();
srv.close();

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
