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
check(css.includes(".bk3-open{margin:2px 0 0;padding-top:6px;border-top:1px solid var(--line);font-size:var(--fs-xs);font-weight:500;line-height:1.4;color:var(--dim)}"), "open caption CSS is the reviewed rule");
check(css.includes(".bk3-open b{font-weight:600;color:var(--mute)}"), "open caption numbers use mute");
check(!css.includes("opacity:.48"), "book columns are not dimmed");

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
  open: (a.querySelector(".bk3-open") || {}).innerText || "",
})));
await browser.close();
srv.close();

const by = (abbr) => cards.find(c => c.text.includes(abbr)) || { text: "", open: "" };
const dal = by("DAL");
const cin = by("CIN");
const buf = by("BUF");
check(dal.open.includes("DraftKings open:") && dal.open.includes("SEA " + MINUS + "4.5"), `DAL@SEA caption uses the recorded open SEA ${MINUS}4.5 (${dal.open})`);
check(!dal.open.includes(MINUS + "6") && !dal.open.includes("-6") && !dal.open.includes("-4.5") && !dal.text.includes("Open -4.5"), "DAL@SEA caption is the recorded open, not the current line");
check(dal.text.includes(MINUS + "6") && !dal.text.includes("-6"), "DAL@SEA spread uses a true minus");
check(cin.open.includes("DraftKings open:") && cin.open.includes("CIN " + MINUS + "10"), `NO@CIN caption is the recorded open ${MINUS}10 (${cin.open})`);
check(!cin.open.includes("-10") && !cin.text.includes("Open -10"), "NO@CIN open minus is not a hyphen");
check(!buf.open && !buf.text.includes("Open"), `a game with no recorded open has no Open label (${buf.text.slice(0, 120)})`);
check(!errors.length, `no page errors (${errors[0] || ""})`);

console.log(fail ? `FAIL card open: ${pass} passed, ${fail} failed` : `PASS card open: ${pass}/${pass}`);
process.exit(fail ? 1 : 0);
