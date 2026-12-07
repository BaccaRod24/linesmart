/* LineSmart state-aware offers: pure logic (no DOM, no network). Loaded in the browser as window.GeoCore and in
 * Node tests via require(). Data: data/books-by-state.json (browser: window.BOOKS_BY_STATE from assets/books-by-state.js,
 * generated from that JSON). Shape: { books, urls, helplines, gambler, states: { FL: { name, slug, onlineLegal, books } } }.
 *
 * evaluate(doc, offersCfg, loc) -> {
 *   status: "unknown" (no lookup / failed) | "nonus" (outside the US) | "notlegal" (no legal online sports betting)
 *         | "nobooks" (legal online, but none of our books) | "ok",
 *   state, stateName, source ("override" | "lookup" | null),
 *   available: book keys legal there (offer order; Hard Rock first), unavailable: book keys NOT legal there
 *   (only when the state is known), offers: [{ key, name, url, affiliate, offer, detail, endsAt }], defaultBook, note }
 * Offers are only ever built for books in `available`, so a state where a book isn't legal can't get its CTA.
 * A card is included only when cfg.enabled === true and that book's enabled === true (both default off).
 * A book with endsAt drops out of offers at that instant. It stays in available, so the odds column is unchanged.
 * evaluate(doc, offersCfg, loc, now): now is a ms timestamp or Date; omitted means Date.now(). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.GeoCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const OUTSIDE = "XX";   // picker value for "Outside the US"
  const BOOK_KEYS = ["hardrockbet", "draftkings", "fanduel", "betmgm"];

  // One file for the page build and the browser. Node reads the JSON; the browser uses the generated script.
  function loadBooksDoc() {
    if (typeof module === "object" && module.exports && typeof require === "function") return require("../../data/books-by-state.json");
    const g = typeof self !== "undefined" ? self : typeof globalThis !== "undefined" ? globalThis : {};
    return g.BOOKS_BY_STATE || null;
  }
  const BOOKS_DOC = loadBooksDoc() || {};

  // A saved override wins over the geo-IP lookup. Returns { country, region, source } or null.
  function resolve(override, lookup) {
    if (override === OUTSIDE) return { country: "OTHER", region: null, source: "override" };
    if (override && /^[A-Z]{2}$/.test(override)) return { country: "US", region: override, source: "override" };
    if (lookup && lookup.country) return { country: String(lookup.country).toUpperCase(), region: lookup.region ? String(lookup.region).toUpperCase() : null, source: "lookup" };
    return null;
  }

  // Normalize a geo-IP response (ipdata.info: country_code / region_code; tolerant of other common shapes).
  function parseLookup(j) {
    if (!j || typeof j !== "object") return null;
    const country = j.country_code || j.countryCode || j.country || null;
    let region = j.region_code || j.regionCode || null;
    if (!country || typeof country !== "string" || country.length !== 2) return null;
    if (region && typeof region === "string") region = region.toUpperCase().replace(/^US-/, "");
    return { country: country.toUpperCase(), region: region && /^[A-Z]{2}$/.test(region) ? region : null };
  }

  // Hidden at and after endsAt. A missing endsAt stays up. An unparseable endsAt stays down.
  function offerOpen(b, now) {
    if (!b || !b.endsAt) return true;
    const end = Date.parse(b.endsAt);
    if (!Number.isFinite(end)) return false;
    return now < end;
  }

  function offerFor(key, cfg, now) {
    const b = ((cfg || {}).books || {})[key];
    // Missing `enabled` is off, so a book comes back only when its flag is set true.
    if (!b || b.enabled !== true) return null;
    const url = b.affiliateUrl || b.officialUrl || "";
    if (!/^https:\/\//.test(url)) return null;
    const t = now == null ? Date.now() : (now instanceof Date ? now.getTime() : Number(now));
    if (!offerOpen(b, t)) return null;
    return { key, name: b.name || key, url, affiliate: !!b.affiliateUrl, offer: b.offer || "", detail: b.detail || "", endsAt: b.endsAt || "" };
  }

  function evaluate(doc, cfg, loc, now) {
    const states = (doc && doc.states) || {};
    const order = ((cfg && cfg.order) || BOOK_KEYS).filter(k => BOOK_KEYS.includes(k));
    const base = { status: "unknown", state: null, stateName: null, source: loc ? loc.source : null, available: [], unavailable: [], offers: [], defaultBook: null, note: null };
    if (!loc) return base;
    if (loc.country !== "US" && loc.country !== "PR") return { ...base, status: "nonus" };
    const code = loc.country === "PR" ? "PR" : loc.region;
    const st = code && states[code];
    if (!st) return base;   // US but no usable region: treat as unknown until the visitor picks one
    const legalBooks = new Set(st.onlineLegal ? st.books || [] : []);
    const available = order.filter(k => legalBooks.has(k));
    const unavailable = BOOK_KEYS.filter(k => !legalBooks.has(k));
    const status = !st.onlineLegal ? "notlegal" : available.length ? "ok" : "nobooks";
    const offers = cfg && cfg.enabled === true ? available.map(k => offerFor(k, cfg, now)).filter(Boolean) : [];
    return { ...base, status, state: code, stateName: st.name, available, unavailable, offers, defaultBook: available[0] || null, note: st.note || null, uncertain: !!st.uncertain };
  }

  const isAvailable = (ev, key) => !ev || !ev.state || !ev.unavailable.includes(key);
  const naLabel = (ev, key) => (isAvailable(ev, key) ? "" : `Not available in ${ev.state}`);
  // sort book keys so the ones legal in the visitor's state come first, in offer order (Hard Rock first in FL)
  // State problem-gambling helplines, verified Oct 27, 2026 from official state sources (FL: flgaming.gov / playwise.org;
  // AZ: problemgambling.az.gov; IN: in.gov/igc; IA: yourlifeiowa.org / hhs.iowa.gov; NY: oasas.ny.gov/hopeline).
  // Michigan now promotes 1-800-GAMBLER (MGCB, Feb 2024), so it uses the national line. Any other state -> 1-800-GAMBLER.
  // Only add a state here after checking an official source. `sms`/`smsName`: a text line, shown in the footer (NY HOPEline:
  // call 1-877-8-HOPENY or text HOPENY to 467369).
  // Helplines live in data/books-by-state.json (verified Oct 27, 2026). A state line is added only after an official
  // source is checked. Michigan uses 1-800-GAMBLER (MGCB, Feb 2024). Any other state falls back to gambler.
  const GAMBLER = Object.assign({ local: false }, BOOKS_DOC.gambler || { name: "1-800-GAMBLER", tel: "18004262537", url: "https://www.1800gambler.net", label: "1800gambler.net" });
  const HELPLINES = BOOKS_DOC.helplines || {};
  // helpline("FL") -> the state's own line ({ ..., local: true }); unknown/other states -> 1-800-GAMBLER (local: false)
  function helpline(code) {
    const h = code && HELPLINES[String(code).toUpperCase()];
    return h ? { ...h, local: true } : { ...GAMBLER };
  }

  // Helpline sentence (HTML) for an evaluate() result, shared by geo.js (app spots) and 404.html: the visitor's state
  // line first, then 1-800-GAMBLER; other states -> 1-800-GAMBLER only; unknown state -> 1-800-GAMBLER plus Florida's line.
  const escH = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const telA = h => `<a href="tel:${h.tel}">${escH(h.name)}</a>`;
  function rgCallHTML(ev) {
    const code = ev && ev.status !== "nonus" ? ev.state : null;
    const h = helpline(code);
    if (h.local) return `Call ${telA(h)} (${escH((ev && ev.stateName) || code)}) or ${telA(GAMBLER)}.`;
    if (code || (ev && ev.status === "nonus")) return `Call or text ${telA(GAMBLER)}.`;
    return `Call or text ${telA(GAMBLER)}. In Florida: ${telA(helpline("FL"))}.`;
  }

  function sortBooks(ev, keys) {
    const rank = k => { const i = ev && ev.available ? ev.available.indexOf(k) : -1; return i >= 0 ? i : 50 + BOOK_KEYS.indexOf(k); };
    return [...keys].sort((a, b) => rank(a) - rank(b));
  }

  // Visits-by-state: which page views are real enough to count. The same pattern is embedded in
  // supabase/migrations/20261028_state_visits_bot_filter.sql (matched there, never stored).
  // Literals are lowercase; isBotUserAgent lowercases the UA before testing. `\.` is a literal dot
  // in both JavaScript and Postgres POSIX regexes. The trailing alternative is a standalone
  // bot/crawler/spider token, so "Cubot" and "both" are not treated as bots.
  const BOT_UA_SOURCES = [
    "googlebot", "adsbot-google", "mediapartners-google", "feedfetcher-google", "storebot-google",
    "google-inspectiontool", "google-read-aloud", "google-safety", "apis-google", "duplexweb-google",
    "google favicon", "bingbot", "bingpreview", "msnbot", "adidxbot", "duckduckbot", "yandexbot",
    "applebot", "ahrefsbot", "ahrefs", "semrushbot", "semrush", "mj12bot", "dotbot", "rogerbot",
    "petalbot", "amazonbot", "gptbot", "chatgpt-user", "oai-searchbot", "searchbot", "claudebot",
    "claude-user", "anthropic-ai", "perplexitybot", "perplexity-user", "ccbot", "ia_archiver",
    "archive.org_bot", "facebot", "facebookexternalhit", "meta-externalagent", "meta-externalfetcher",
    "twitterbot", "linkedinbot", "slackbot", "slack-imgproxy", "discordbot", "telegrambot", "embedly",
    "quora link preview", "skypeuripreview", "redditbot", "pinterestbot", "uptimerobot", "pingdom",
    "pingbot", "statuscake", "site24x7", "betteruptime", "better uptime", "freshping", "hetrix",
    "checkly", "datadog", "newrelic", "catchpoint", "thousandeyes", "alertsite", "headlesschrome",
    "headless", "phantomjs", "puppeteer", "playwright", "selenium", "webdriver", "cypress",
    "nightwatch", "slimerjs", "electron", "screaming frog", "curl/", "wget", "python-requests",
    "python-urllib", "python/", "aiohttp", "httpx/", "go-http-client", "okhttp", "libwww", "scrapy",
    "java/", "apache-httpclient", "node-fetch", "undici", "axios/", "postman", "insomnia",
    "lighthouse", "chrome-lighthouse", "ptst/", "gtmetrix", "pagespeed", "bytespider", "baiduspider",
    "yisouspider", "sogou web spider", "sogou spider", "exabot", "seznambot", "qwantify", "barkrowler",
    "blexbot", "seekport", "zoominfobot", "dataforseobot", "serpstatbot", "megaindex", "linesmart/",
    "cron-job.org", "spider", "crawler", "slurp", "robot",
  ];
  const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const BOT_UA_EXTRA = "(?:^|[^a-z0-9])(?:bots?|crawlers?|spiders?)(?:[^a-z0-9]|$)";
  const BOT_UA_RE = BOT_UA_SOURCES.map(escRe).join("|") + "|" + BOT_UA_EXTRA;
  const BOT_UA = new RegExp(BOT_UA_RE);

  function isBotUserAgent(ua) {
    if (ua == null) return false;
    const s = String(ua);
    if (!s) return false;
    return BOT_UA.test(s.toLowerCase());
  }

  // "count" sends the once-a-day bump. "wait" is a real browser that isn't visible yet (background tab
  // or a prerender that may still be activated). "skip" is automation, a known crawler/monitor, or a
  // prefetch/prerender request. Purpose headers describe that one request; prerendering describes the
  // document, which can become a real view, so prerendering waits instead of skipping.
  // ESPN writes "Draft Kings". A bare "Hard Rock" is Hard Rock Bet. Other text stays as written,
  // including a sentence that mentions Hard Rock Bet by its full name already.
  function displayBook(name) {
    if (name == null) return name;
    const raw = String(name);
    const key = raw.trim().toLowerCase().replace(/[^a-z]/g, "");
    if (key === "draftkings") return "DraftKings";
    if (key === "hardrock" || key === "hardrockbet") return "Hard Rock Bet";
    if (key === "fanduel") return "FanDuel";
    if (raw.indexOf("Draft Kings") >= 0) return raw.split("Draft Kings").join("DraftKings");
    return raw;
  }

  function visitDecision(env) {
    const e = env || {};
    if (e.webdriver === true || e.webdriver === 1) return "skip";
    if (isBotUserAgent(e.userAgent)) return "skip";
    if (e.prerendering === true) return "wait";
    const vis = e.visibilityState == null || e.visibilityState === "" ? "visible" : String(e.visibilityState);
    if (vis !== "visible") return "wait";
    const purpose = `${e.purpose || ""} ${e.secPurpose || ""} ${e.xPurpose || ""}`.toLowerCase();
    if (/prefetch|prerender|preview/.test(purpose)) return "skip";
    return "count";
  }

  return { OUTSIDE, BOOK_KEYS, HELPLINES, GAMBLER, helpline, rgCallHTML, resolve, parseLookup, evaluate, isAvailable, naLabel, sortBooks, offerFor, BOT_UA_SOURCES, BOT_UA_RE, isBotUserAgent, visitDecision, displayBook };
});
