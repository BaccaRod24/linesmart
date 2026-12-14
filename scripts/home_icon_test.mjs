// Home-screen icon: signed-out and non-Pro sessions keep the standard GL2 icon and the
// name LineSmart. A session whose is_pro() stub returns true gets the Pro icon, the
// Pro manifest and the short name LS Pro. No Odds API. Does not grant pro_access.
// Usage: env -u ODDS_API_KEY node scripts/home_icon_test.mjs
import fs from "fs";
import http from "http";
import path from "path";
import { chromium } from "playwright";

let fail = 0;
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} home-icon: ${msg}`); if (!ok) fail++; };

const gate = fs.readFileSync("site/assets/pro-gate.js", "utf8");
check(/function homeIcon\(pro\)/.test(gate) && /homeIcon\(true\)/.test(gate) && /homeIcon\(false\)/.test(gate), "gate swaps the icon on yes and restores it from conceal");
check(!/localStorage\.getItem\(\s*["']ls-pro/.test(gate) && !/localStorage\.getItem\(\s*["']isPro/.test(gate), "the swap does not read a browser pro flag");
const yesAt = gate.indexOf('homeIcon(true)');
const verdictAt = gate.indexOf('if (v !== "yes")');
check(verdictAt > 0 && yesAt > verdictAt, "the Pro icon is applied only after a yes verdict");

const PRO_TOKEN = "pro-session-token";
const FREE_TOKEN = "free-session-token";
const SB = "https://ctklbryattbbsqdmteny.supabase.co";
const BUNDLE = "window.LSProApp={boot(){},hide(){},async enhance(){}};";

function session(token, email) {
  return {
    access_token: token, refresh_token: "rt-" + token, token_type: "bearer", expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: "00000000-0000-4000-8000-0000000000" + (token === PRO_TOKEN ? "ab" : "cd"), aud: "authenticated", role: "authenticated", email },
  };
}

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json", ".xml": "application/xml", ".ico": "image/x-icon", ".woff2": "font/woff2" };
const root = path.resolve("site");
const srv = http.createServer((req, res) => {
  let rel = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (rel === "/") rel = "/index.html";
  const f = path.join(root, rel);
  if (!f.startsWith(root) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) {
    res.writeHead(404, { "content-type": "text/plain" }); return res.end("missing");
  }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
const BASE = `http://127.0.0.1:${srv.address().port}/`;

const browser = await chromium.launch();
const manifestHits = [];

function readHead() {
  const icon = document.querySelector('link[rel="apple-touch-icon"]');
  const title = document.querySelector('meta[name="apple-mobile-web-app-title"]');
  const app = document.querySelector('meta[name="application-name"]');
  const man = document.querySelector('link[rel="manifest"]');
  return {
    icon: icon ? icon.getAttribute("href") : "",
    title: title ? title.getAttribute("content") : "",
    app: app ? app.getAttribute("content") : "",
    manifest: man ? man.getAttribute("href") : "",
    flag: document.documentElement.dataset.homeIcon || "",
  };
}

async function open(seed) {
  const calls = [];
  const ctx = await browser.newContext({ serviceWorkers: "block" });
  await ctx.addInitScript(() => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", "PA");
    window.__homeIconLog = [];
    document.addEventListener("DOMContentLoaded", () => {
      const icon = document.querySelector('link[rel="apple-touch-icon"]');
      const title = document.querySelector('meta[name="apple-mobile-web-app-title"]');
      const man = document.querySelector('link[rel="manifest"]');
      window.__homeIconLog.push({
        when: "domcontentloaded",
        icon: icon ? icon.getAttribute("href") : "",
        title: title ? title.getAttribute("content") : "",
        manifest: man ? man.getAttribute("href") : "",
      });
    });
  });
  if (seed.session) {
    await ctx.addInitScript(s => { localStorage.setItem("ls-sb-auth", JSON.stringify(s)); }, seed.session);
  }
  if (seed.flags) {
    await ctx.addInitScript(flags => { for (const [k, v] of Object.entries(flags)) localStorage.setItem(k, v); }, seed.flags);
  }
  await ctx.route(/the-odds-api|ipdata\.info|cloudflareinsights|espncdn|site\.web\.api\.espn|site\.api\.espn/, r => r.abort());
  await ctx.route(SB + "/**", async route => {
    const req = route.request();
    const u = new URL(req.url());
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET,POST,OPTIONS" };
    const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: JSON.stringify(body) });
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const auth = req.headers()["authorization"] || "";
    const pro = auth === "Bearer " + PRO_TOKEN;
    calls.push(u.pathname + " " + (pro ? "pro" : "other"));
    if (u.pathname.endsWith("/rpc/is_pro")) {
      if (seed.hold && pro) await seed.hold;
      return json(200, pro && seed.pro !== false);
    }
    if (u.pathname.includes("/storage/v1/object/pro-private/pro-app.js")) {
      if (!pro) return json(403, {});
      return route.fulfill({ status: 200, headers: { ...cors, "content-type": "text/javascript" }, body: BUNDLE });
    }
    if (u.pathname.includes("/user_bets") || u.pathname.includes("/line_alerts")) return json(200, []);
    return json(200, []);
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", req => { if (/manifest.*\.webmanifest/.test(req.url())) manifestHits.push(new URL(req.url()).pathname); });
  return { ctx, page, calls, errors };
}

async function chromeManifest(page) {
  try {
    const cdp = await page.context().newCDPSession(page);
    const raw = await cdp.send("Page.getAppManifest");
    const parsed = raw.parsed || {};
    let data = null;
    try { data = raw.data ? JSON.parse(raw.data) : null; } catch (e) { data = null; }
    return {
      url: raw.url || "",
      errors: (raw.errors || []).map(e => e.message || e.error || JSON.stringify(e)),
      name: parsed.name || (data && data.name) || "",
      shortName: parsed.shortName || parsed.short_name || (data && data.short_name) || "",
      icon: ((parsed.icons || (data && data.icons) || [])[0] || {}).src || "",
    };
  } catch (e) {
    return { url: "", errors: [e.message], name: "", shortName: "", icon: "" };
  }
}

