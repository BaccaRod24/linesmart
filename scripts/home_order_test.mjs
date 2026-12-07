// Off home, the reordered home blocks take no space. On home they stay visible.
// Serves site/ locally. Never calls the Odds API.
// Usage: env -u ODDS_API_KEY node scripts/home_order_test.mjs
import { chromium } from "playwright";
import fs from "fs";
import http from "http";
import path from "path";

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const site = path.join(root, "site");
const fails = [];
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} home-order: ${msg}`); if (!ok) fails.push(msg); };
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json" };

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

const ROUTES = ["props", "bets", "live", "account", "stats", "search", "value"];

async function open(hash) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.addInitScript(() => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", "PA");
  });
  await page.route(/the-odds-api|api\.odds|ipapi|geolocation|supabase/i, r => r.abort());
  await page.route(u => new URL(u).pathname === "/" || new URL(u).pathname.endsWith("/index.html"), async route => {
    const res = await route.fetch();
    const body = (await res.text()).replace("</section>", '<div class="home-cards" id="homeCards">Top games today</div></section>');
    await route.fulfill({ response: res, body });
  });
  await page.goto(base + (hash || ""), { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => {
    const app = document.getElementById("app");
    return app && !app.querySelector(":scope > .loading");
  }, null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(200);
  return page;
}

async function blocks(page) {
  return page.evaluate(() => {
    const h = id => {
      const el = document.getElementById(id);
      return el ? Math.round(el.getBoundingClientRect().height) : -1;
    };
    const h1 = document.querySelector("#introTitle");
    return {
      intro: h("intro"),
      more: h("moreOdds"),
      cards: h("homeCards"),
      h1: h1 ? Math.round(h1.getBoundingClientRect().height) : 0,
      moreText: (document.getElementById("moreOddsTitle") || {}).textContent || "",
    };
  });
}

{
  const appJs = fs.readFileSync(path.join(root, "site/assets/app.js"), "utf8");
  const css = fs.readFileSync(path.join(root, "site/assets/styles.css"), "utf8");
  check(!/class="ticker"|aria-label="Scores ticker"|tk-track|@keyframes tk\b/.test(appJs + "\n" + css), "the scrolling scores ticker is not in the home script or CSS");
  const page = await open("");
  const b = await blocks(page);
  const ticker = await page.locator(".ticker, .tk-track, [aria-label='Scores ticker']").count();
  check(ticker === 0, "home does not render the scrolling scores ticker");
  check(b.h1 > 0 && b.more > 0 && b.cards > 0, `home shows the H1, More odds and the cards (${b.h1}/${b.more}/${b.cards})`);
  check(b.moreText === "More odds today", "More odds today heading stays");
  for (const route of ROUTES) {
    await page.goto(base + "#/" + route, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(r => location.hash.indexOf(r) !== -1 && document.getElementById("intro") && document.getElementById("intro").hidden, route, { timeout: 8000 });
    await page.waitForTimeout(250);
    const m = await blocks(page);
    check(m.intro === 0 && m.more === 0 && m.cards === 0, `#/${route} from home: intro, More odds and cards have zero height (${m.intro}/${m.more}/${m.cards})`);
  }
  await page.close();
}

for (const route of ROUTES) {
  const page = await open("#/" + route);
  const m = await blocks(page);
  check(m.intro === 0 && m.more === 0 && m.cards === 0, `#/${route} opened directly: intro, More odds and cards have zero height (${m.intro}/${m.more}/${m.cards})`);
  await page.close();
}

await browser.close();
server.close();
if (fails.length) { console.log(`\n${fails.length} failed`); process.exit(1); }
console.log("\nhome order ok");
