// Florida game-page hero: Hard Rock Bet when it has posted, otherwise the empty state.
// Never the ESPN/DraftKings line. Other states still use g.odds. No Odds API.
// Usage: env -u ODDS_API_KEY node scripts/fl_current_line_test.mjs
import { chromium } from "playwright";
import http from "http";
import fs from "fs";
import path from "path";

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const site = path.join(root, "site");
let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("FAIL " + msg); } };
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon" };
const srv = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (p.endsWith("/")) p += "index.html";
  const f = path.join(site, p);
  if (!f.startsWith(site) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
await new Promise(r => srv.on("listening", r));
const base = `http://127.0.0.1:${srv.address().port}/`;

const dk = { provider: "DraftKings", source: "ESPN", homeSpread: -9.5, awaySpread: 9.5, homeSpreadOdds: -110, awaySpreadOdds: -110, homeML: -150, awayML: 130, total: 51.5, overOdds: -105, underOdds: -115 };
const hr = { provider: "Hard Rock Bet", source: "The Odds API", stale: false, homeSpread: -2.5, awaySpread: 2.5, homeSpreadOdds: -108, awaySpreadOdds: -112, homeML: -140, awayML: 120, total: 48, overOdds: -110, underOdds: -110 };
const sides = { away: { abbr: "KC" }, home: { abbr: "LAR" } };

const browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const ctx = await browser.newContext();
await ctx.addInitScript(() => localStorage.setItem("ls-state", "FL"));
await ctx.route(/ipdata\.info|the-odds-api|api\.odds|espn|googleapis|cloudflareinsights/, r => r.abort());
const page = await ctx.newPage();
await page.goto(base, { waitUntil: "domcontentloaded" });
await page.waitForFunction(() => window.LSApp && window.LSApp.linesCard && window.LSApp.booksCard && window.LSApp.meta && window.LSApp.meta() && window.LSGeo && window.LSGeo.current && window.LSGeo.current().state === "FL", { timeout: 20000 });
const intros = await page.evaluate(() => {
  const shown = sel => {
    const el = document.querySelector(sel);
    if (!el || el.hidden || getComputedStyle(el).display === "none") return "";
    return el.textContent.replace(/\s+/g, " ");
  };
  const fl = shown("[data-books-fl]");
  const flDefaultHidden = !!(document.querySelector("[data-books-default]") || {}).hidden;
  window.LSGeo.setState("PA");
  const pa = shown("[data-books-default]");
  const paFlHidden = !!(document.querySelector("[data-books-fl]") || {}).hidden;
  window.LSGeo.setState("FL");
  return { fl, pa, flDefaultHidden, paFlHidden };
});
check(intros.flDefaultHidden && !/DraftKings|FanDuel/.test(intros.fl) && /Hard Rock Bet/.test(intros.fl), "FL homepage intro does not name other books (" + intros.fl.slice(0, 180) + ")");
check(intros.paFlHidden && /DraftKings/.test(intros.pa) && /FanDuel/.test(intros.pa), "other states still see DraftKings and FanDuel in the intro");

const fd = { provider: "FanDuel", source: "The Odds API", stale: false, homeSpread: -3, awaySpread: 3, homeSpreadOdds: -108, awaySpreadOdds: -112, homeML: -155, awayML: 135, total: 44, overOdds: -110, underOdds: -110 };
const html = await page.evaluate(({ dk, hr, fd, sides }) => {
  const game = books => ({ ...sides, odds: dk, oddsSource: "ESPN", books, state: "pre" });
  const card = books => window.LSApp.linesCard(game(books), "football");
  const cmp = books => window.LSApp.booksCard(game(books), "football", "nfl");
  const withHr = card({ hardrockbet: hr, draftkings: { ...dk, stale: false } });
  const noHr = card({ draftkings: { ...dk, stale: false } });
  const stale = card({ hardrockbet: { ...hr, stale: true }, draftkings: { ...dk, stale: false } });
  const noHrBooks = cmp({ draftkings: { ...dk, stale: false } });
  const bothBooks = cmp({ draftkings: { ...dk, stale: false }, fanduel: fd });
  const withHrBooks = cmp({ hardrockbet: hr, draftkings: { ...dk, stale: false }, fanduel: fd });
  window.LSGeo.setState("PA");
  const pa = card({ hardrockbet: hr, draftkings: { ...dk, stale: false } });
  const paBooks = cmp({ draftkings: { ...dk, stale: false } });
  return { withHr, noHr, stale, pa, noHrBooks, bothBooks, withHrBooks, paBooks };
}, { dk, hr, fd, sides });

const text = s => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
check(html.withHr.includes("Current line · Hard Rock Bet") && !html.withHr.includes("DraftKings") && !html.withHr.includes("FanDuel") && html.withHr.includes("2.5") && !html.withHr.includes("9.5"), "FL with a Hard Rock line leads with Hard Rock Bet, not DraftKings (" + text(html.withHr).slice(0, 140) + ")");
check(html.noHr.includes("No Hard Rock Bet line for this game.") && html.noHr.includes("Current line · Hard Rock Bet") && !html.noHr.includes("DraftKings") && !html.noHr.includes("FanDuel") && !html.noHr.includes("9.5"), "FL with no Hard Rock line is the empty state and does not fall back (" + text(html.noHr) + ")");
check(html.stale.includes("No Hard Rock Bet line for this game.") && !html.stale.includes("9.5") && !html.stale.includes("DraftKings"), "FL ignores a stale Hard Rock line and a DraftKings fallback (" + text(html.stale) + ")");
check(html.pa.includes("Current line · DraftKings") && html.pa.includes("9.5") && !html.pa.includes("No Hard Rock Bet line"), "PA still leads with the ESPN/DraftKings line (" + text(html.pa).slice(0, 120) + ")");
check(html.noHrBooks.includes("No Hard Rock Bet line for this game.") && !/DraftKings|FanDuel/.test(html.noHrBooks) && !html.noHrBooks.includes("9.5") && !html.noHrBooks.includes("\u22129.5") && !html.noHrBooks.includes("<table"), "FL with no Hard Rock line names no other book and shows no prices (" + text(html.noHrBooks).slice(0, 180) + ")");
check(!/DraftKings|FanDuel/.test(html.bothBooks) && html.bothBooks.includes("No Hard Rock Bet line for this game.") && !html.bothBooks.includes("<table") && !html.bothBooks.includes("44"), "FL with only DraftKings and FanDuel is the empty state (" + text(html.bothBooks).slice(0, 160) + ")");
check(html.withHrBooks.includes("<table") && /Hard Rock Bet/.test(html.withHrBooks) && !/DraftKings|FanDuel/.test(html.withHrBooks) && !html.withHrBooks.includes("Not available"), "FL with a Hard Rock line keeps only that book (" + text(html.withHrBooks).slice(0, 160) + ")");
check(html.paBooks.includes("<table") && /DraftKings/.test(html.paBooks) && !html.paBooks.includes("not a legal online sportsbook"), "PA with only DraftKings keeps the book table (" + text(html.paBooks).slice(0, 120) + ")");

const rows = await page.evaluate(hr => {
  window.LSGeo.setState("FL");
  const g = {
    id: "tb-open",
    date: "2026-11-29T18:00:00Z",
    away: { abbr: "CAR", name: "Carolina Panthers", short: "Panthers" },
    home: { abbr: "TB", name: "Tampa Bay Buccaneers", short: "Buccaneers" },
    state: "pre",
    books: { hardrockbet: hr },
    move: { book: "hardrockbet", spread: { open: -4.5, cur: -2.5, delta: 2 }, total: { open: 44.5, cur: 43, delta: -1.5 }, notable: [] },
  };
  const away = window.LSApp.teamRow(g.away, g, "away", "football", true, hr);
  const home = window.LSApp.teamRow(g.home, g, "home", "football", true, hr);
  const card = window.LSApp.gameTile(g, "nfl", "football");
  window.LSGeo.setState("PA");
  const pa = window.LSApp.teamRow(g.away, g, "away", "football", false);
  return { away, home, pa, card };
}, hr);
const cardText = text(rows.card);
check(rows.card.includes('class="bk3-open"') && cardText.includes("Open: TB \u22124.5") && cardText.includes("total 44.5") && !rows.home.includes("oc-open") && !rows.away.includes("oc-open") && !/DraftKings|FanDuel|\bDK\b|\bFD\b/.test(rows.card), "FL Hard Rock card puts the open on the caption and names no other book (" + cardText.slice(0, 180) + ")");
check(rows.home.includes("<b>\u22122.5") && rows.home.includes("\u2212140") && !rows.home.includes("<b>-2.5") && !rows.home.includes(">-140<") && rows.away.includes("<b>+2.5"), "FL Hard Rock chips use a true minus (" + text(rows.home).slice(0, 140) + ")");
check(!rows.pa.includes("oc-open") && !rows.pa.includes("DraftKings"), "PA team row stays unlabeled; Open stays on the three-book grid");

const off = await page.evaluate(dkLine => {
  window.LSGeo.setState("PA");
  const sides = {
    away: { abbr: "BOS", name: "Boston Celtics", short: "Celtics", record: "10-5" },
    home: { abbr: "NY", name: "New York Knicks", short: "Knicks", record: "8-7" },
  };
  const live = {
    ...sides, id: "live-off", state: "in", statusDetail: "Q1 5:05",
    odds: dkLine,
    books: {
      draftkings: { ...dkLine, stale: true, reason: "game started" },
      fanduel: { stale: true, reason: "game started" },
      hardrockbet: { stale: true, reason: "game started" },
    },
  };
  const partial = {
    ...sides, id: "live-part", state: "in",
    odds: dkLine,
    books: {
      hardrockbet: { provider: "Hard Rock Bet", stale: false, homeSpread: -3, awaySpread: 3, homeSpreadOdds: -110, awaySpreadOdds: -110, homeML: -150, awayML: 130, total: 220.5, overOdds: -110, underOdds: -110 },
      draftkings: { ...dkLine, stale: true, reason: "game started" },
      fanduel: { stale: true, reason: "game started" },
    },
  };
  const tile = window.LSApp.gameTile(live, "nba", "basketball");
  const part = window.LSApp.gameTile(partial, "nba", "basketball");
  const lines = window.LSApp.linesCard(live, "basketball");
  const books = window.LSApp.booksCard(live, "basketball", "nba");
  window.LSGeo.setState("FL");
  const flLive = window.LSApp.gameTile(live, "nba", "basketball");
  return { tile, part, lines, books, flLive };
}, dk);
const offText = s => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
check(/Off board, live/.test(off.tile) && !/Lines not posted yet/.test(off.tile) && !/>—</.test(off.tile), "a live game with no live line says Off board, live (" + offText(off.tile).slice(0, 160) + ")");
check(/Off board, live/.test(off.part) && /Hard Rock/.test(off.part) && !/>—</.test(off.part), "a live book with no number is Off board, live; a posted book stays (" + offText(off.part).slice(0, 180) + ")");
check(/Off board, live/.test(off.lines) && /Off board, live/.test(off.books), "the game page line and comparison say Off board, live");
check(/Off board, live/.test(off.flLive) && !/DraftKings|FanDuel/.test(off.flLive), "FL live with no Hard Rock line is Off board, live and names no other book");

// Display text only: an ASCII hyphen before a digit is a price bug. Titles, aria labels, and hrefs are not checked.
const hyphenDigit = s => /-\d/.test(s);
const oddsText = await page.evaluate(() => {
  const g = {
    away: { abbr: "CAR", short: "Panthers", name: "Carolina Panthers" },
    home: { abbr: "TB", short: "Buccaneers", name: "Tampa Bay Buccaneers" },
    state: "pre",
    odds: { provider: "DraftKings", awaySpread: 3.5, homeSpread: -3.5, awaySpreadOdds: -114, homeSpreadOdds: -105, awayML: 156, homeML: -186, total: 43.5, overOdds: -114, underOdds: -105 },
    books: {
      draftkings: { stale: false, awaySpread: 3.5, homeSpread: -3.5, awaySpreadOdds: -114, homeSpreadOdds: -105, awayML: 156, homeML: -186, total: 43.5, overOdds: -114, underOdds: -105 },
      fanduel: { stale: false, source: "The Odds API", awaySpread: 3, homeSpread: -3, awaySpreadOdds: 100, homeSpreadOdds: -120, awayML: 150, homeML: -170, total: 44.5, overOdds: -108, underOdds: -112 },
      hardrockbet: { stale: false, source: "The Odds API", awaySpread: 3.5, homeSpread: -3.5, awaySpreadOdds: -110, homeSpreadOdds: -110, awayML: 160, homeML: -190, total: 44, overOdds: -110, underOdds: -110 },
    },
  };
  const textOf = (html, sel) => [...new DOMParser().parseFromString(`<div>${html}</div>`, "text/html").querySelectorAll(sel)].map(e => e.textContent.replace(/\s+/g, " ").trim());
  window.LSGeo.setState("PA");
  const grid = textOf(window.LSApp.booksGrid(g, "football"), ".bk3-v b, .bk3-v small");
  window.LSGeo.setState("FL");
  const hero = textOf(window.LSApp.linesCard(g, "football"), "td.num");
  return { grid, hero };
});
check(oddsText.grid.length > 0 && oddsText.grid.some(t => t.includes("\u2212")) && oddsText.grid.every(t => !hyphenDigit(t)), "PA booksGrid juice and prices use a true minus (" + oddsText.grid.slice(0, 4).join(" | ") + ")");
check(oddsText.hero.length > 0 && oddsText.hero.some(t => t.includes("\u2212")) && oddsText.hero.every(t => !hyphenDigit(t)), "FL Current line numbers use a true minus (" + oddsText.hero.join(" | ") + ")");

// Florida UFC: Hard Rock Bet, or the empty state. No DraftKings / FanDuel names or prices.
await page.addScriptTag({ url: base + "assets/line-core.js" });
await page.addScriptTag({ url: base + "assets/ufc.js" });
await page.addScriptTag({ url: base + "assets/preview.js" });
await page.waitForFunction(() => window.LSUfc && window.LSUfc.league && window.LSPreview && window.LSPreview.ufcStatic);
const ufc = await page.evaluate(() => {
  const dk = { provider: "DraftKings", source: "ESPN (DraftKings)", awayML: 187, homeML: -227, total: 2.5, overOdds: -133, underOdds: -107 };
  const hr = { provider: "Hard Rock Bet", source: "The Odds API", stale: false, awayML: 154, homeML: -174, total: 1.5, overOdds: -115, underOdds: -105 };
  const fd = { provider: "FanDuel", source: "The Odds API", stale: false, awayML: 211, homeML: -255, total: 4.5, overOdds: -101, underOdds: -119 };
  const side = (id, name, short) => ({ id, name, short, abbr: short.replace(/[^A-Z]/g, "").slice(0, 8) || "X", record: "10-1" });
  const bout = (id, books, odds) => ({
    id, name: "Alex Smith vs Bob Jones", date: "2026-12-06T03:00:00Z", state: "pre", rounds: 3, weightClass: "Welterweight",
    segment: "main", segmentName: "Main Card", event: { id: "e1", name: "UFC Fight Night" },
    away: side("a" + id, "Alex Smith", "A. Smith"), home: side("h" + id, "Bob Jones", "B. Jones"),
    odds: odds || null, oddsSource: odds ? "ESPN core odds (DraftKings)" : null, books: books || {},
  });
  const withHr = bout("b1", { hardrockbet: hr, draftkings: { ...dk, source: "ESPN (DraftKings)" }, fanduel: fd }, dk);
  const noHr = bout("b2", { draftkings: { ...dk, source: "ESPN (DraftKings)" }, fanduel: fd }, dk);
  const data = {
    league: { full: "UFC (Mixed Martial Arts)" }, windowDays: 45,
    report: { upcoming: 2, withOdds: 2, providers: ["DraftKings"] },
    events: [{ id: "e1", name: "UFC Fight Night", date: "2026-12-06T03:00:00Z", state: "pre", bouts: ["b1", "b2"], segments: [{ key: "main", name: "Main Card" }], venue: "Arena", city: "Miami" }],
    games: [withHr, noHr],
  };
  const banned = html => {
    const text = html.replace(/<[^>]+>/g, " ");
    const words = text.match(/DraftKings|FanDuel|\bDK\b|\bFD\b/g) || [];
    const prices = ["187", "227", "2.5", "133", "107", "211", "255", "4.5", "101", "119"].filter(n => text.includes(n));
    return { words, prices };
  };
  window.LSGeo.setState("FL");
  const flLeague = window.LSUfc.league(data, "ufc", "upcoming");
  const flCard = window.LSUfc.boutTile(noHr, "ufc");
  const flHrCard = window.LSUfc.boutTile(withHr, "ufc");
  const hist = { books: { draftkings: [["2026-12-01T00:00:00Z", { hml: -227, aml: 187, tot: 2.5 }]] }, open: { draftkings: { hml: -227, aml: 187, tot: 2.5 } } };
  const flMove = window.LSApp.lineMoveSection({ game: noHr, history: hist }, noHr, "mma").html;
  const flLines = window.LSApp.linesCard(noHr, "mma");
  const flLinesHr = window.LSApp.linesCard(withHr, "mma");
  document.body.dataset.lg = "ufc";
  const pre = document.createElement("section");
  pre.className = "sx-pre";
  pre.innerHTML = '<a class="sx-pre-row" data-book="draftkings"><span class="sx-pre-line"><span class="sx-pre-bit">SMITH +187</span><span class="sx-pre-bit">JONES -227</span></span></a>';
  document.body.appendChild(pre);
  const more = document.createElement("section");
  more.className = "seo-more";
  more.innerHTML = '<div class="card pv-summary"><p>Alex Smith meets Bob Jones. DraftKings has Alex Smith as the moneyline favorite (-227), with Bob Jones at +187. The total is 2.5 rounds.</p></div>';
  document.body.appendChild(more);
  window.LSPreview.ufcStatic();
  const flStatic = pre.innerText + " " + more.innerText;
  window.LSGeo.setState("PA");
  const paLeague = window.LSUfc.league(data, "ufc", "upcoming");
  const paLines = window.LSApp.linesCard(noHr, "mma");
  window.LSPreview.ufcStatic();
  const paStatic = pre.innerText;
  return {
    fl: banned(flLeague + flCard + flHrCard + flMove + flLines + flLinesHr),
    flLeague, flCard, flHrCard, flMove, flLines, flLinesHr, flStatic,
    paHasDk: /DraftKings/.test(paLeague) && paLeague.includes("187") && /DraftKings/.test(paLines),
    paStaticHasPrice: paStatic.includes("187"),
    paNoEmpty: !paLeague.includes("No Hard Rock Bet line"),
  };
});
const flHit = ufc.fl.words.concat(ufc.fl.prices);
check(!flHit.length && /No Hard Rock Bet line for this fight\./.test(ufc.flCard) && /No Hard Rock Bet line for this fight\./.test(ufc.flLines) && !ufc.flMove, "FL UFC cards and the fight line hide DraftKings, FanDuel and their prices (" + (flHit.join(",") || "clean") + ")");
check(/Hard Rock Bet/.test(ufc.flHrCard) && ufc.flHrCard.includes("154") && ufc.flHrCard.includes("1.5") && !ufc.flHrCard.includes("187"), "FL UFC card with a Hard Rock line shows that line (" + ufc.flHrCard.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").slice(0, 180) + ")");
check(/Current line · Hard Rock Bet/.test(ufc.flLinesHr) && ufc.flLinesHr.includes("154") && !ufc.flLinesHr.includes("187"), "FL fight page leads with Hard Rock Bet when it has posted");
check(/No Hard Rock Bet line/.test(ufc.flStatic) && !/187|227|DraftKings|FanDuel/.test(ufc.flStatic), "FL static UFC prices and the DraftKings summary are removed (" + ufc.flStatic.replace(/\s+/g, " ").slice(0, 160) + ")");
check(ufc.paHasDk && ufc.paStaticHasPrice && ufc.paNoEmpty, "PA UFC page still shows the DraftKings line");

await page.setViewportSize({ width: 390, height: 844 });
const clocks = await page.evaluate(() => {
  const rows = ["2nd half · 3:56", "Q1 · 5:05", "1st · 12:04"].map(label => {
    const a = document.createElement("a");
    a.className = "lt-row lt-in";
    a.innerHTML = `<div class="lt-st"><span class="lt-clk"><span class="live-dot"></span>${label}</span></div><div class="lt-body"><div class="lt-tm"><span class="lt-n">Away</span><b class="lt-sc">12</b></div><div class="lt-tm"><span class="lt-n">Home</span><b class="lt-sc">9</b></div></div>`;
    document.body.appendChild(a);
    const clk = a.querySelector(".lt-clk");
    const tm = a.querySelector(".lt-tm");
    const cr = clk.getBoundingClientRect();
    const tr = tm.getBoundingClientRect();
    return { label, above: cr.bottom <= tr.top + 1, oneLine: clk.scrollHeight <= clk.clientHeight + 2, overflow: clk.scrollWidth > clk.clientWidth + 2 };
  });
  return rows;
});
for (const row of clocks) {
  check(row.above && row.oneLine && !row.overflow, `live clock stays on one line above the teams at 390px (${row.label}, above=${row.above}, oneLine=${row.oneLine}, overflow=${row.overflow})`);
}

const odds = await page.evaluate(() => {
  const A = window.LSApp;
  const meta = { freshness: { gameInterval: 30, leagues: {
    nfl: { pulledAt: "2026-12-14T01:00:00Z", inWindow: true, upcoming: 3 },
    mlb: { pulledAt: "2026-10-01T00:00:00Z", inWindow: false, upcoming: 0 },
  } }, hardrock: { asOf: "2026-12-14T00:00:00Z" } };
  return {
    at: A.oddsPullAt(meta),
    fresh: A.oddsIsStale(meta, Date.parse("2026-12-14T01:30:00Z")) === false,
    stale: A.oddsIsStale(meta, Date.parse("2026-12-14T01:46:00Z")) === true,
    limit: A.oddsStaleAfterMin(meta),
    slow: A.oddsStaleAfterMin({ freshness: { gameInterval: 60, leagues: {} }, hardrock: {} }),
  };
});
check(odds.at === "2026-12-14T01:00:00Z" && odds.fresh && odds.stale && odds.limit === 45 && odds.slow === 90, "odds clock uses the newest in-window pull and goes stale at 45 minutes (" + JSON.stringify(odds) + ")");

await browser.close();
srv.close();
console.log(`${fail ? "FAIL" : "PASS"} FL current line: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
