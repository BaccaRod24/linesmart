// Affiliate-compliance checks: 21+ notices, state-matched helplines, affiliate disclosure near offers and on the legal
// pages, licensed-sportsbooks-only (no offshore) policy, Florida = Hard Rock Bet only, Nevada hides BetMGM.
// Serves site/ locally and drives Chromium; offline apart from the local server (geo-IP and analytics aborted; state is
// picked via localStorage). Usage: node scripts/compliance_test.mjs   (needs playwright)
import { chromium } from "playwright";
import fs from "fs";
import path from "path";
import http from "http";

let fail = 0, pass = 0;
const check = (ok, msg) => { ok ? pass++ : (fail++, console.log(`FAIL ${msg}`)); };
const read = f => fs.readFileSync(path.join("site", f), "utf8");
const text = h => h.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ");

// ---- static pages
const FOOTER_PAGES = ["index.html", "about.html", "contact.html", "terms.html", "privacy.html", "affiliate-disclosure.html", "responsible-gambling.html", "subscribed.html", "unsubscribe.html"];
for (const f of FOOTER_PAGES) {
  const h = read(f), foot = h.slice(h.indexOf('<footer class="footer"'));
  check(/age-pill">21\+</.test(foot) && /1-800-GAMBLER/.test(foot), `${f}: footer 21+ and 1-800-GAMBLER`);
  check(/<p class="rg fl" data-rg-local>Florida: call or text <span class="nw"><a href="tel:18337529947">1-833-PLAYWISE/.test(foot), `${f}: footer state helpline slot (Florida default)`);
  check(!/Florida-based|based in Florida/i.test(h), `${f}: no "Florida-based"`);
  check(/href="mailto:contact@linesmart.app\?subject=LineSmart%20issue"/.test(foot), `${f}: footer contact link`);
}
const about = text(read("about.html")), terms = text(read("terms.html")), aff = text(read("affiliate-disclosure.html")), rg = text(read("responsible-gambling.html"));
const NO_OFFSHORE = /only lists state-licensed, legal US sportsbooks.*never list, link to or promote offshore or unlicensed sportsbooks/;
check(NO_OFFSHORE.test(about), "about: licensed-sportsbooks-only / no offshore policy");
check(NO_OFFSHORE.test(terms), "terms: licensed-sportsbooks-only / no offshore policy");
check(NO_OFFSHORE.test(aff), "affiliate disclosure: no offshore policy");
check(/may earn a commission from sportsbook links/.test(terms) && /never change the odds we show/.test(terms) && /state-specific/.test(terms), "terms: affiliate links section (commission, odds unchanged, state-specific)");
check(/may earn a commission/.test(about) && /never change the odds/.test(about) && /state-specific/.test(about), "about: commission, odds unchanged, state-specific");
check(/may earn a commission/.test(aff) && /won't change the odds shown/.test(aff) && /Offers are state-specific/.test(aff), "affiliate disclosure: commission, odds unchanged, state-specific");
check(/These terms are governed by the laws of the State of Florida/.test(terms), "terms: Florida governing-law line kept");
check(/Effective date: October 27, 2026/.test(terms) && /Effective date: October 27, 2026/.test(aff), "terms + affiliate disclosure dates bumped");
check(["1-800-NEXT-STEP", "1-800-9-WITH-IT", "1-800-BETS-OFF", "1-877-8-HOPENY", "1-833-PLAYWISE", "1-800-GAMBLER"].every(n => rg.includes(n)), "responsible gambling page: state helplines listed");
check(!/\$\d|bonus code|promo code/i.test(read("assets/geo.js")), "geo.js: no bonus/promo claims");
const statusCore = read("assets/live-core.js");
check(/function isCanceledOrPostponed/.test(statusCore) && /function heldStatus/.test(statusCore), "live-core: one helper for canceled and postponed games");
check(!/legal in Florida/i.test(statusCore) && !/DraftKings is legal/i.test(statusCore) && !/FanDuel is legal/i.test(statusCore), "status helper does not say DraftKings or FanDuel are legal in Florida");
const previewFl = read("assets/preview.js");
const FL_BOOK = /DraftKings|FanDuel|\bDK\b|\bFD\b/;
const PLAYER_ALLOWLIST = /\bDK\s+Metcalf\b/g;
const flBookScan = (text) => String(text || "").replace(PLAYER_ALLOWLIST, " ");
const flBookHit = (text) => FL_BOOK.test(flBookScan(text));
check(/PLAYER_ALLOWLIST/.test(previewFl) && /\\bDK\\s\+Metcalf\\b/.test(previewFl) && /hasFlBook/.test(previewFl), "Florida filter exempts only the exact DK Metcalf player name");
check(!/\(\?:DK\|FD\)\\s\+\[A-Z\]/.test(previewFl), "Florida filter does not use a broad DK/FD initials allowlist");
check(/DraftKings\|FanDuel\|\\bDK\\b\|\\bFD\\b/.test(previewFl), "Florida filter still matches DraftKings, FanDuel, DK and FD tags");
check(!flBookHit("DK Metcalf props"), "DK Metcalf props stays allowed in Florida");
for (const phrase of ["Best price at DK Sportsbook today.", "Top line: DK FD", "DK Odds", "DK SGP", "IND -190 DK"]) {
  check(flBookHit(phrase), `Florida still catches sportsbook copy (${phrase})`);
}
// every page with the shared footer loads the state scripts, so the footer helpline follows the chosen state
for (const f of FOOTER_PAGES) {
  const h = read(f);
  check(["assets/books-by-state.js", "assets/geo-core.js", "assets/geo.js"].every(s => new RegExp(`<script src="${s}"( defer)?></script>`).test(h)), `${f}: loads the state scripts (footer helpline follows the state)`);
  check(/<noscript><p class="rg fl">New York: call <a href="tel:18778467369">1-877-8-HOPENY<\/a> or text <a href="sms:467369">HOPENY \(467369\)<\/a>/.test(h), `${f}: no-JS footer also lists New York's line`);
}
// promo wording: none of the restricted phrases in site copy, templates or emails (disclaimers like "not a guarantee" are fine;
// slip-core.js's parser still recognises what a sportsbook prints on the user's own slip)
const PROMO = /\b(free bets?|risk[- ]free|no[- ]risk|guaranteed|bonus bets?|no[- ]sweat|free plays?)\b/i;
// "Bonus bet" is a bet-type label inside the tracker only (the visitor's own token). Nowhere else.
const TRACKER_LABEL_FILES = new Set(["assets/bets.js", "assets/bets-core.js"]);
const BONUS_LABEL = /\bBonus bets?\b/g;
const copyFiles = [...fs.readdirSync("site").filter(f => f.endsWith(".html")), ...fs.readdirSync("site/assets").filter(f => f.endsWith(".js") && f !== "slip-core.js").map(f => "assets/" + f)];
check(read("assets/bets-core.js").includes('const BONUS_LABEL = "Bonus bet"'), "bets-core.js: Bonus bet is the tracker label constant");
check(read("assets/bets.js").includes("BONUS_LABEL"), "bets.js: review and list use the Bonus bet label");
const DK_OFFER = "Bet $5, get $150 in bonus bets";
const HR_OFFER = "Bet $5, get up to $500 in No Sweat Bets";
const FD_OFFER = "Bet $5, get $200 in bonus bets";
const FD_DETAIL = "$20 a day for 10 days. Each $20 expires 24 hours after it's credited. New users. Ends Dec 31.";
check(PROMO.test("free bet") && PROMO.test("free bets") && !PROMO.test("sweatshirt"), "compliance still blocks free bet wording");
for (const f of copyFiles) {
  let src = read(f);
  if (f === "assets/config.js") {
    check(src.includes(DK_OFFER), "config.js: DraftKings card is Bet $5, get $150 in bonus bets");
    check(src.includes("Paid out over 14 days. Ends Jan 10, 2027."), "config.js: DraftKings detail line");
    check(src.includes('endsAt: "2027-01-10T23:59:00-05:00"'), "config.js: DraftKings card ends Jan 10, 2027 at 11:59 PM ET");
    check(src.includes(HR_OFFER) && src.includes("New users. Through December 31."), "config.js: Hard Rock card is the $500 No Sweat line");
    check(src.includes(FD_OFFER), "config.js: FanDuel card is Bet $5, get $200 in bonus bets");
    check(src.includes(FD_DETAIL), "config.js: FanDuel detail is $20 a day for 10 days, 24-hour expiry, new users, ends Dec 31");
    check(src.includes('endsAt: "2026-12-31T23:59:00-05:00"'), "config.js: FanDuel card ends Dec 31, 2026 at 11:59 PM ET");
    check(/offers:\s*\{\s*enabled:\s*false/.test(src), "config.js: offers.enabled is false");
    check(/hardrockbet:\s*\{\s*enabled:\s*false/.test(src) && /draftkings:\s*\{\s*enabled:\s*false/.test(src) && /fanduel:\s*\{\s*enabled:\s*false/.test(src) && /betmgm:\s*\{\s*enabled:\s*false/.test(src), "config.js: each book enabled is false");
    check(!/free bets?/i.test(src) && !/\bguaranteed\b/i.test(src) && !/League Pass/.test(src), "config.js: no free bet, guaranteed, or League Pass offer");
    src = src.split(DK_OFFER).join("").split(HR_OFFER).join("").split(FD_OFFER).join("").split(FD_DETAIL).join("");
    check(!/\$200/.test(src) && !/\$\d/.test(src), "config.js: no dollar amounts outside the pinned book offers");
  }
  if (TRACKER_LABEL_FILES.has(f)) {
    const promoHits = src.match(PROMO) || [];
    check(promoHits.every(h => /^Bonus bets?$/.test(h)), `${f}: the only promo phrase allowed is the Bonus bet label (${promoHits.join(", ") || "none"})`);
    src = src.replace(BONUS_LABEL, "");
    const m = src.match(PROMO);
    check(!m, `${f}: no promo wording besides the Bonus bet label (${m && m[0]})`);
  } else {
    const m = src.match(PROMO);
    check(!m, `${f}: no promo wording (${m && m[0]})`);
  }
}
for (const f of ["scripts/newsletter_lib.mjs", "scripts/build_pages.py", "scripts/previews.py", "scripts/seo_pages.py", ...fs.readdirSync("supabase/migrations").map(f => "supabase/migrations/" + f)]) {
  const t = fs.readFileSync(f, "utf8").split("\n").filter(l => !/BANNED|FORBIDDEN|PROMO/.test(l)).join("\n"), m = t.match(PROMO);
  check(!m, `${f}: no promo wording (${m && m[0]})`);
}
const slip = read("assets/slip-core.js").split("\n").filter(l => !/\.test\(|replace\(|= \/\^?\(/.test(l)).join("\n");
check(!PROMO.test(slip), "slip-core.js: user-facing text has no promo wording (only the slip parser's regexes do)");
// privacy page explains the visits-by-state count
const priv = text(read("privacy.html"));
check(/Visits by state \(aggregate count\)/.test(priv) && /two-letter/.test(priv) && /don't store your IP address/.test(priv) && /ls-sv/.test(priv), "privacy: visits-by-state count explained");
check(/Last updated: October 28, 2026/.test(priv), "privacy: date bumped");

// ---- browser: offers card + footer per state
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json" };
const srv = http.createServer((req, res) => {
  let f = path.join("site", decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!fs.existsSync(f)) { res.writeHead(404, { "content-type": "text/html" }); return res.end(fs.readFileSync("site/404.html")); }   // like GitHub Pages
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" }); res.end(fs.readFileSync(f));
}).listen(0);
const BASE = `http://localhost:${srv.address().port}/`;
const browser = await chromium.launch();
const visit = async (st, url = BASE) => {
  const ctx = await browser.newContext();
  await ctx.addInitScript(s => { localStorage.setItem("ls-age-ok", "1"); if (s) localStorage.setItem("ls-state", s); else localStorage.removeItem("ls-state"); }, st);
  await ctx.route(/ipdata\.info|cloudflareinsights|cdn-cgi\/rum|espncdn|site\.web\.api\.espn|site\.api\.espn|googleapis|gstatic/, r => r.abort());
  const p = await ctx.newPage(); await p.goto(url, { waitUntil: "domcontentloaded" });
  await p.waitForSelector(".slate, #app h1", { timeout: 15000 }).catch(() => {}); await p.waitForTimeout(400);
  const r = await p.evaluate(() => { const c = document.querySelector("[data-offers]"), f = document.querySelector("[data-rg-local]");
    const intro = document.querySelector(".intro-rg");
    const tools = document.querySelector(".tools");
    return { status: c ? c.dataset.status || "ok" : null, books: c ? [...c.querySelectorAll("[data-book]")].map(a => a.dataset.book) : [], text: c ? c.innerText : "",
      tels: c ? [...c.querySelectorAll("a[href^='tel:']")].map(a => a.getAttribute("href")) : [], disc: !!(c && c.querySelector(".of-disc a[href='affiliate-disclosure.html']")),
      ads: [...document.querySelectorAll("[data-ad-label]")].map(a => a.innerText),
      sections: document.querySelectorAll("section.offers").length,
      heading: (document.querySelector(".offers h3") || {}).textContent || "",
      gap: !!(tools && tools.nextElementSibling && tools.nextElementSibling.classList.contains("offers")),
      intro: intro ? intro.innerText : "",
      app: (document.querySelector("#app") || {}).innerText || "",
      footHTML: f ? f.innerHTML : "", footPx: f ? parseFloat(getComputedStyle(f).fontSize) : 0,
      foot: f ? { hidden: f.hidden && getComputedStyle(f).display === "none", t: f.innerText } : null }; });
  await ctx.close(); return r;
};
const quiet = r => !r.sections && !r.books.length && !r.heading && !r.ads.length && !r.gap && !/No Sweat|bonus bets|Bet \$5/.test(r.text + r.app);
try {
  const fl = await visit("FL");
  check(quiet(fl), `FL: no promo section, heading, card, or Ad label (${fl.books} ${fl.heading})`);
  check(/21\+/.test(fl.intro) && /1-833-PLAYWISE/.test(fl.intro) && /1-800-GAMBLER/.test(fl.intro), `FL intro keeps 21+ and both helplines`);
  check(fl.foot && !fl.foot.hidden && /PLAYWISE/.test(fl.foot.t), "FL footer: Florida helpline");
  check(/Hard Rock Bet/.test(fl.app) && !/DraftKings|FanDuel|not in FL/.test(fl.app) && !/Bet \$5/.test(fl.app), "FL home names Hard Rock Bet and does not name DraftKings or FanDuel");
  check(fl.footPx >= 14, `footer helpline at body-text size (${fl.footPx}px)`);
  const nj = await visit("NJ");
  check(quiet(nj), `NJ: no promo cards (${nj.books})`);
  check(/21\+/.test(nj.intro) && /1-800-GAMBLER/.test(nj.intro), "NJ intro keeps 21+ and 1-800-GAMBLER");
  check(nj.foot && nj.foot.hidden, "NJ footer: no Florida line");
  const nv = await visit("NV");
  check(quiet(nv) && !nv.books.includes("betmgm"), `NV: no BetMGM card (${nv.books})`);
  const ny = await visit("NY");
  check(quiet(ny), "NY: no promo cards");
  check(ny.foot && !ny.foot.hidden && /New York: call 1-877-8-HOPENY/.test(ny.foot.t), `NY footer: HOPEline (${ny.foot && ny.foot.t})`);
  check(/or text HOPENY \(467369\)/.test(ny.foot.t) && /href="sms:467369"/.test(ny.footHTML), "NY footer: call or text HOPENY");
  const mi = await visit("MI");
  check(quiet(mi) && mi.foot.hidden && /1-800-GAMBLER/.test(mi.intro), "MI: no cards, 1-800-GAMBLER on the page, no Florida footer line");
  const ca = await visit("CA");
  check(quiet(ca) && /21\+/.test(ca.intro) && /1-800-GAMBLER/.test(ca.intro), `CA (not legal): no promo box, 21+ and helpline stay (${ca.status})`);
  const none = await visit(null);
  check(quiet(none) && none.foot && !none.foot.hidden && /PLAYWISE/.test(none.foot.t), "unknown state: no promo cards, static footer kept (GAMBLER + Florida)");

  // One book switched on renders only that card, and only where that book is legal.
  const switched = async (st, key) => {
    const ctx = await browser.newContext();
    await ctx.addInitScript(({ st, key }) => {
      localStorage.setItem("ls-age-ok", "1");
      localStorage.setItem("ls-state", st);
      let cfg;
      Object.defineProperty(window, "SITE_CONFIG", {
        configurable: true,
        get() { return cfg; },
        set(v) {
          cfg = v;
          if (v && v.offers) {
            v.offers.enabled = true;
            if (v.offers.books && v.offers.books[key]) v.offers.books[key].enabled = true;
          }
        },
      });
    }, { st, key });
    await ctx.route(/ipdata\.info|cloudflareinsights|cdn-cgi\/rum|espncdn|site\.web\.api\.espn|site\.api\.espn|googleapis|gstatic/, r => r.abort());
    const p = await ctx.newPage();
    await p.goto(BASE, { waitUntil: "domcontentloaded" });
    await p.waitForSelector(".slate, [data-offers]", { timeout: 15000 }).catch(() => {});
    await p.waitForTimeout(400);
    const r = await p.evaluate(() => {
      const c = document.querySelector("[data-offers]");
      return {
        books: c ? [...c.querySelectorAll("[data-book]")].map(a => a.dataset.book) : [],
        text: c ? c.innerText : "",
        sections: document.querySelectorAll("section.offers").length,
        ads: [...document.querySelectorAll("[data-ad-label]")].map(a => a.innerText),
        app: (document.querySelector("#app") || {}).innerText || "",
      };
    });
    await ctx.close();
    return r;
  };
  const paFd = await switched("PA", "fanduel");
  check(JSON.stringify(paFd.books) === '["fanduel"]' && /Bet \$5, get \$200 in bonus bets/.test(paFd.text) && !/Hard Rock|DraftKings|BetMGM/.test(paFd.text), `PA switch: only the FanDuel card (${paFd.books})`);
  check(paFd.ads.length === 1 && paFd.ads[0] === "Ad · We may earn a commission · 21+", `PA switch: Ad label only on that card (${paFd.ads})`);
  const flFd = await switched("FL", "fanduel");
  check(!flFd.books.length && !flFd.sections && /Hard Rock Bet/.test(flFd.app), `FL switch: FanDuel card hidden, Hard Rock still named in odds (${flFd.books})`);
  const flHr = await switched("FL", "hardrockbet");
  check(JSON.stringify(flHr.books) === '["hardrockbet"]' && /No Sweat Bets/.test(flHr.text) && !/DraftKings|FanDuel|BetMGM/.test(flHr.text), `FL switch: only the Hard Rock card (${flHr.books})`);
  const nyHr = await switched("NY", "hardrockbet");
  check(!nyHr.books.includes("hardrockbet") && !/No Sweat/.test(nyHr.text), `NY switch: Hard Rock card hidden where it isn't legal (${nyHr.books})`);

  // ---- state helpline outside the offers card: 404, Pro, Value, alert sheet, homepage intro (all via GeoCore.rgCallHTML)
  const spots = async (st, url, sel, prep) => {
    const ctx = await browser.newContext();
    await ctx.addInitScript(s => { localStorage.setItem("ls-age-ok", "1"); if (s) localStorage.setItem("ls-state", s); else localStorage.removeItem("ls-state"); }, st);
    await ctx.route(/ipdata\.info|cloudflareinsights|cdn-cgi\/rum|espncdn|site\.web\.api\.espn|site\.api\.espn|googleapis|gstatic|supabase/, r => r.abort());
    const p = await ctx.newPage(); await p.goto(url, { waitUntil: "domcontentloaded" });
    if (prep) await p.evaluate(prep);
    await p.waitForSelector(sel, { timeout: 15000 }).catch(() => {}); await p.waitForTimeout(400);
    const r = await p.evaluate(s => { const el = document.querySelector(s); return el ? { t: el.innerText, tels: [...el.querySelectorAll("a[href^='tel:']")].map(a => a.getAttribute("href")) } : null; }, sel);
    await ctx.close(); return r || { t: "", tels: [] };
  };
  const openAlert = async () => {   // alert sheet without Supabase: pretend signed in, open it for the first NFL game in the data
    const idx = await (await fetch("data/nfl/index.json")).json();
    window.LSAccount.signedIn = () => true;
    window.LSAlerts.open({ lg: "nfl", gid: idx.games[0].id });
  };
  const SPOTS = [["404", BASE + "nfl/games/gone-1/", "#rgCall"], ["pro", BASE + "#/pro", ".pro-rg [data-rg-call]"], ["value", BASE + "#/value", ".of-rg [data-rg-call]"],
    ["alerts", BASE, ".al-rg [data-rg-call]", openAlert], ["intro", BASE, ".intro-rg [data-rg-call]"]];
  const FL = "tel:18337529947", NY = "tel:18778467369", GAM = "tel:18004262537";
  for (const [name, url, sel, prep] of SPOTS) {
    const fl = await spots("FL", url, sel, prep), ny = await spots("NY", url, sel, prep), nj = await spots("NJ", url, sel, prep), un = await spots(null, url, sel, prep);
    check(fl.tels[0] === FL && fl.tels[1] === GAM && /Florida/.test(fl.t), `${name} FL: 1-833-PLAYWISE first, then 1-800-GAMBLER (${fl.tels})`);
    check(ny.tels[0] === NY && ny.tels[1] === GAM && !ny.tels.includes(FL), `${name} NY: 1-877-8-HOPENY first, then 1-800-GAMBLER (${ny.tels})`);
    check(JSON.stringify(nj.tels) === JSON.stringify([GAM]), `${name} NJ: 1-800-GAMBLER only (${nj.tels})`);
    check(un.tels[0] === GAM && un.tels.includes(FL), `${name} unknown state: 1-800-GAMBLER plus Florida's line (${un.tels})`);
  }
  // legal pages: the footer helpline follows the chosen state too
  for (const f of ["privacy.html", "terms.html", "responsible-gambling.html", "subscribed.html"]) {
    const ny = await spots("NY", BASE + f, "[data-rg-local]"), fl = await spots("FL", BASE + f, "[data-rg-local]");
    check(/New York: call 1-877-8-HOPENY or text HOPENY/.test(ny.t) && !/PLAYWISE/.test(ny.t), `${f} NY footer: HOPENY (${ny.t.slice(0, 60)})`);
    check(/PLAYWISE/.test(fl.t), `${f} FL footer: PLAYWISE`);
  }
  // visits-by-state count: on the live host only, once a day, just {"p_state": "NY"} (served locally; Supabase never contacted).
  // A stock Playwright context (navigator.webdriver, and a HeadlessChrome UA) must NOT count. A context given a
  // normal Chrome UA with webdriver forced off still counts once.
  {
    const serveLive = r => { const f = path.join("site", new URL(r.request().url()).pathname.replace(/\/$/, "/index.html"));
      fs.existsSync(f) ? r.fulfill({ status: 200, contentType: types[path.extname(f)] || "application/octet-stream", body: fs.readFileSync(f) }) : r.fulfill({ status: 404, body: "" }); };
    const botCtx = await browser.newContext(), botCalls = [];
    await botCtx.addInitScript(() => { localStorage.setItem("ls-age-ok", "1"); localStorage.setItem("ls-state", "NY"); });
    await botCtx.route(/ipdata\.info|cloudflareinsights|cdn-cgi\/rum|espncdn|espn\.com|googleapis|gstatic/, r => r.abort());
    await botCtx.route(/supabase\.co/, r => { botCalls.push(r.request().url()); r.fulfill({ status: 204, body: "" }); });
    await botCtx.route(/^https:\/\/linesmart\.app\//, serveLive);
    const bp = await botCtx.newPage();
    await bp.goto("https://linesmart.app/privacy.html", { waitUntil: "load" }); await bp.waitForTimeout(800);
    const botDec = await bp.evaluate(() => ({ webdriver: navigator.webdriver, d: window.GeoCore.visitDecision({ userAgent: navigator.userAgent, webdriver: navigator.webdriver, visibilityState: document.visibilityState, prerendering: document.prerendering }) }));
    check(botDec.webdriver === true && botDec.d === "skip" && !botCalls.some(u => /state_visit_bump/.test(u)), `state count: Playwright/webdriver is not counted (${botDec.webdriver} ${botDec.d} calls=${botCalls.length})`);
    await botCtx.close();

    const ctx = await browser.newContext({ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36" }), calls = [];
    await ctx.addInitScript(() => {
      localStorage.setItem("ls-age-ok", "1"); localStorage.setItem("ls-state", "NY");
      try { Object.defineProperty(Navigator.prototype, "webdriver", { get: () => false, configurable: true }); } catch (e) {}
    });
    await ctx.route(/ipdata\.info|cloudflareinsights|cdn-cgi\/rum|espncdn|espn\.com|googleapis|gstatic/, r => r.abort());
    await ctx.route(/supabase\.co/, r => { const q = r.request(); calls.push({ url: q.url(), body: q.postData(), h: q.headers() }); r.fulfill({ status: 204, body: "" }); });
    await ctx.route(/^https:\/\/linesmart\.app\//, serveLive);
    const p = await ctx.newPage();
    await p.goto("https://linesmart.app/privacy.html", { waitUntil: "load" }); await p.waitForTimeout(800);
    const wd = await p.evaluate(() => navigator.webdriver);
    const sv = calls.filter(c => /rpc\/state_visit_bump$/.test(c.url));
    check(wd === false && sv.length === 1 && sv[0].body === '{"p_state":"NY"}' && !sv[0].h.cookie && !sv[0].h.authorization, `state count: one call from a normal browser, state code only (webdriver=${wd} ${sv.length} ${sv[0] && sv[0].body})`);
    await p.goto("https://linesmart.app/terms.html", { waitUntil: "load" }); await p.waitForTimeout(800);
    check(calls.filter(c => /state_visit_bump/.test(c.url)).length === 1, "state count: once a day per browser");
    await ctx.close();
    const ctx2 = await browser.newContext(); const c2 = [];
    await ctx2.addInitScript(() => { localStorage.setItem("ls-age-ok", "1"); localStorage.setItem("ls-state", "NY"); });
    await ctx2.route(/supabase\.co/, r => { c2.push(r.request().url()); r.abort(); });
    await ctx2.route(/ipdata\.info|cloudflareinsights|espn|googleapis|gstatic/, r => r.abort());
    const p2 = await ctx2.newPage(); await p2.goto(BASE + "privacy.html", { waitUntil: "load" }); await p2.waitForTimeout(800);
    check(!c2.some(u => /state_visit_bump/.test(u)), "state count: not sent off the live host (localhost)");
    await ctx2.close();
  }
  // static spots with no state JS keep the national line plus Florida's
  const nf = read("404.html");
  check(/data-rg-call>Call or text <a href="tel:18004262537">1-800-GAMBLER<\/a>\. In Florida: <a href="tel:18337529947">1-833-PLAYWISE/.test(nf), "404.html: no-JS helpline fallback");
  check(/intro-rg[^\n]*data-rg-call/.test(read("index.html")), "index.html: homepage intro helpline follows state");
  for (const f of ["assets/pro.js", "assets/value.js", "assets/alerts.js", "assets/bets.js", "assets/site.js"])
    check(!/Call(?: or text)? (?:<a href="tel:18004262537">)?1-800-GAMBLER/.test(read(f).replace(/window\.LSGeo \? [^\n]*/g, "")), `${f}: no hardcoded 1-800-GAMBLER sentence`);
} finally { await browser.close(); srv.close(); }
console.log(`${fail ? "FAIL" : "PASS"} compliance: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
