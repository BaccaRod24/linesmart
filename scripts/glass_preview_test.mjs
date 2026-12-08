// Glass D is a private preview. The rules apply only under html.glass-preview, and that class
// is set only after is_pro() has loaded the bundle and the stored session is the owner.
// A browser flag does not turn it on. No Odds API calls.
// Usage: env -u ODDS_API_KEY node scripts/glass_preview_test.mjs
import { spawnSync } from "child_process";
import fs from "fs";
import http from "http";
import path from "path";
import { chromium } from "playwright";

const fails = [];
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} glass: ${msg}`); if (!ok) fails.push(msg); };
const read = p => fs.readFileSync(p, "utf8");

const cssPath = "pro/glass-preview.css";
const css = read(cssPath);
const ui = read("pro/pro-ui.js");
const ownerEmail = (ui.match(/const OWNER_EMAIL = "([^"]+)"/) || [])[1];
check(!!ownerEmail && ownerEmail.includes("@"), "owner check still lives in the private bundle");

{
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const sels = [];
  let i = 0;
  function parseBlock() {
    let buf = "";
    while (i < stripped.length) {
      const c = stripped[i];
      if (c === "{") {
        const prelude = buf.trim();
        buf = "";
        i++;
        if (/^@/.test(prelude)) {
          if (/^@(media|supports)\b/.test(prelude)) parseBlock();
          else {
            let d = 1;
            while (i < stripped.length && d) {
              if (stripped[i] === "{") d++;
              else if (stripped[i] === "}") d--;
              i++;
            }
          }
        } else if (prelude) {
          for (const s of prelude.split(",")) sels.push(s.trim());
          let d = 1;
          while (i < stripped.length && d) {
            if (stripped[i] === "{") d++;
            else if (stripped[i] === "}") d--;
            i++;
          }
        }
      } else if (c === "}") {
        i++;
        return;
      } else {
        buf += c;
        i++;
      }
    }
  }
  parseBlock();
  check(sels.length > 20, `parsed glass selectors (${sels.length})`);
  const bare = sels.filter(s => !s.includes("html.glass-preview"));
  check(!bare.length, `every glass rule is under html.glass-preview${bare.length ? ": " + bare.slice(0, 6).join(" | ") : ""}`);
  check(!/(?:^|[;{}])\s*(font-size|font-family|font-weight|line-height|letter-spacing|padding(?:-[a-z]+)?|margin(?:-[a-z]+)?|height|min-height|max-height|width|min-width|max-width)\s*:/i.test(stripped), "glass css sets no font, spacing, padding, margin, or size");
  check(!stripped.includes("--bnav-h") && !stripped.includes("#app"), "glass css does not touch --bnav-h or #app");
  const bnav = stripped.match(/html\.glass-preview:not\(\[data-theme="daylight"\]\) \.bnav\{[^}]*\}/g) || [];
  check(bnav.length >= 1 && bnav.every(b => !/height|padding|margin|left|right|top|bottom\s*:|--bnav-h/.test(b)), "bottom nav geometry is untouched");
  check(!/\.pp-hot|\.pp-flame|\.of-ad|\.aff-tag/.test(stripped), "HOT badge, flames, and Ad labels are not restyled");
  check(/html\.glass-preview:not\(\[data-theme="daylight"\]\) \.pp-b,[\s\S]*?html\.glass-preview:not\(\[data-theme="daylight"\]\) \.pp-b \*\{box-shadow:\s*none\}/.test(stripped), "last-5 chips only lose a shadow, they are not refilled");
  check(/html\.glass-preview:not\(\[data-theme="daylight"\]\) \.pp-card\{[^}]*border-color:\s*var\(--glass-edge\)/.test(stripped), "the prop card keeps the site blue outline");
  const bareDay = sels.filter(s => !s.includes(':not([data-theme="daylight"])'));
  check(!bareDay.length, `daylight is excluded from every glass rule${bareDay.length ? ": " + bareDay.slice(0, 4).join(" | ") : ""}`);
  check(/0\.562/.test(stripped) && /0\.504/.test(stripped) && /0\.418/.test(stripped) && /0\.385/.test(stripped), "orb alphas match the final spec");
  check(!/\.78/.test(stripped) && !/\/\.50\)/.test(stripped), "the brighter orb alphas are gone");
  check(/--accent2:#b0f2ff/.test(stripped) && /--dim:#e2e8f8/.test(stripped) && /--pos:#6ee7b7/.test(stripped) && /--best-txt:#a5f3fc/.test(stripped), "final D text tokens");
  check(/border-bottom:\s*0/.test(stripped) && !/border-bottom:\s*1px/.test(stripped), "the top bar line is not a layout border");
  const shadows = [...stripped.matchAll(/box-shadow\s*:\s*([^;}]+)/g)].map(m => m[1]);
  check(shadows.length > 0 && shadows.every(s => !/#[0-9a-f]/i.test(s) && !/rgb\(\s*(?!255\b)(?!0\b)\d/i.test(s)), "no colored glow in box-shadow");
  const webkit = (stripped.match(/-webkit-backdrop-filter\s*:/g) || []).length;
  const unprefixed = (stripped.match(/(?<!-webkit-)backdrop-filter\s*:/g) || []).length;
  check(webkit > 0 && webkit === unprefixed, `backdrop-filter has a webkit twin (${webkit}/${unprefixed})`);
  check(/background:\s*var\(--surface\)/.test(stripped) && /background:\s*var\(--bg\)/.test(stripped) && /background:\s*#060b1c/.test(stripped), "solid fill is declared before color-mix");
  check(/@supports\s+not\s*\(\s*\(backdrop-filter:blur\(1px\)\)/.test(stripped), "missing backdrop-filter raises the solid fill");
  check(/prefers-reduced-transparency\s*:\s*reduce/.test(css) && /prefers-reduced-motion\s*:\s*reduce/.test(css), "reduced transparency and reduced motion drop the blur");
  check(/pointer\s*:\s*coarse/.test(css) && /--c-card-blur:\s*14px/.test(css), "phones use a smaller blur and skip the tall prop card");
  check(/8px/.test(css.slice(0, css.indexOf("*/"))) && /intro-rg/.test(css.slice(0, css.indexOf("*/"))), "dropped intro spacing is written down");
  check(!read("scripts/glass_preview_test.mjs").includes(ownerEmail), "this test does not copy the owner email");
  check(!read("pro/glass-preview.css").includes(ownerEmail), "glass css has no email");
  const pubRoots = ["site"];
  const pubHits = [];
  function walk(dir) {
    for (const name of fs.readdirSync(dir)) {
      if (name === "data" || name === "node_modules") continue;
      const p = path.join(dir, name);
      const st = fs.statSync(p);
      if (st.isDirectory()) walk(p);
      else if (/\.(js|css|html)$/.test(name) && read(p).includes("glass-preview")) pubHits.push(p);
    }
  }
  for (const r of pubRoots) walk(r);
  check(!pubHits.length, `public site does not ship glass-preview${pubHits.length ? ": " + pubHits.join(", ") : ""}`);
  const gate = read("site/assets/pro-gate.js") + read("site/assets/pro-gate-core.js");
  check(!/glass-preview|__GLASS_CSS|GLASS_KEY/.test(gate), "the public gate never sets the glass class");
  const fn = (ui.match(/function applyGlass\(\) \{[\s\S]*?\n  \}/) || [""])[0];
  check(/glassReady && ownerAccount\(\) && glassStoredOn\(\) && !daylightOn\(\)/.test(fn) && /classList\.toggle\("glass-preview", on\)/.test(fn), "the class is toggled only when the owner verdict is on and the theme is not daylight");
  check(!/classList\.add\(\s*["']glass-preview["']/.test(ui), "nothing force-adds the glass class");
  check(/data-glass-toggle/.test(ui) && /GLASS_KEY = "ls-glass-preview"/.test(ui) && /!== "0"/.test(ui), "owner toggle is saved on this device and defaults on");
  check(/if \(!ownerAccount\(\)\) return ""/.test(ui), "the toggle is not rendered for other Pro accounts");
}

const pack = spawnSync(process.execPath, ["scripts/pack_pro_bundle.mjs"], { encoding: "utf8" });
check(pack.status === 0, "bundle packs");
const bundle = pack.status === 0 ? read("pro/dist/pro-app.js") : "";
check(bundle.includes("window.__GLASS_CSS=") && bundle.includes("html.glass-preview") && bundle.includes("function applyGlass"), "the private bundle carries the glass css and the owner switch");
check(!fs.existsSync("site/assets/glass-preview.css"), "Pages does not get a glass stylesheet");

const PRO_EMAIL = "pro-owner-test@example.com";
const FREE_EMAIL = "pro-member-test@example.com";
const OWNER_TOKEN = "test-owner-token";
const FREE_TOKEN = "test-member-token";
function session(token, email, refresh) {
  return {
    access_token: token, refresh_token: refresh, token_type: "bearer", expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: "00000000-0000-4000-8000-0000000000ab", aud: "authenticated", role: "authenticated", email },
  };
}
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json", ".xml": "application/xml", ".ico": "image/x-icon", ".woff2": "font/woff2" };
const root = path.resolve("site");
const srv = http.createServer((req, res) => {
  let rel = decodeURIComponent(new URL(req.url, "http://x").pathname);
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

const chrome = process.env.CHROME_PATH || (fs.existsSync("/usr/bin/google-chrome") ? "/usr/bin/google-chrome" : undefined);
const browser = await chromium.launch({ headless: true, executablePath: chrome, args: ["--no-sandbox", "--disable-dev-shm-usage"] });

async function open(seed) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(s => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", s.state || "PA");
    if (s.glass === "0" || s.glass === "1") localStorage.setItem("ls-glass-preview", s.glass);
    if (s.flags) for (const [k, v] of Object.entries(s.flags)) localStorage.setItem(k, v);
    if (s.session) localStorage.setItem("ls-sb-auth", JSON.stringify(s.session));
  }, seed || {});
  await ctx.route(/the-odds-api|ipdata\.info|cloudflareinsights|espncdn|site\.web\.api\.espn|site\.api\.espn/, r => r.abort());
  await ctx.route(SB + "/**", async route => {
    const req = route.request();
    const u = new URL(req.url());
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET,POST,OPTIONS" };
    const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: JSON.stringify(body) });
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const ownerTok = (req.headers()["authorization"] || "") === "Bearer " + OWNER_TOKEN;
    if (u.pathname.endsWith("/rpc/is_pro")) return json(200, ownerTok);
    if (u.pathname.includes("/storage/v1/object/pro-private/pro-app.js")) {
      if (!ownerTok) return json(403, {});
      return route.fulfill({ status: 200, headers: { ...cors, "content-type": "text/javascript" }, body: bundle });
    }
    if (u.pathname.startsWith("/auth/v1/token")) return json(200, session(OWNER_TOKEN, PRO_EMAIL, "rt-owner"));
    if (u.pathname.startsWith("/auth/v1/user")) return json(200, { id: "u", email: PRO_EMAIL });
    return json(200, []);
  });
  const page = await ctx.newPage();
  const odds = [];
  page.on("request", req => { if (/the-odds-api|api\.odds/i.test(req.url())) odds.push(req.url()); });
  return { ctx, page, odds };
}
async function glassState(page) {
  return page.evaluate(() => {
    const img = getComputedStyle(document.body, "::after").backgroundImage || "";
    const slate = document.querySelector(".slate");
    const filter = slate ? (getComputedStyle(slate).backdropFilter || "") : "";
    const intro = document.querySelector(".intro-rg");
    return {
      on: document.documentElement.classList.contains("glass-preview"),
      style: !!document.getElementById("glass-preview-css"),
      field: /feTurbulence|svg\+xml/.test(img),
      blur: filter,
      offers: document.querySelectorAll("[data-offers]").length,
      age: document.body.innerText.includes("21+"),
      help: /1-800-GAMBLER|1-833-PLAYWISE/.test(document.body.innerText),
      introPad: intro ? getComputedStyle(intro).paddingTop : "",
    };
  });
}

{
  const { ctx, page, odds } = await open({ flags: { "ls-pro": "1", isPro: "true", "ls-glass-preview": "1" }, state: "FL" });
  await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate, .game, .page-head", { timeout: 15000 });
  await page.waitForTimeout(400);
  let g = await glassState(page);
  check(!g.on && !g.style && !g.field, "signed-out visitor, even with the glass flag: no class, no css, no field");
  await page.evaluate(() => document.documentElement.classList.add("glass-preview"));
  g = await glassState(page);
  check(g.on && !g.field && !g.style, "the public stylesheet has no glass rules, so the class alone does nothing");
  check(g.offers === 0 && g.age && g.help, "visitor still has 21+ and a helpline, and no offer cards");
  check(!odds.length, "no Odds API call");
  await ctx.close();
}

{
  const { ctx, page } = await open({ session: session(FREE_TOKEN, FREE_EMAIL, "rt-member"), glass: "1", state: "PA" });
  await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate, .game, .page-head", { timeout: 15000 });
  await page.waitForTimeout(700);
  const g = await glassState(page);
  const bundleEl = await page.locator("script[data-pro-bundle]").count();
  check(!g.on && !g.style && !g.field && bundleEl === 0, "signed-in free account does not download the bundle or get the class");
  await ctx.close();
}

{
  const { ctx, page } = await open({ session: session(OWNER_TOKEN, PRO_EMAIL, "rt-owner"), glass: "1", state: "PA" });
  await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate, .game", { timeout: 15000 });
  await page.waitForSelector("script[data-pro-bundle]", { timeout: 15000, state: "attached" });
  await page.waitForTimeout(400);
  const g = await glassState(page);
  check(!g.on && !g.style && !g.field, "another Pro account keeps today's look, flag or not");
  await page.goto(BASE + "#/owner", { waitUntil: "domcontentloaded" });
  await page.waitForSelector("[data-pro-owner]", { timeout: 15000 });
  check(await page.locator("[data-glass-toggle]").count() === 0, "another Pro account does not see the glass switch");
  await ctx.close();
}

{
  const { ctx, page, odds } = await open({ session: session(OWNER_TOKEN, ownerEmail, "rt-owner"), state: "PA" });
  await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate", { timeout: 15000 });
  await page.waitForFunction(() => document.documentElement.classList.contains("glass-preview"), null, { timeout: 15000 });
  let g = await glassState(page);
  check(g.on && g.style && g.field && /26px/.test(g.blur), `owner default is glass on (${g.blur})`);
  const moved = await page.evaluate(() => {
    const el = document.querySelector(".intro-rg");
    const cs = getComputedStyle(el);
    return { pad: cs.paddingTop, margin: cs.marginLeft };
  });
  await page.evaluate(() => document.documentElement.classList.remove("glass-preview"));
  const off = await glassState(page);
  check(!off.field && !/26px/.test(off.blur), "taking the class off drops the glass rules even while the stylesheet is loaded");
  await page.evaluate(() => document.documentElement.classList.add("glass-preview"));
  const back = await glassState(page);
  check(back.field && /26px/.test(back.blur), "the same rules return only with the class");
  check(moved.pad === "0px", `21+ line padding stays put (${moved.pad}, ${moved.margin})`);
  await page.goto(BASE + "#/owner", { waitUntil: "domcontentloaded" });
  await page.waitForSelector("[data-glass-toggle]", { timeout: 15000 });
  let label = await page.locator("[data-glass-toggle]").innerText();
  check(label === "Glass look: On", `switch starts on (${label})`);
  await page.locator("[data-glass-toggle]").click();
  await page.waitForFunction(() => !document.documentElement.classList.contains("glass-preview"));
  label = await page.locator("[data-glass-toggle]").innerText();
  const storedOff = await page.evaluate(() => localStorage.getItem("ls-glass-preview"));
  check(label === "Glass look: Off" && storedOff === "0", "switch off saves 0 and removes the class");
  g = await glassState(page);
  check(!g.on && !g.style && !g.field, "off puts the stylesheet away");
  await page.locator("[data-glass-toggle]").click();
  await page.waitForFunction(() => document.documentElement.classList.contains("glass-preview"));
  const storedOn = await page.evaluate(() => localStorage.getItem("ls-glass-preview"));
  check(storedOn === "1" && (await page.locator("[data-glass-toggle]").innerText()) === "Glass look: On", "switch on again");
  await page.evaluate(() => { localStorage.removeItem("ls-sb-auth"); window.dispatchEvent(new Event("ls-auth")); });
  await page.waitForFunction(() => !document.documentElement.classList.contains("glass-preview") && !document.getElementById("glass-preview-css"), null, { timeout: 8000 });
  check(true, "sign-out removes the class and the stylesheet");
  check(!odds.length, "owner preview made no Odds API call");
  await ctx.close();
}

{
  const { ctx, page } = await open({ session: session(OWNER_TOKEN, ownerEmail, "rt-owner"), glass: "0", state: "FL" });
  await page.goto(BASE + "#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate, .game, .page-head", { timeout: 15000 });
  await page.waitForSelector("script[data-pro-bundle]", { timeout: 15000, state: "attached" });
  await page.waitForTimeout(400);
  const g = await glassState(page);
  check(!g.on && !g.style && !g.field, "owner with the switch saved off stays on today's look");
  check(g.offers === 0 && g.age && /1-800-GAMBLER|1-833-PLAYWISE/.test(await page.locator("body").innerText()), "Florida still shows 21+ and a helpline, with no offer cards");
  const fl = await page.evaluate(() => (document.querySelector("#stateBtn .st-l") || {}).textContent || "");
  check(fl.trim() === "FL", `state picker stayed FL (${fl.trim()})`);
  await ctx.close();
}

{
  const { ctx, page } = await open({ session: session(OWNER_TOKEN, ownerEmail, "rt-owner"), state: "PA" });
  await page.goto(BASE + "?theme=daylight#/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".slate, .game, .page-head", { timeout: 15000 });
  await page.waitForSelector("script[data-pro-bundle]", { timeout: 15000, state: "attached" });
  await page.waitForTimeout(400);
  let g = await glassState(page);
  const theme = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  check(theme === "daylight" && !g.on && !g.style && !g.field && !/26px/.test(g.blur), `daylight keeps today's look (${theme}, blur ${g.blur})`);
  await page.evaluate(() => document.documentElement.removeAttribute("data-theme"));
  await page.waitForFunction(() => document.documentElement.classList.contains("glass-preview"), null, { timeout: 5000 });
  g = await glassState(page);
  check(g.on && g.field, "leaving daylight turns the owner preview back on");
  await ctx.close();
}

await browser.close();
srv.close();
if (fails.length) {
  console.log(`FAIL glass preview: ${fails.length}`);
  process.exit(1);
}
console.log("PASS glass preview");
