// ===== LineSmart site config — change the brand name here (one spot) =====
window.SITE_CONFIG = {
  name: "LineSmart",
  tagline: "Betting data & matchup intel",
  defaultLeague: "nfl",          // used if it has games; otherwise first league with games
  timeZone: "America/New_York",  // all times shown in ET
  // Browser push for line alerts. Public key only. The private key is the GitHub secret VAPID_PRIVATE_KEY.
  push: {
    vapidPublicKey: "BD6M8jy5a4UYu59J2WpT1HYBYMp9RyNMEnx50HoovjWRAvw2A4Vs3m7dwd7Zp4U_Py1ATPbsjwc4iz8GAopkFe4",
  },
  tzLabel: "ET",
  // Affiliate disclosure. Keep `enabled: false` until the site actually carries affiliate links.
  // When true, every [data-aff-disclosure] slot (footer, near sportsbook lines) shows `text`, and
  // LineSmart.affDisclosure() returns the line for views rendered in JS. Update affiliate-disclosure.html too.
  affiliate: {
    enabled: false,
    text: "Some links on LineSmart are affiliate links: we may earn a commission if you sign up, at no cost to you. It never changes the odds we show.",
  },
  // Cloudflare Web Analytics (cookieless). `cfToken` is the PUBLIC site tag from the Cloudflare dashboard
  // (Web Analytics > Manage site > JS snippet: data-cf-beacon token). Set "" to turn analytics off.
  // site.js injects the beacon ONLY when location.hostname is in `hosts`, so local servers,
  // previews and the test suites never load it and test traffic isn't counted.
  analytics: {
    cfToken: "353a52038b2e4d338fcc1ebde3aa17be",
    hosts: ["linesmart.app", "www.linesmart.app"],
    // Daily visits-by-state count (assets/geo.js, privacy.html#state-counts): only the 2-letter state code, once a day per
    // real visible browser, on `hosts` only. Crawlers, monitors, headless browsers, prefetch/prerender and hidden loads
    // are skipped (assets/geo-core.js visitDecision). Needs supabase/migrations/20261028_state_visits.sql and
    // 20261028_state_visits_bot_filter.sql run first (until then the call just 404s, or accepts bots if only the first
    // ran). Set rpc to "" to turn it off. The key is the public publishable key (same as news-core.js).
    stateCounts: {
      rpc: "https://ctklbryattbbsqdmteny.supabase.co/rest/v1/rpc/state_visit_bump",
      key: "sb_publishable_CP-WGhBFJnoN8exJRtCu2g_CPODay7V",
    },
  },
  // Visitor state for state-aware offers (assets/geo.js). Free keyless HTTPS geo-IP lookup, cached in
  // localStorage; the "Your state" picker overrides it. Lookups run only on `hosts` (tests set ls-geo-force).
  geo: {
    url: "https://ipdata.info/json",   // returns { country_code: "US", region_code: "FL", ... }
    timeoutMs: 3500,
    ttlHours: 24,
    hosts: ["linesmart.app", "www.linesmart.app"],
  },
  // Sportsbook promo cards. Off until a book has an affiliate deal. To bring one book
  // back, set `enabled` to true here and `enabled: true` on that book only. The offer
  // and detail lines stay, so that is the only edit. With no book enabled, the whole
  // offers section (heading and cards) is not rendered. Cards still show only in states
  // where that book is legal (assets/books-by-state.js). The book stays in the odds either way.
  // `endsAt` is an ISO time with the ET offset; the card drops out at that instant (geo-core.js).
  // `affiliateUrl`: the tracking link once approved; until then the card links to the official site.
  // When any affiliateUrl is set, also set affiliate.enabled = true.
  offers: {
    enabled: false,
    order: ["hardrockbet", "draftkings", "fanduel", "betmgm"],
    books: {
      hardrockbet: {
        enabled: false,
        name: "Hard Rock Bet", officialUrl: "https://www.hardrock.bet/", affiliateUrl: "",
        offer: "Bet $5, get up to $500 in No Sweat Bets",
        detail: "New users. Through December 31.",
      },
      draftkings: {
        enabled: false,
        name: "DraftKings Sportsbook", officialUrl: "https://sportsbook.draftkings.com/", affiliateUrl: "",
        offer: "Bet $5, get $150 in bonus bets",
        detail: "Paid out over 14 days. Ends Jan 10, 2027.",
        endsAt: "2027-01-10T23:59:00-05:00",
      },
      fanduel: {
        enabled: false,
        name: "FanDuel Sportsbook", officialUrl: "https://sportsbook.fanduel.com/", affiliateUrl: "",
        offer: "Bet $5, get $200 in bonus bets",
        detail: "$20 a day for 10 days. Each $20 expires 24 hours after it's credited. New users. Ends Dec 31.",
        endsAt: "2026-12-31T23:59:00-05:00",
      },
      // BetMGM: offers + state book list only (no BetMGM odds data, so no odds column). Never shown in FL.
      betmgm: { enabled: false, name: "BetMGM Sportsbook", officialUrl: "https://sports.betmgm.com/", affiliateUrl: "" },
    },
  },
};
// Team marks from ESPN. The /500/scoreboard/ files are full-size PNGs (Raiders is 4096px, about 570 KB)
// even when the page draws them at 20–42px. Ask ESPN's combiner for a 2x copy instead.
// cssPx is the on-screen size. 30–34px tiles land on 64px (they used to snap 3x up to 128).
// srcset() adds the next step so a 3x screen can still sharpen; sizes= on the img keeps phones on 64.
window.LSLogo = {
  filePx: function (cssPx) {
    var want = Math.ceil((+cssPx || 22) * 2);
    if (want <= 72) return 64;
    if (want <= 96) return 96;
    if (want <= 128) return 128;
    if (want <= 192) return 192;
    return 256;
  },
  path: function (url) {
    var s = String(url || ""), at = s.indexOf("a.espncdn.com/i/teamlogos/");
    if (at < 0) return "";
    return s.slice(at + "a.espncdn.com".length).split("?")[0];
  },
  sized: function (path, n) {
    return "https://a.espncdn.com/combiner/i?img=" + path + "&w=" + n + "&h=" + n;
  },
  src: function (url, cssPx) {
    var path = this.path(url);
    return path ? this.sized(path, this.filePx(cssPx)) : String(url || "");
  },
  srcset: function (url, cssPx) {
    var path = this.path(url);
    if (!path) return "";
    var n = this.filePx(cssPx), hi = n <= 64 ? 128 : n <= 128 ? 192 : 256;
    return hi === n ? this.sized(path, n) + " " + n + "w" : this.sized(path, n) + " " + n + "w, " + this.sized(path, hi) + " " + hi + "w";
  },
};
