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
await page.waitForFunction(() => window.LSApp && window.LSApp.linesCard && window.LSGeo && window.LSGeo.current && window.LSGeo.current().state === "FL", { timeout: 20000 });

const html = await page.evaluate(({ dk, hr, sides }) => {
  const card = g => window.LSApp.linesCard({ ...sides, odds: dk, oddsSource: "ESPN", books: g.books, state: "pre" }, "football");
  const withHr = card({ books: { hardrockbet: hr, draftkings: { ...dk, stale: false } } });
  const noHr = card({ books: { draftkings: { ...dk, stale: false } } });
  const stale = card({ books: { hardrockbet: { ...hr, stale: true }, draftkings: { ...dk, stale: false } } });
  window.LSGeo.setState("PA");
  const pa = card({ books: { hardrockbet: hr, draftkings: { ...dk, stale: false } } });
  return { withHr, noHr, stale, pa };
}, { dk, hr, sides });

const text = s => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
check(html.withHr.includes("Current line · Hard Rock Bet") && !html.withHr.includes("DraftKings") && !html.withHr.includes("FanDuel") && html.withHr.includes("2.5") && !html.withHr.includes("9.5"), "FL with a Hard Rock line leads with Hard Rock Bet, not DraftKings (" + text(html.withHr).slice(0, 140) + ")");
check(html.noHr.includes("No Hard Rock Bet line for this game.") && html.noHr.includes("Current line · Hard Rock Bet") && !html.noHr.includes("DraftKings") && !html.noHr.includes("FanDuel") && !html.noHr.includes("9.5"), "FL with no Hard Rock line is the empty state and does not fall back (" + text(html.noHr) + ")");
check(html.stale.includes("No Hard Rock Bet line for this game.") && !html.stale.includes("9.5") && !html.stale.includes("DraftKings"), "FL ignores a stale Hard Rock line and a DraftKings fallback (" + text(html.stale) + ")");
check(html.pa.includes("Current line · DraftKings") && html.pa.includes("9.5") && !html.pa.includes("No Hard Rock Bet line"), "PA still leads with the ESPN/DraftKings line (" + text(html.pa).slice(0, 120) + ")");

await browser.close();
srv.close();
console.log(`${fail ? "FAIL" : "PASS"} FL current line: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
