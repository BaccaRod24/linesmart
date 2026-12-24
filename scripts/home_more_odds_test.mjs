// First homepage visit must keep the More odds today intro and league lists.
// A geo lookup used to re-enter route() while the first paint was still running,
// and the second #app render deleted those nodes. Serves a temp SEO build locally.
// Never calls the Odds API.
// Usage: env -u ODDS_API_KEY node scripts/home_more_odds_test.mjs
import { chromium } from "playwright";
import { execFileSync } from "child_process";
import fs from "fs";
import http from "http";
import os from "os";
import path from "path";

delete process.env.ODDS_API_KEY;

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const fails = [];
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} home-more-odds: ${msg}`); if (!ok) fails.push(msg); };
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json", ".xml": "application/xml" };

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "home-more-"));
const site = path.join(tmp, "site");
fs.cpSync(path.join(root, "site"), site, { recursive: true, filter: s => {
  const r = path.relative(path.join(root, "site"), s).split(path.sep);
  return !(r.length && (["nfl", "nba", "mlb", "nhl", "ncaaf", "ncaab", "ufc", "preview"].includes(r[0]) || /^\.(seo\.tmp|.*\.old)$/.test(r[0])));
} });
const env = { ...process.env };
delete env.ODDS_API_KEY;
execFileSync("python3", [path.join(root, "scripts/seo_pages.py"), "--site", site], { env, stdio: "pipe" });

const server = http.createServer((req, res) => {
  let rel = decodeURIComponent(new URL(req.url, "http://127.0.0.1").pathname);
  if (rel.endsWith("/")) rel += "index.html";
  const file = path.normalize(path.join(site, rel));
  if (!file.startsWith(site) || !fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream", "cache-control": "no-store" });
  fs.createReadStream(file).pipe(res);
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/`;
const chrome = process.env.CHROME_PATH || (fs.existsSync("/usr/local/bin/google-chrome") ? "/usr/local/bin/google-chrome" : "");
const browser = await chromium.launch({ headless: true, executablePath: chrome || undefined, args: ["--no-sandbox", "--disable-dev-shm-usage"] });

async function openHome(region, width) {
  const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 800 } });
  await ctx.addInitScript(() => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-geo-force", "1");
  });
  await ctx.route(/ipdata\.info/, r => r.fulfill({
    status: 200, contentType: "application/json",
    headers: { "access-control-allow-origin": "*" },
    body: JSON.stringify({ country_code: "US", region_code: region, ip: "1.1.1.1" }),
  }));
  await ctx.route(/the-odds-api|api\.odds|cloudflareinsights|supabase/, r => r.abort());
  const page = await ctx.newPage();
  await page.goto(base, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => {
    const app = document.getElementById("app");
    return app && app.querySelector(".slate, .st-jump, .game, .empty");
  }, null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(900);
  return { ctx, page };
}

async function moreOdds(page) {
  return page.evaluate(() => {
    const more = document.getElementById("moreOdds");
    const text = (more && more.innerText) || "";
    const visible = el => el && !el.hidden && getComputedStyle(el).display !== "none";
    const fl = document.querySelector("#moreOdds [data-books-fl]");
    const nat = document.querySelector("#moreOdds [data-books-default]");
    return {
      heading: (document.getElementById("moreOddsTitle") || {}).textContent || "",
      children: more ? more.children.length : 0,
      intro: /LineSmart compares/.test(text),
      leagues: !!(more && more.querySelector(".sx-pills a")),
      games: /Games this week/.test(text),
      props: /Player props this week/.test(text),
      standings: !!document.querySelector("#app .st-jump"),
      state: (document.querySelector("#stateBtn .st-l") || {}).textContent || "",
      flVisible: visible(fl),
      natVisible: visible(nat),
      text,
    };
  });
}

function sameSection(a, b) {
  return a.heading === b.heading && a.intro === b.intro && a.leagues === b.leagues && a.games === b.games && a.props === b.props && a.children === b.children;
}

{
  const appJs = fs.readFileSync(path.join(root, "site/assets/app.js"), "utf8");
  check(/routeGate/.test(appJs) && /parkHomeMore/.test(appJs), "home route serializes overlapping renders and parks More odds before #app rewrites");
}

for (const region of ["PA", "FL"]) {
  for (const width of [390, 1280]) {
    const { ctx, page } = await openHome(region, width);
    const first = await moreOdds(page);
    check(first.state === region, `${region} ${width}: first visit header shows ${region}`);
    check(first.heading === "More odds today" && first.intro && first.leagues && first.games && first.standings,
      `${region} ${width}: first visit keeps More odds intro, leagues, games and Standings (${first.children} children)`);
    if (region === "FL") {
      check(first.flVisible && !first.natVisible, `FL ${width}: first visit shows the Hard Rock Bet intro`);
      check(!/DraftKings|FanDuel/.test(first.text), `FL ${width}: first visit More odds names Hard Rock Bet only`);
    } else {
      check(first.natVisible && /DraftKings/.test(first.text) && /FanDuel/.test(first.text), `PA ${width}: first visit keeps the three-book intro`);
    }
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => {
      const app = document.getElementById("app");
      return app && app.querySelector(".slate, .st-jump, .game, .empty");
    }, null, { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(600);
    const reload = await moreOdds(page);
    check(sameSection(first, reload) && reload.intro && reload.leagues && reload.games,
      `${region} ${width}: reload matches the first visit More odds section`);
    await ctx.close();
  }
}

await browser.close();
server.close();
fs.rmSync(tmp, { recursive: true, force: true });
if (fails.length) { console.log(`\n${fails.length} failed`); process.exit(1); }
console.log("\nhome more odds ok");
