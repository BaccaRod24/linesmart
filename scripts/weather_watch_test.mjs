// #/weather renders one list item per flagged outdoor game (and skips the rest).
// Fixture data only: does not read the Odds API. Usage: node scripts/weather_watch_test.mjs
import { chromium } from "playwright";
import http from "http";
import fs from "fs";
import path from "path";

let fail = 0, pass = 0;
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} wx-watch: ${msg}`); ok ? pass++ : fail++; };

const fc = (over = {}) => ({
  kind: "forecast", temp: 48, feels: 46, pop: 40, precip: 0, wind: 12, gust: 18, dir: 270, dirTxt: "W",
  code: 2, label: "Partly cloudy", max: { wind: 12, gust: 18, pop: 40 }, min: { temp: 46, feels: 44 },
  precipType: "rain", roof: null, tz: "America/New_York", ...over,
});
const team = name => ({ short: name, abbr: name.slice(0, 3).toUpperCase(), name });
const game = (id, state, away, home, weather, extra = {}) => ({
  id, state, date: extra.date, away: team(away), home: team(home), weather, statusDetail: extra.statusDetail || "",
});

// Flagged games plus ones the watch list must leave off (finished, calm, retractable roof, dome).
const nfl = [
  game("100", "pre", "Raiders", "Browns", fc({ pop: 51, temp: 48, feels: 41, wind: 12, gust: 20, max: { wind: 12, gust: 24, pop: 99 }, min: { temp: 47, feels: 41 }, watch: [{ k: "rain", text: "Rain 99% chance" }] }), { date: "2026-11-29T01:20:00Z" }),
  game("101", "in", "UConn", "Wyoming", fc({ temp: 28, wind: 21, pop: 81, precipType: "snow", max: { wind: 21, gust: 39, pop: 81 }, min: { temp: 28, feels: 14 }, watch: [{ k: "wind", text: "Wind 21 mph, gusts 39" }, { k: "cold", text: "Cold 28°F (feels 14°F)" }] }), { date: "2026-11-28T23:45:00Z", statusDetail: "10:45 - 1st" }),
  game("102", "post", "Old", "Final", fc({ watch: [{ k: "wind", text: "Wind 20 mph" }] }), { date: "2026-11-20T01:00:00Z" }),
  game("103", "pre", "Calm", "Day", fc({ watch: [] }), { date: "2026-11-30T18:00:00Z" }),
  game("105", "pre", "Dome", "Team", { kind: "indoor", roof: "dome" }, { date: "2026-11-30T20:00:00Z" }),
  // Alone on a later ET day. Gust is not above the wind, so the chip must not say "gusts". Temp is negative.
  game("104", "pre", "Cold", "Snap", fc({ temp: -4, feels: -10, wind: 4, gust: 4, pop: 0, max: { wind: 4, gust: 4, pop: 0 }, min: { temp: -6, feels: -12 }, watch: [{ k: "cold", text: "Cold -6°F" }] }), { date: "2026-12-01T00:00:00Z" }),
];
const epl = [
  game("200", "pre", "Villa", "Ipswich", fc({ wind: 15, max: { wind: 15, gust: 24, pop: 10 }, min: { temp: 40, feels: 40 }, watch: [{ k: "wind", text: "Wind 15 mph" }] }), { date: "2026-11-28T17:30:00Z" }),
  game("201", "pre", "Roof", "Closed", fc({ roof: "retractable", max: { wind: 20, gust: 30, pop: 0 }, watch: [{ k: "wind", text: "Wind 20 mph" }] }), { date: "2026-11-29T15:00:00Z" }),
];
const flagged = [...nfl, ...epl].filter(g => g.state !== "post" && g.weather.kind === "forecast" && Array.isArray(g.weather.watch) && g.weather.watch.length && g.weather.roof !== "retractable");

const meta = { order: ["nfl", "epl"], leagues: { nfl: { name: "NFL" }, epl: { name: "EPL" } }, generated: "2026-11-30T01:16:20.000Z" };
const indexes = { nfl: { generated: meta.generated, games: nfl }, epl: { generated: meta.generated, games: epl } };
const emptyMeta = { order: ["nfl"], leagues: { nfl: { name: "NFL" } }, generated: meta.generated };
const emptyIndex = { generated: meta.generated, games: [game("300", "pre", "Quiet", "Night", fc({ watch: [] }), { date: "2026-11-30T18:00:00Z" })] };

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon" };
const srv = http.createServer((req, res) => {
  const url = new URL(req.url, "http://x");
  const rel = decodeURIComponent(url.pathname);
  if (rel === "/data/meta.json") { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify(meta)); }
  const idx = /^\/data\/([a-z0-9]+)\/index\.json$/.exec(rel);
  if (idx) { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify(indexes[idx[1]] || { games: [] })); }
  let f = path.join("site", rel);
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end("missing"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
const BASE = `http://127.0.0.1:${srv.address().port}/`;

