// Glass D preview shots. Local server, the same is_pro stub as scripts/pro_owner_screens.mjs.
// Preview ON uses that stub with the owner session the private bundle already checks.
// Preview OFF is a signed-out visitor. No Odds API calls.
// Usage: env -u ODDS_API_KEY node scripts/glass_preview_screens.mjs
import { spawnSync } from "child_process";
import fs from "fs";
import http from "http";
import https from "https";
import path from "path";
import { chromium } from "playwright";

const OUT = process.env.OUT || "/opt/cursor/artifacts/glass-d-preview";
fs.mkdirSync(OUT, { recursive: true });
const pack = spawnSync(process.execPath, ["scripts/pack_pro_bundle.mjs"], { encoding: "utf8" });
if (pack.status !== 0) { console.error(pack.stdout, pack.stderr); process.exit(1); }
const bundle = fs.readFileSync("pro/dist/pro-app.js");
const ui = fs.readFileSync("pro/pro-ui.js", "utf8");
const ownerEmail = (ui.match(/const OWNER_EMAIL = "([^"]+)"/) || [])[1];
if (!ownerEmail) { console.error("owner check missing"); process.exit(1); }

const OWNER_TOKEN = "test-owner-token";
function session(email) {
  return {
    access_token: OWNER_TOKEN, refresh_token: "rt-owner", token_type: "bearer", expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: "00000000-0000-4000-8000-000000000001", aud: "authenticated", role: "authenticated", email },
  };
}

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json", ".xml": "application/xml", ".ico": "image/x-icon", ".woff2": "font/woff2" };
const root = path.resolve("site");
const dataCache = new Map();
function liveData(urlPath) {
  if (dataCache.has(urlPath)) return dataCache.get(urlPath);
  const p = new Promise((resolve, reject) => {
    const req = https.get("https://linesmart.app" + urlPath, { headers: { "user-agent": "linesmart-preview", accept: "application/json" } }, res => {
      const chunks = [];
      res.on("data", c => chunks.push(c));
      res.on("end", () => resolve({ status: res.statusCode || 0, body: Buffer.concat(chunks), type: res.headers["content-type"] || "application/json" }));
    });
    req.on("error", reject);
    req.setTimeout(20000, () => req.destroy(new Error("timeout")));
  });
  dataCache.set(urlPath, p);
  return p;
}
const srv = http.createServer(async (req, res) => {
  const u = new URL(req.url, "http://x");
  let rel = decodeURIComponent(u.pathname);
  if (rel === "/data/pages.json") {
    res.writeHead(200, { "content-type": "application/json" });
    return res.end("{}");
  }
  if (rel.startsWith("/data/")) {
    try {
      const got = await liveData(rel);
      res.writeHead(got.status, { "content-type": got.type });
      return res.end(got.body);
    } catch (e) {
      res.writeHead(502); return res.end(String(e.message || e));
    }
  }
  if (rel === "/") rel = "/index.html";
  const f = path.join(root, rel);
  if (!f.startsWith(root) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) {
    res.writeHead(404); return res.end("missing");
  }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
const BASE = `http://127.0.0.1:${srv.address().port}/`;
const SB = "https://ctklbryattbbsqdmteny.supabase.co";
const GAME = "#/g/nfl/401873108";

const chrome = process.env.CHROME_PATH || (fs.existsSync("/usr/bin/google-chrome") ? "/usr/bin/google-chrome" : undefined);
const browser = await chromium.launch({
  headless: true,
  executablePath: chrome,
  args: ["--no-sandbox", "--disable-dev-shm-usage", "--use-angle=swiftshader", "--use-gl=angle"],
});

async function make(width, on, state) {
  const ctx = await browser.newContext({
    viewport: { width, height: width < 500 ? 844 : 900 },
    deviceScaleFactor: 1,
  });
  await ctx.addInitScript(s => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", s.state);
    if (s.session) localStorage.setItem("ls-sb-auth", JSON.stringify(s.session));
  }, { state, session: on ? session(ownerEmail) : null });
  await ctx.route(/the-odds-api|ipdata\.info|cloudflareinsights|espncdn|site\.web\.api\.espn|site\.api\.espn/, r => r.abort());
  await ctx.route(SB + "/**", async route => {
    const req = route.request();
    const u = new URL(req.url());
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET,POST,OPTIONS" };
    const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: JSON.stringify(body) });
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const ownerTok = (req.headers()["authorization"] || "") === "Bearer " + OWNER_TOKEN;
    if (u.pathname.endsWith("/rpc/is_pro")) return json(200, on && ownerTok);
    if (u.pathname.includes("/storage/v1/object/pro-private/pro-app.js")) {
      if (!on || !ownerTok) return json(403, {});
      return route.fulfill({ status: 200, headers: { ...cors, "content-type": "text/javascript" }, body: bundle });
    }
    if (u.pathname.startsWith("/auth/v1/")) return json(200, on ? session(ownerEmail) : {});
    return json(200, []);
  });
  const page = await ctx.newPage();
  page.on("request", req => {
    if (/the-odds-api|api\.odds/i.test(req.url())) throw new Error("Odds API was called");
  });
  return { ctx, page };
}