const STD = { icon: "assets/brand/apple-touch-icon.png", title: "LineSmart", manifest: "manifest.webmanifest" };
const PRO = { icon: "assets/brand/pro/apple-touch-icon.png", title: "LS Pro", manifest: "manifest-pro.webmanifest" };
const same = (got, want) => got.icon === want.icon && got.title === want.title && got.manifest === want.manifest;

{
  const { ctx, page, calls, errors } = await open({ flags: { "ls-pro": "1", isPro: "true" } });
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".game, .empty", { timeout: 15000 });
  await page.waitForTimeout(400);
  const head = await page.evaluate(readHead);
  check(same(head, STD) && head.flag !== "pro", `signed out keeps the standard links (${head.icon} / ${head.title} / ${head.manifest})`);
  check(!calls.some(c => c.includes("is_pro")), "signed out: is_pro is not called");
  check(!errors.length, `signed out: no page errors ${errors.join(" | ")}`);
  await ctx.close();
}

{
  const { ctx, page, calls, errors } = await open({ session: session(FREE_TOKEN, "free-member@example.com"), pro: false });
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => window.LSProGate, null, { timeout: 15000 });
  await page.evaluate(() => window.LSProGate.ready);
  const head = await page.evaluate(readHead);
  check(calls.some(c => c.startsWith("/rest/v1/rpc/is_pro")), "non-Pro session calls is_pro()");
  check(same(head, STD) && head.flag === "standard", `non-Pro session keeps the standard links (${head.icon} / ${head.title} / ${head.manifest} / ${head.flag})`);
  check(!head.icon.includes("/pro/") && head.title !== "LS Pro", "non-Pro title is not LS Pro");
  check(!errors.length, `non-Pro: no page errors ${errors.join(" | ")}`);
  await ctx.close();
}

let chromeBefore = null, chromeAfter = null;
{
  let release = () => {};
  const hold = new Promise(r => { release = r; });
  const { ctx, page, calls, errors } = await open({ session: session(PRO_TOKEN, "pro-member-test@example.com"), hold });
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  const early = await page.evaluate(() => (window.__homeIconLog || [])[0] || null);
  check(!!early && same(early, STD), `before Pro is confirmed the head is standard (${early && early.icon} / ${early && early.title} / ${early && early.manifest})`);
  chromeBefore = await chromeManifest(page);
  release();
  await page.waitForFunction(() => document.documentElement.dataset.homeIcon === "pro", null, { timeout: 15000 });
  await page.waitForTimeout(600);
  const head = await page.evaluate(readHead);
  const docTitle = await page.title();
  check(same(head, PRO) && head.app === "LS Pro" && head.flag === "pro", `Pro session gets the Pro icon, manifest and title (${head.icon} / ${head.title} / ${head.manifest})`);
  check(docTitle.startsWith("LineSmart:"), `the document title stays the page title (${docTitle})`);
  check(calls.some(c => c.includes("is_pro") && c.endsWith("pro")), "Pro session: is_pro() returned for the Pro token");
  const man = await (await page.request.get(new URL(head.manifest, BASE).href)).json();
  check(man.short_name === "LS Pro" && man.icons.some(i => String(i.src).includes("assets/brand/pro/icon-192.png")) && man.theme_color === "#050b1c" && man.id === "./", "fetched Pro manifest is LS Pro with the Pro icons and the same id");
  chromeAfter = await chromeManifest(page);
  await page.evaluate(() => { localStorage.removeItem("ls-sb-auth"); window.dispatchEvent(new Event("ls-auth")); });
  await page.waitForFunction(() => document.documentElement.dataset.homeIcon === "standard", null, { timeout: 15000 });
  const back = await page.evaluate(readHead);
  check(same(back, STD) && back.flag === "standard", `signing out restores the standard links (${back.icon} / ${back.title})`);
  check(!errors.length, `Pro session: no page errors ${errors.join(" | ")}`);
  await ctx.close();
}

const proFetches = manifestHits.filter(p => p.includes("manifest-pro"));
const stdFetches = manifestHits.filter(p => p.endsWith("/manifest.webmanifest"));
const chromeSwapped = !!(chromeAfter && /manifest-pro/.test(chromeAfter.url || "") && chromeAfter.shortName === "LS Pro" && chromeAfter.name === "LS Pro" && /assets\/brand\/pro\/icon-192\.png/.test(chromeAfter.icon || ""));
check(chromeBefore && chromeBefore.shortName === "LineSmart" && chromeBefore.name === "LineSmart" && /manifest\.webmanifest$/.test(chromeBefore.url) && !(chromeBefore.errors || []).length, `before Pro is confirmed Chromium's manifest is LineSmart (${chromeBefore && chromeBefore.url})`);
check(chromeSwapped && !(chromeAfter.errors || []).length, `after the swap Chromium re-read the manifest as LS Pro (${chromeAfter && chromeAfter.url} / ${chromeAfter && chromeAfter.icon})`);
check(stdFetches.length >= 1 && proFetches.length >= 1, `Chromium fetched both manifests (standard ${stdFetches.length}, pro ${proFetches.length})`);
console.log("CHROME before:", JSON.stringify(chromeBefore));
console.log("CHROME after:", JSON.stringify(chromeAfter));

await browser.close();
srv.close();
console.log(fail ? `\n${fail} failed` : "\nhome icon ok");
process.exit(fail ? 1 : 0);
