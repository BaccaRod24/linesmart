// Two-up slate cards at 1280 stay stacked when the card is under 800px.
// A value must stay inside its cell. No network and no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/card_twoup_test.mjs
import { chromium } from "playwright";
import fs from "fs";
import http from "http";
import path from "path";

delete process.env.ODDS_API_KEY;

let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("FAIL " + msg); } };

const book = (homeSpread, juice = -110) => ({
  homeSpread, awaySpread: -homeSpread,
  homeSpreadOdds: juice, awaySpreadOdds: juice,
  homeML: -150, awayML: 130, total: 45.5, overOdds: juice, underOdds: juice,
});
const side = (abbr) => ({ id: abbr, abbr, name: abbr + " Team", short: abbr, record: "1-1" });
function game(id, away, home, when, homeSpread = -3.5, juice = -110) {
  const dk = book(homeSpread, juice);
  return {
    id, state: "pre", completed: false, date: when,
    note: "", broadcasts: ["ESPN"], neutral: false,
    away: side(away), home: side(home),
    odds: Object.assign({ provider: "DraftKings" }, dk),
    books: { draftkings: dk, hardrockbet: book(-3), fanduel: book(-4) },
    move: { book: "draftkings", spread: { open: -3, cur: -3.5, delta: -0.5 }, total: { open: 44.5, cur: 45.5, delta: 1 } },
  };
}
const fixture = {
  league: { key: "nfl", name: "NFL", full: "NFL", kind: "football" },
  generated: "2026-11-28T17:15:00Z",
  windowDays: 10,
  teams: {},
  report: { upcoming: 3, withOdds: 3, providers: ["DraftKings"] },
  games: [
    game("a", "CAR", "TB", "2026-11-29T18:00:00Z", -14.5, -106),
    game("b", "KC", "LAR", "2026-11-29T21:00:00Z"),
    game("c", "BUF", "NE", "2026-11-30T18:00:00Z"),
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
  if (u === "/data/pages.json") {
    res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
    return res.end(JSON.stringify({ generated: false }));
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
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
await page.addInitScript(() => {
  localStorage.setItem("ls-age-ok", "1");
  localStorage.setItem("ls-state", "PA");
});
const errors = [];
page.on("pageerror", e => errors.push(String(e)));
await page.goto(base + "#/l/nfl", { waitUntil: "load" });
await page.waitForSelector("#app a.game", { timeout: 15000 });
const cards = await page.evaluate(() => [...document.querySelectorAll("#app a.game.c0")].map(a => {
  const w = a.getBoundingClientRect().width;
  const gbody = a.querySelector(".gbody");
  const tside = a.querySelector(".tside");
  const bk = a.querySelector(".bk3");
  const tr = tside ? tside.getBoundingClientRect() : null;
  const br = bk ? bk.getBoundingClientRect() : null;
  const cells = [...a.querySelectorAll(".bk3-v")].map(el => {
    const cr = el.getBoundingClientRect();
    const spill = [...el.querySelectorAll("b, small")].some(k => {
      const r = k.getBoundingClientRect();
      return r.right > cr.right + 1 || r.left < cr.left - 1;
    });
    return spill || el.scrollWidth > el.clientWidth + 1;
  });
  return {
    w: Math.round(w),
    display: gbody ? getComputedStyle(gbody).display : "",
    stacked: !!(tr && br && br.top >= tr.bottom - 2),
    beside: !!(tr && br && br.left >= tr.right - 4 && br.top < tr.bottom),
    overflow: cells.some(Boolean),
    cells: cells.length,
  };
}));

const narrow = cards.filter(c => c.w < 800);
const wide = cards.filter(c => c.w >= 800);
check(narrow.length >= 2, `1280 has two-up cards under 800px (${narrow.map(c => c.w).join(", ")})`);
check(narrow.every(c => c.display !== "grid" && c.stacked && !c.beside), `cards under 800px stack (${JSON.stringify(narrow)})`);
check(wide.length >= 1 && wide.every(c => c.display === "grid" && c.beside), `a card at least 800px wide sits side by side (${JSON.stringify(wide)})`);
check(cards.every(c => c.cells > 0 && !c.overflow), `no value overflows its cell (${JSON.stringify(cards.map(c => c.w + (c.overflow ? " OVER" : "")))})`);
check(!errors.length, `no page errors (${errors[0] || ""})`);

async function phone(width) {
  await page.setViewportSize({ width, height: 844 });
  await page.goto(base + "#/l/nfl", { waitUntil: "load" });
  await page.waitForSelector("#app a.game .bk3-v b", { timeout: 15000 });
  return page.evaluate(() => {
    const card = [...document.querySelectorAll("#app a.game")].find(a => a.innerText.includes("14.5"));
    const row = card && card.querySelector(".bk3-g");
    const vals = row ? [...row.querySelectorAll(".bk3-v")] : [];
    const boxes = vals.map(el => {
      const cr = el.getBoundingClientRect();
      const bits = [...el.querySelectorAll("b, small")].map(k => k.getBoundingClientRect());
      return {
        top: cr.top,
        left: Math.min(...bits.map(r => r.left)),
        right: Math.max(...bits.map(r => r.right)),
        dir: getComputedStyle(el).flexDirection,
        spill: bits.some(r => r.right > cr.right + 1 || r.left < cr.left - 1),
      };
    });
    const lines = [];
    for (const b of boxes) {
      const line = lines.find(row => Math.abs(row[0].top - b.top) < 8);
      if (line) line.push(b); else lines.push([b]);
    }
    const gaps = lines.flatMap(line => line.slice(1).map((b, i) => b.left - line[i].right));
    return { gaps, dir: boxes[0] && boxes[0].dir, spill: boxes.some(b => b.spill), n: boxes.length };
  });
}
const at360 = await phone(360);
const at390 = await phone(390);
check(at360.n === 6 && at360.gaps.length >= 4 && Math.min(...at360.gaps) >= 26 && !at360.spill, `360 two-digit spread keeps about 26px between values (${JSON.stringify(at360)})`);
check(at390.dir === "row" && !at390.spill, `390 keeps the price on one line (${JSON.stringify(at390)})`);

await browser.close();
srv.close();

console.log(fail ? `FAIL two-up: ${pass} passed, ${fail} failed` : `PASS two-up: ${pass}/${pass}`);
process.exit(fail ? 1 : 0);