async function settle(page, sel) {
  await page.waitForSelector(sel, { timeout: 20000 });
  await page.evaluate(() => (document.fonts && document.fonts.ready) || Promise.resolve());
  await page.waitForFunction(() => {
    const el = document.querySelector("#app > :not(.loading)");
    if (!el) return false;
    const cs = getComputedStyle(el);
    return Number(cs.opacity) > 0.99;
  }, null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(700);
}

const shots = [];
for (const mode of ["on", "off"]) {
  for (const state of ["PA", "FL"]) {
    for (const width of [390, 1280]) {
      const { ctx, page } = await make(width, mode === "on", state);
      const homeName = `${mode}_${state}_home_${width}.png`;
      await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
      await settle(page, ".slate, .game, .page-head");
      const st = await page.locator("#stateBtn .st-l").innerText().catch(() => "");
      if (st.trim() !== state) throw new Error(`${homeName} state was ${st.trim()}`);
      const preview = await page.evaluate(() => document.documentElement.classList.contains("glass-preview"));
      if (preview !== (mode === "on")) throw new Error(`${homeName} glass class ${preview}`);
      await page.screenshot({ path: path.join(OUT, homeName) });
      shots.push(homeName);
      console.log("saved", homeName);
      if (state === "PA") {
        const gameName = `${mode}_PA_game_${width}.png`;
        await page.goto(BASE + GAME, { waitUntil: "domcontentloaded" });
        await settle(page, ".match");
        const previewGame = await page.evaluate(() => document.documentElement.classList.contains("glass-preview"));
        if (previewGame !== (mode === "on")) throw new Error(`${gameName} glass class ${previewGame}`);
        await page.screenshot({ path: path.join(OUT, gameName) });
        shots.push(gameName);
        console.log("saved", gameName);
      }
      await ctx.close();
    }
  }
}
{
  const { ctx, page } = await make(390, true, "PA");
  await page.goto(BASE + "?theme=daylight#/", { waitUntil: "domcontentloaded" });
  await settle(page, ".slate, a.game, .page-head");
  const day = await page.evaluate(() => ({
    theme: document.documentElement.getAttribute("data-theme"),
    glass: document.documentElement.classList.contains("glass-preview"),
  }));
  if (day.theme !== "daylight" || day.glass) throw new Error("daylight preview " + JSON.stringify(day));
  const name = "on_daylight_PA_home_390.png";
  await page.screenshot({ path: path.join(OUT, name) });
  shots.push(name);
  console.log("saved", name);
  await ctx.close();
}
{
  const { ctx, page } = await make(390, true, "PA");
  await page.goto(BASE + "#/props?hot=1", { waitUntil: "domcontentloaded" });
  await settle(page, ".pp-card");
  const card = page.locator(".pp-card").filter({ has: page.locator(".pp-hot-tag") }).first();
  await card.waitFor({ timeout: 20000 });
  await card.scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);
  const look = await card.evaluate(el => {
    const cs = getComputedStyle(el);
    const chip = el.querySelector(".pp-b");
    const hot = el.querySelector(".pp-hot-tag");
    const flame = el.querySelector(".pp-flame");
    return {
      border: cs.borderTopColor,
      shadow: cs.boxShadow,
      chip: chip ? getComputedStyle(chip).backgroundColor : "",
      hot: hot ? hot.textContent : "",
      flame: !!(flame && flame.querySelector("path, polygon") || flame),
    };
  });
  if (!/hot/i.test(look.hot) || !look.flame) throw new Error("hot card missing flames " + JSON.stringify(look));
  console.log("hot card", JSON.stringify(look));
  const name = "on_PA_hot_props_390.png";
  await page.screenshot({ path: path.join(OUT, name) });
  shots.push(name);
  console.log("saved", name);
  await ctx.close();
}
{
  const on = await make(390, true, "PA");
  const off = await make(390, false, "PA");
  await on.page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await off.page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await settle(on.page, ".topbar");
  await settle(off.page, ".topbar");
  const heights = await Promise.all([on.page, off.page].map(p => p.evaluate(() => Math.round(document.querySelector(".topbar").getBoundingClientRect().height))));
  console.log("topbar heights on/off", heights.join("/"));
  if (heights[0] !== heights[1]) throw new Error("topbar height shifted " + heights.join(" vs "));
  await on.ctx.close();
  await off.ctx.close();
}
await browser.close();
srv.close();
console.log("shots", shots.length);
if (shots.length !== 14) process.exit(1);
