// Signed-out home in PA, the Pro icon set beside the standard GL2 set, and a stubbed
// Pro session's <head> before and after is_pro(). No Odds API. Writes PNGs to OUT.
// Usage: OUT=/opt/cursor/artifacts node scripts/home_icon_screens.mjs
import fs from "fs";
import http from "http";
import path from "path";
import { chromium } from "playwright";

const OUT = process.env.OUT || "/opt/cursor/artifacts";
fs.mkdirSync(OUT, { recursive: true });
const root = path.resolve("site");
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon", ".woff2": "font/woff2" };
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
const PRO_TOKEN = "pro-session-token";
const browser = await chromium.launch();

async function shotHome(width, height, file) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: width < 800 ? 2 : 1, isMobile: width < 800, hasTouch: width < 800, serviceWorkers: "block" });
  await ctx.addInitScript(() => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", "PA");
  });
  await ctx.route(/the-odds-api|ipdata\.info|cloudflareinsights/, r => r.abort());
  const page = await ctx.newPage();
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".game, .empty", { timeout: 20000 });
  await page.waitForTimeout(500);
  const info = await page.evaluate(() => ({
    title: document.title,
    icon: document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute("href") || "",
    name: document.querySelector('meta[name="apple-mobile-web-app-title"]')?.content || "",
    manifest: document.querySelector('link[rel="manifest"]')?.getAttribute("href") || "",
    flag: document.documentElement.dataset.homeIcon || "",
    state: (document.querySelector("[data-state-label], #stateBtn .st-l") || {}).textContent || "",
    bnav: Math.round((document.querySelector(".bnav") || {}).getBoundingClientRect?.().height || 0),
    token: getComputedStyle(document.documentElement).getPropertyValue("--bnav-h").trim(),
  }));
  console.log(file, JSON.stringify(info));
  await page.screenshot({ path: path.join(OUT, file) });
  await ctx.close();
}

await shotHome(390, 844, "home-pa-signed-out-390.png");
await shotHome(1280, 800, "home-pa-signed-out-1280.png");

