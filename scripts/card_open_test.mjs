// Opening line on the three-book card. The label is move.spread.open, never the current line.
// Negative spreads use a true minus (U+2212). No network and no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/card_open_test.mjs
import { chromium } from "playwright";
import fs from "fs";
import http from "http";
import path from "path";

delete process.env.ODDS_API_KEY;

const MINUS = "\u2212";
let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("FAIL " + msg); } };

const css = fs.readFileSync("site/assets/styles.css", "utf8");
check(css.includes(".bk3-ln .oc-open{font-size:11px;font-weight:500;letter-spacing:.01em;color:var(--mute);margin-top:1px;max-width:100%}"), "open label CSS is the reviewed rule");
check(css.includes(".bk3-c.is-na{opacity:1;color:var(--mute)}"), "unavailable book cells stay full opacity");
check(css.includes(".bk3-c.bk3-sp{justify-content:flex-start}"), "spread cells align to the top");

const book = (homeSpread) => ({
  homeSpread, awaySpread: -homeSpread,
  homeSpreadOdds: -110, awaySpreadOdds: -110,
  homeML: -150, awayML: 130, total: 45.5, overOdds: -110, underOdds: -110,
});
const side = (abbr) => ({ id: abbr, abbr, name: abbr, short: abbr, record: "1-1" });
function game(id, away, home, homeOpen, homeCur) {
  const dk = book(homeCur);
  const g = {
    id, state: "pre", completed: false, date: "2026-11-29T18:00:00Z",
    note: "", broadcasts: [], neutral: false,
    away: side(away), home: side(home),
    odds: Object.assign({ provider: "DraftKings" }, dk),
    books: {
      draftkings: dk,
      hardrockbet: book(homeCur - 0.5),
      fanduel: book(homeCur + 0.5),
    },
    move: { book: "draftkings", points: 1, spread: { cur: homeCur } },
  };
  if (homeOpen !== null) g.move.spread.open = homeOpen;
  return g;
}
// DAL @ SEA: current home −6, recorded open −4.5 (DAL +4.5 / SEA −4.5). Not the current ±6.
// NO @ CIN: recorded open −10. A third game has a current line and no recorded open.
const fixture = {
  league: { key: "nfl", name: "NFL", full: "NFL", kind: "football" },
  generated: "2026-11-28T17:15:00Z",
  windowDays: 10,
  teams: {},
  report: { upcoming: 3, withOdds: 3, providers: ["DraftKings"] },
  games: [
    game("dal-sea", "DAL", "SEA", -4.5, -6),
    game("no-cin", "NO", "CIN", -10, -9.5),
    game("no-open", "BUF", "NE", null, 3),
  ],
};

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".webmanifest": "application/manifest+json" };
const root = "site";
const srv = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (u === "/data/nfl/index.json") {
    res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
    return res.end(JSON.stringify(fixture));
  }
  let f = path.join(root, u);
  if (f.endsWith(path.sep) || (fs.existsSync(f) && fs.statSync(f).isDirectory())) f = path.join(f, "index.html");
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
await new Promise(r => srv.once("listening", r));
const base = `http://127.0.0.1:${srv.address().port}/`;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
await page.addInitScript(() => {
  localStorage.setItem("ls-age-ok", "1");
  localStorage.setItem("ls-state", "PA");
});
const errors = [];
page.on("pageerror", e => errors.push(String(e)));
await page.goto(base + "#/l/nfl", { waitUntil: "load" });
await page.waitForSelector("#app a.game", { timeout: 15000 });
const cards = await page.evaluate(() => [...document.querySelectorAll("#app a.game")].map(a => ({
  text: a.innerText,
  spreadJustify: getComputedStyle(a.querySelector(".bk3-sp") || a).justifyContent,
})));
await browser.close();
srv.close();

const by = (abbr) => cards.find(c => c.text.includes(abbr)) || { text: "", spreadJustify: "" };
const dal = by("DAL");
const cin = by("CIN");
const buf = by("BUF");
check(dal.text.includes("Open +4.5") && dal.text.includes("Open " + MINUS + "4.5"), `DAL@SEA open is +4.5 and ${MINUS}4.5 (${dal.text.slice(0, 220)})`);
check(!dal.text.includes("Open +6") && !dal.text.includes("Open " + MINUS + "6") && !dal.text.includes("Open -6") && !dal.text.includes("Open -4.5"), "DAL@SEA does not label the current line as Open");
check(dal.text.includes("SEA " + MINUS + "6") && !dal.text.includes("SEA -6"), "DAL@SEA spread uses a true minus");
check(cin.text.includes("Open " + MINUS + "10") && cin.text.includes("Open +10"), `NO@CIN open is ${MINUS}10 (${cin.text.slice(0, 180)})`);
check(!cin.text.includes("Open -10"), "NO@CIN open minus is not a hyphen");
check(!buf.text.includes("Open"), `a game with no recorded open has no Open label (${buf.text.slice(0, 120)})`);
check(dal.spreadJustify === "flex-start", `spread cells align to the top (${dal.spreadJustify})`);
check(!errors.length, `no page errors (${errors[0] || ""})`);

console.log(fail ? `FAIL card open: ${pass} passed, ${fail} failed` : `PASS card open: ${pass}/${pass}`);
process.exit(fail ? 1 : 0);