const browser = await chromium.launch();
async function open(width, hash) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("ls-age-ok", "1"); localStorage.setItem("ls-state", "PA"); } catch (e) {} });
  await ctx.route(/ipdata\.info|cloudflareinsights|espncdn|site\.web\.api\.espn|site\.api\.espn|googleapis|gstatic|the-odds-api/, r => r.abort());
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(BASE + hash, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".wx-page h1", { timeout: 15000 });
  return { ctx, page, errors };
}

try {
  const wide = await open(1280, "#/weather");
  await wide.page.waitForSelector(".wx-list > li", { timeout: 10000 });
  const wideInfo = await wide.page.evaluate(() => {
    const list = document.querySelector(".wx-list");
    const cards = [...document.querySelectorAll(".wx-list > li > a.wx-row")];
    const days = [...document.querySelectorAll(".wx-list > li.wx-day h2.day")].map(h => h.textContent);
    const gap = getComputedStyle(list).gap;
    const cols = getComputedStyle(list).gridTemplateColumns.split(" ").filter(Boolean);
    return {
      h1: document.querySelector(".wx-page h1")?.textContent,
      h1px: parseFloat(getComputedStyle(document.querySelector(".wx-page h1")).fontSize),
      eye: parseFloat(getComputedStyle(document.querySelector(".wx-page .eyebrow")).fontSize),
      notePx: parseFloat(getComputedStyle(document.querySelector(".wx-page .note")).fontSize),
      listTag: list?.tagName,
      cols: cols.length,
      gap,
      days,
      rows: cards.map(a => {
        const r = a.getBoundingClientRect();
        const chips = [...a.querySelectorAll(".wx-f")].map(c => ({ k: c.dataset.k, on: c.classList.contains("is-on"), t: c.textContent.replace(/\s+/g, " ").trim(), icons: c.querySelectorAll("svg").length, sized: [...c.querySelectorAll("svg.wx-fi")].every(s => s.getAttribute("width") === "14" && s.getAttribute("height") === "14" && Math.round(s.getBoundingClientRect().width) === 14) }));
        return {
          href: a.getAttribute("href"),
          aria: a.getAttribute("aria-label") || "",
          cls: a.className,
          h: r.height, w: Math.round(r.width), x: Math.round(r.x), y: Math.round(r.y),
          lg: a.querySelector(".wx-lg")?.textContent,
          nm: a.querySelector(".wx-nm")?.textContent,
          nmPx: parseFloat(getComputedStyle(a.querySelector(".wx-nm")).fontSize),
          when: a.querySelector(".wx-when")?.textContent || "",
          live: a.querySelector(".wx-when")?.classList.contains("is-live") || false,
          chipPx: a.querySelector(".wx-f") ? parseFloat(getComputedStyle(a.querySelector(".wx-f")).fontSize) : 0,
          chips,
        };
      }),
      note: document.querySelector(".wx-page .note")?.textContent || "",
      sub: document.querySelector(".wx-page .sub")?.textContent || "",
    };
  });
  check(wideInfo.h1 === "Weather watch", `page heading (${wideInfo.h1})`);
  check(wideInfo.listTag === "UL" && wideInfo.rows.length === flagged.length, `one <li><a> per flagged game (${wideInfo.rows.length} shown, ${flagged.length} flagged)`);
  check(wideInfo.cols === 2 && wideInfo.gap === "16px", `desktop is two columns with a 16px gap (${wideInfo.cols}, ${wideInfo.gap})`);
  check(wideInfo.h1px === 30 && wideInfo.eye === 11 && wideInfo.notePx === 13, `type: h1 ${wideInfo.h1px} eyebrow ${wideInfo.eye} note ${wideInfo.notePx}`);
  check(wideInfo.rows.every(r => r.h >= 44 && r.nmPx === 15 && r.chipPx === 12), `tap targets, 15px matchup, 12px chips (${wideInfo.rows.map(r => Math.round(r.h)).join(",")})`);
  check(new Set(wideInfo.rows.map(r => r.href)).size === flagged.length && wideInfo.rows.every(r => /^#\/g\/(nfl|epl)\/\d+$/.test(r.href)), `links stay on #/g (${wideInfo.rows.map(r => r.href).join(" ")})`);
  check(!wideInfo.rows.some(r => /Old @ Final|Calm @ Day|Roof @ Closed|Dome @ Team/.test(r.nm)), "finished, calm, retractable-roof, and dome games stay off the list");
  check(wideInfo.days[0] === "Saturday, Nov 28" && wideInfo.days.length === 2, `day headers (${wideInfo.days.join(" | ")})`);
  const raiders = wideInfo.rows.find(r => r.nm === "Raiders @ Browns");
  const rain = raiders && raiders.chips.find(c => c.k === "rain");
  check(!!raiders && raiders.cls.includes("is-rain") && rain && rain.on && rain.t === "Rain 99%" && raiders.chips.find(c => c.k === "wind").t === "12 mph, gusts 24" && raiders.chips.find(c => c.k === "cold").t === "47°F (feels 41°F)", `Raiders uses the window, not kickoff (${raiders && raiders.chips.map(c => c.t).join(" / ")})`);
  check(raiders.aria === "NFL, Raiders at Browns, Sat, Nov 28, 8:20 PM ET, Rain 99%", `aria-label (${raiders.aria})`);
  const live = wideInfo.rows.find(r => r.nm === "UConn @ Wyoming");
  check(!!live && live.live && live.when === "10:45 - 1st" && live.cls.includes("is-multi") && live.cls.includes("is-wind") && live.cls.includes("is-cold"), `live clock is the time pill (${live && live.when}; ${live && live.cls})`);
  const cold = wideInfo.rows.find(r => r.nm === "Cold @ Snap");
  check(!!cold && cold.chips.find(c => c.k === "wind").t === "4 mph" && cold.chips.find(c => c.k === "cold").t === "−6°F (feels −12°F)" && cold.chips.find(c => c.k === "cold").on, `no gusts when equal, unicode minus (${cold && cold.chips.map(c => c.t).join(" / ")})`);
  check(wideInfo.rows.every(r => r.chips.length === 3 && r.chips.every(c => c.icons === 1 && c.sized)), "each chip icon is a 14px svg in the markup and on screen");
  check(wideInfo.rows[0].x !== wideInfo.rows[1].x && Math.abs(wideInfo.rows[0].y - wideInfo.rows[1].y) <= 1, "first two cards of a day sit side by side");
  check(cold.w === wideInfo.rows[0].w && cold.x === wideInfo.rows[0].x, `a day with one game stays one card wide (${cold.w} vs ${wideInfo.rows[0].w})`);
  check(wideInfo.rows.every(r => (r.nm.match(/@/g) || []).length === 1), "each card names one matchup");
  check(new RegExp(`${flagged.length} outdoor games flagged`).test(wideInfo.sub) && /Open-Meteo\.com/.test(wideInfo.note) && /retractable roof is left off/.test(wideInfo.note), `subtitle count and Open-Meteo footnote (${wideInfo.sub})`);
  check(!wide.errors.length, `no page errors (${wide.errors.join(" | ") || "none"})`);
  await wide.ctx.close();

  const phone = await open(390, "#/weather");
  await phone.page.waitForSelector(".wx-list > li > a.wx-row");
  const phoneInfo = await phone.page.evaluate(() => {
    const list = document.querySelector(".wx-list");
    const h1 = document.querySelector(".wx-page h1");
    return {
      cols: getComputedStyle(list).gridTemplateColumns.split(" ").filter(Boolean).length,
      gap: getComputedStyle(list).gap,
      h1: parseFloat(getComputedStyle(h1).fontSize),
      xs: [...document.querySelectorAll(".wx-row")].map(e => Math.round(e.getBoundingClientRect().x)),
    };
  });
  check(phoneInfo.cols === 1 && phoneInfo.gap === "8px" && new Set(phoneInfo.xs).size === 1, `phone is one column, 8px gap (${phoneInfo.cols} cols, gap ${phoneInfo.gap}, x ${phoneInfo.xs.join(",")})`);
  check(phoneInfo.h1 === 24, `phone heading is 24px (${phoneInfo.h1})`);
  await phone.ctx.close();

  const empty = await open(800, "#/weather");
  await empty.page.unroute("**/data/**");
  // A fresh document load, with the JSON swapped before the app reads it. The in-memory cache does not survive a reload.
  await empty.page.route("**/data/meta.json", route => route.fulfill({ contentType: "application/json", body: JSON.stringify(emptyMeta) }));
  await empty.page.route("**/data/nfl/index.json", route => route.fulfill({ contentType: "application/json", body: JSON.stringify(emptyIndex) }));
  await empty.page.route("**/data/**/index.json", route => route.fulfill({ contentType: "application/json", body: JSON.stringify({ games: [] }) }));
  await empty.page.reload({ waitUntil: "domcontentloaded" });
  await empty.page.waitForSelector(".wx-page .empty, .wx-list", { timeout: 10000 });
  const emptyInfo = await empty.page.evaluate(() => ({
    n: document.querySelectorAll(".wx-list > li > a.wx-row").length,
    h: document.querySelector(".wx-page .empty h3")?.textContent || "",
    p: document.querySelector(".wx-page .empty p")?.textContent || "",
    note: /Open-Meteo\.com/.test(document.querySelector(".wx-page .note")?.textContent || ""),
  }));
  check(emptyInfo.n === 0 && emptyInfo.h === "No weather watches right now" && /retractable roof/.test(emptyInfo.p) && emptyInfo.note, `empty state when nothing is flagged (${emptyInfo.h})`);
  await empty.ctx.close();

  const broken = await open(800, "#/weather");
  await broken.page.route("**/data/meta.json", route => route.fulfill({ contentType: "application/json", body: JSON.stringify(meta) }));
  await broken.page.route("**/data/**/index.json", route => route.fulfill({ status: 500, contentType: "application/json", body: "{}" }));
  await broken.page.reload({ waitUntil: "domcontentloaded" });
  await broken.page.waitForSelector(".wx-page .empty h3", { timeout: 10000 });
  const errInfo = await broken.page.evaluate(() => ({
    h: document.querySelector(".wx-page .empty h3")?.textContent || "",
    p: document.querySelector(".wx-page .empty p")?.textContent || "",
    sub: document.querySelector(".wx-page .sub")?.textContent || "",
    note: /Open-Meteo\.com/.test(document.querySelector(".wx-page .note")?.textContent || ""),
    cards: document.querySelectorAll(".wx-list > li > a.wx-row").length,
  }));
  check(errInfo.h === "Couldn't load weather watches" && errInfo.p === "Try again in a moment." && errInfo.note && errInfo.cards === 0 && !/No weather watches right now/.test(errInfo.h), `error state when every index fails (${errInfo.h} / ${errInfo.p})`);
  check(!errInfo.sub && !/outdoor game/.test(errInfo.sub), `error state drops the game-count line (${errInfo.sub || "none"})`);
  await broken.ctx.close();
} finally {
  await browser.close();
  srv.close();
}

console.log(fail ? `\n${fail} failure(s)` : "\nall weather watch tests passed");
process.exit(fail ? 1 : 0);