{
  const ctx = await browser.newContext({ viewport: { width: 760, height: 860 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const cell = (src, label) => `<figure><img src="${src}" alt=""><figcaption>${label}</figcaption></figure>`;
  const html = `<!doctype html><meta charset="utf-8"><title>Icon set</title>
<style>
  body{margin:0;padding:28px;background:#12151c;color:#e8eeff;font:16px/1.3 Inter,system-ui,sans-serif}
  h1{font-size:22px;margin:0 0 6px} p{margin:0 0 18px;color:#a3b3d9}
  .row{display:flex;flex-direction:column;gap:18px}
  .set{background:#050b1c;border-radius:16px;padding:18px 18px 8px}
  h2{font-size:15px;margin:0 0 12px;letter-spacing:.04em;text-transform:uppercase}
  .icons{display:flex;gap:16px;align-items:flex-end}
  figure{margin:0} img{display:block;width:148px;height:148px;background:#050b1c;border-radius:28px;object-fit:contain}
  figcaption{font-size:12px;color:#a3b3d9;margin-top:8px;text-align:center}
</style>
<h1>Home-screen icons</h1>
<p>Standard GL2 above. Pro set below. The maskable tile is the artwork inside the safe zone.</p>
<div class="row">
  <div class="set"><h2>Standard · LineSmart</h2><div class="icons">
    ${cell(BASE + "assets/brand/apple-touch-icon.png", "apple-touch 180")}
    ${cell(BASE + "assets/brand/icon-192.png", "192")}
    ${cell(BASE + "assets/brand/icon-512.png", "512")}
    ${cell(BASE + "assets/brand/icon-maskable-512.png", "maskable 512")}
  </div></div>
  <div class="set"><h2>Pro · LS Pro</h2><div class="icons">
    ${cell(BASE + "assets/brand/pro/apple-touch-icon.png", "apple-touch 180")}
    ${cell(BASE + "assets/brand/pro/icon-192.png", "192")}
    ${cell(BASE + "assets/brand/pro/icon-512.png", "512")}
    ${cell(BASE + "assets/brand/pro/icon-maskable-512.png", "maskable 512")}
  </div></div>
</div>`;
  await page.setContent(html, { waitUntil: "networkidle" });
  const boardH = await page.evaluate(() => document.body.scrollHeight);
  await page.setViewportSize({ width: 760, height: boardH });
  await page.screenshot({ path: path.join(OUT, "pro-icon-set-beside-standard.png") });
  await ctx.close();
  console.log("pro-icon-set-beside-standard.png");
}

{
  const ctx = await browser.newContext({ viewport: { width: 880, height: 720 }, deviceScaleFactor: 2, serviceWorkers: "block" });
  await ctx.addInitScript(() => {
    localStorage.setItem("ls-age-ok", "1");
    localStorage.setItem("ls-state", "PA");
    localStorage.setItem("ls-sb-auth", JSON.stringify({
      access_token: "pro-session-token", refresh_token: "rt-pro", token_type: "bearer", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "00000000-0000-4000-8000-0000000000ab", aud: "authenticated", role: "authenticated", email: "pro-member-test@example.com" },
    }));
    window.__homeIconLog = [];
    document.addEventListener("DOMContentLoaded", () => {
      const q = s => document.querySelector(s);
      window.__homeIconLog.push({
        when: "before is_pro()",
        icon: q('link[rel="apple-touch-icon"]')?.getAttribute("href") || "",
        title: q('meta[name="apple-mobile-web-app-title"]')?.content || "",
        manifest: q('link[rel="manifest"]')?.getAttribute("href") || "",
      });
    });
  });
  let release = () => {};
  const hold = new Promise(r => { release = r; });
  await ctx.route(/the-odds-api|ipdata\.info|cloudflareinsights|espncdn|site\.web\.api\.espn/, r => r.abort());
  await ctx.route(SB + "/**", async route => {
    const req = route.request();
    const u = new URL(req.url());
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET,POST,OPTIONS" };
    const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: JSON.stringify(body) });
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    if (u.pathname.endsWith("/rpc/is_pro")) { await hold; return json(200, true); }
    if (u.pathname.includes("pro-app.js")) return route.fulfill({ status: 200, headers: { ...cors, "content-type": "text/javascript" }, body: "window.LSProApp={boot(){},hide(){},async enhance(){}};" });
    return json(200, []);
  });
  const page = await ctx.newPage();
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  const cdp = await page.context().newCDPSession(page);
  const beforeMan = await cdp.send("Page.getAppManifest");
  release();
  await page.waitForFunction(() => document.documentElement.dataset.homeIcon === "pro", null, { timeout: 15000 });
  await page.waitForTimeout(400);
  const afterMan = await cdp.send("Page.getAppManifest");
  const fields = raw => {
    const parsed = (raw && raw.parsed) || {};
    let data = null;
    try { data = raw && raw.data ? JSON.parse(raw.data) : null; } catch (e) { data = null; }
    const icons = parsed.icons || (data && data.icons) || [];
    return {
      url: String((raw && raw.url) || "").replace(BASE, "/"),
      name: parsed.name || (data && data.name) || "",
      shortName: parsed.shortName || parsed.short_name || (data && data.short_name) || "",
      icon: (icons[0] || {}).src || "",
    };
  };
  const before = fields(beforeMan);
  const after = fields(afterMan);
  console.log("manifest fields", JSON.stringify({ before, after }));
  const head = await page.evaluate(() => {
    const q = s => document.querySelector(s);
    return {
      before: (window.__homeIconLog || [])[0] || {},
      after: {
        when: "after is_pro() true",
        icon: q('link[rel="apple-touch-icon"]')?.getAttribute("href") || "",
        title: q('meta[name="apple-mobile-web-app-title"]')?.content || "",
        app: q('meta[name="application-name"]')?.content || "",
        manifest: q('link[rel="manifest"]')?.getAttribute("href") || "",
        doc: document.title,
      },
    };
  });
  const row = (label, v) => `<tr><th>${label}</th><td>${v}</td></tr>`;
  const block = (title, rows) => `<section><h2>${title}</h2><table>${rows}</table></section>`;
  const html = `<!doctype html><meta charset="utf-8"><title>Head links</title>
<style>
  body{margin:0;padding:22px;background:#050b1c;color:#e8eeff;font:15px/1.4 ui-monospace,monospace}
  h1{font:700 20px/1.2 system-ui,sans-serif;margin:0 0 8px}
  p{margin:0 0 16px;color:#a3b3d9;font-family:system-ui,sans-serif}
  h2{font:700 14px system-ui,sans-serif;margin:0 0 8px;color:#7dcea0}
  section{margin:0 0 16px;background:#0e1a3a;border-radius:12px;padding:14px 16px}
  table{width:100%;border-collapse:collapse} th{text-align:left;color:#a3b3d9;font-weight:600;padding:5px 16px 5px 0;white-space:nowrap;vertical-align:top;width:1%} td{padding:5px 0;font-family:ui-monospace,monospace}
</style>
<h1>Stubbed Pro session</h1>
<p>Headless Chromium. is_pro() was held, then released. These are the live head links, not an iOS share sheet.</p>
${block("Before Pro is confirmed", [
  row("apple-touch-icon", head.before.icon),
  row("apple-mobile-web-app-title", head.before.title),
  row("manifest", head.before.manifest),
  row("Chromium manifest", before.url),
  row("Chromium name", before.name || "(none)"),
  row("Chromium short_name", before.shortName || "(none)"),
].join(""))}
${block("After is_pro() is true", [
  row("apple-touch-icon", head.after.icon),
  row("apple-mobile-web-app-title", head.after.title),
  row("application-name", head.after.app),
  row("manifest", head.after.manifest),
  row("document title", head.after.doc),
  row("Chromium manifest", after.url),
  row("Chromium name", after.name || "(none)"),
  row("Chromium short_name", after.shortName || "(none)"),
  row("Chromium icon", after.icon || "(none)"),
].join(""))}`;
  await page.setContent(html, { waitUntil: "load" });
  const headH = await page.evaluate(() => document.body.scrollHeight);
  await page.setViewportSize({ width: 880, height: headH });
  await page.screenshot({ path: path.join(OUT, "pro-head-before-after.png") });
  console.log("pro-head-before-after.png", JSON.stringify(head));
  await ctx.close();
}

await browser.close();
srv.close();
console.log("wrote", OUT);
