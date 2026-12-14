// B2 game-page score strip: live, pregame, final, tie, halftime, OT, possession, and no sportsbook names.
// Markup checks are pure. The layout check loads styles.css in Chromium (the .sw legend swatch must not shrink the score).
// No network and no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/score_strip_test.mjs
import { createRequire } from "module";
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
