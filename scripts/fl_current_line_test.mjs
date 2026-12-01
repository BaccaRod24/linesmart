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
const kicker = "Out-of-state prices below are for comparison only. Not available in Florida.";
const dkNote = "DraftKings is not a legal online sportsbook in Florida. These prices are a market reference only.";
const fdNote = "FanDuel is not a legal online sportsbook in Florida. These prices are a market reference only.";
check(html.noHrBooks.includes(kicker) && html.noHrBooks.includes("DraftKings · ESPN copy") && html.noHrBooks.includes(dkNote) && html.noHrBooks.includes("No Hard Rock Bet line for this game.") && html.noHrBooks.includes("\u22129.5") && html.noHrBooks.includes("\u2212110") && !html.noHrBooks.includes("<table") && !/-9\.5|-110/.test(html.noHrBooks), "FL with no Hard Rock line drops the book table for a DraftKings comparison block (" + text(html.noHrBooks).slice(0, 180) + ")");
check((html.bothBooks.match(/class="cmp-out"/g) || []).length === 2 && html.bothBooks.includes("FanDuel · The Odds API") && html.bothBooks.includes(dkNote) && html.bothBooks.includes(fdNote) && !html.bothBooks.includes("<table"), "FL with DraftKings and FanDuel and no Hard Rock line uses two blocks (" + text(html.bothBooks).slice(0, 160) + ")");
check(html.withHrBooks.includes("<table") && html.withHrBooks.includes("books") && !html.withHrBooks.includes(kicker), "FL with a Hard Rock line keeps the comparison table");
check(html.paBooks.includes("<table") && !html.paBooks.includes(kicker) && !html.paBooks.includes("not a legal online sportsbook"), "PA with only DraftKings keeps the book table (" + text(html.paBooks).slice(0, 120) + ")");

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

await browser.close();
srv.close();
console.log(`${fail ? "FAIL" : "PASS"} FL current line: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
