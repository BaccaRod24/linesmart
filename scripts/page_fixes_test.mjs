// Best-lines Game column, Florida DK Metcalf props link, and state-page book tables.
// Serves fixture pages with the real CSS/JS. Offline, no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/page_fixes_test.mjs
import { chromium } from "playwright";
import fs from "fs";
import http from "http";
import path from "path";

delete process.env.ODDS_API_KEY;

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const site = path.join(root, "site");
let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("FAIL " + msg); } };

const css = fs.readFileSync(path.join(site, "assets/styles.css"), "utf8");
const preview = fs.readFileSync(path.join(site, "assets/preview.js"), "utf8");
check(css.includes("min-width:10.5rem") && css.includes("overflow-wrap:break-word"), "best-lines Game column CSS keeps a min-width and break-word");
check(!/\.sx-lines[\s\S]{0,800}overflow-wrap:anywhere/.test(css), "best-lines Game column CSS does not use overflow-wrap:anywhere");
check(css.includes(".sx-state .pv-tbl table.pv-books{table-layout:auto;width:max-content;min-width:100%}"), "state-page table CSS uses auto layout on a phone");
check(preview.includes("PLAYER_ALLOWLIST") && preview.includes("/\\bDK\\s+Metcalf\\b/g") && preview.includes("hasFlBook"), "Florida filter exempts only the exact DK Metcalf player name");
check(!preview.includes("(?:DK|FD)\\s+[A-Z]"), "Florida filter does not use a broad DK/FD initials allowlist");

const shell = (page, body, extra = "") => `<!doctype html><html><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/">
<link rel="stylesheet" href="assets/styles.css">
<script src="assets/theme.js"></script>
<script src="assets/config.js"></script>
<script src="assets/site.js" defer></script>
<script src="assets/books-by-state.js" defer></script>
<script src="assets/geo-core.js" defer></script>
<script src="assets/geo.js" defer></script>
<script src="assets/preview.js" defer></script>
</head><body class="app seo-page" data-page="${page}"${extra}>
<main class="wrap" id="app">${body}</main>
</body></html>`;

const bestLines = shell("lines", `<article class="pv sx-lines">
<h1 class="pv-h1">Best betting lines today</h1>
<h2 class="sx-seg">NBA</h2>
<div class="tbl-wrap pv-tbl bl-scroll"><table class="books pv-books"><thead><tr>
<th>Game</th><th>Time (ET)</th><th>Away spread</th><th>Home spread</th><th>Over</th><th>Under</th><th>Away ML</th><th>Home ML</th>
</tr></thead><tbody><tr>
<td><a href="nba/games/indiana-pacers-at-la-clippers-2026-12-20/">Indiana Pacers at LA Clippers</a></td>
<td>10:00 PM</td>
<td><span data-fl="national">IND -5.5 (-103) DK</span><span data-fl="only">—</span></td>
<td><span data-fl="national">LAC +5.5 (-117) DK</span><span data-fl="only">—</span></td>
<td><span data-fl="national">225.5 (-110) DK</span><span data-fl="only">—</span></td>
<td><span data-fl="national">225.5 (-110) DK</span><span data-fl="only">—</span></td>
<td><span data-fl="national">IND -190 DK</span><span data-fl="only">—</span></td>
<td><span data-fl="national">LAC +159 DK</span><span data-fl="only">—</span></td>
</tr></tbody></table></div>
<h2 class="sx-seg">College Basketball</h2>
<div class="tbl-wrap pv-tbl bl-scroll"><table class="books pv-books"><thead><tr>
<th>Game</th><th>Time (ET)</th><th>Away spread</th><th>Home spread</th><th>Over</th><th>Under</th><th>Away ML</th><th>Home ML</th>
</tr></thead><tbody><tr>
<td><a href="ncaab/games/uc-irvine/">UC Irvine Anteaters at Hawai'i Rainbow Warriors</a></td>
<td>10:00 PM</td>
<td>UCI +1.5 (-105) HR</td><td>HAW -1.5 (-110) HR</td><td>139.5 (-120) HR</td><td>140.5 (-105) HR</td><td>UCI +108 HR</td><td>HAW -122 HR</td>
</tr></tbody></table></div>
</article>`);

const statePage = shell("state", `<article class="pv sx-state">
<h1 class="pv-h1">Pennsylvania sports betting</h1>
<section><h2>Today's best lines</h2>
<div class="tbl-wrap pv-tbl"><table class="books pv-books"><thead><tr>
<th>Game</th><th>Sport</th><th>When</th><th>Spread</th><th>Total</th><th>Moneyline</th>
</tr></thead><tbody>
<tr><td><a href="nba/games/okc/">Oklahoma City Thunder at Atlanta Hawks</a></td><td>NBA</td><td>Sun 7:00 PM ET</td><td>ATL -1.5 (-101)</td><td>O/U 228.5 (-110)</td><td>OKC -107 / ATL -111</td></tr>
<tr><td><a href="nfl/games/det/">Detroit Lions at Minnesota Vikings</a></td><td>NFL</td><td>Sun 8:20 PM ET</td><td>MIN -3.5 (-101)</td><td>O/U 47.5 (-113)</td><td>DET +146 / MIN -174</td></tr>
</tbody></table></div></section>
</article>`);

const steelers = shell("team", `<article class="pv sx-team">
<h1 class="pv-h1">Pittsburgh Steelers odds, schedule &amp; results</h1>
<section aria-labelledby="players" id="players-s"><h2 class="section-title" id="players">Player props</h2>
<ul class="pv-list pv-more">
<li><a href="nfl/props/aaron-rodgers/">Aaron Rodgers props</a> <span class="na">QB</span></li>
<li><a href="nfl/props/dk-metcalf/">DK Metcalf props</a> <span class="na">WR</span></li>
<li><a href="nfl/props/jaylen-warren/">Jaylen Warren props</a> <span class="na">RB</span></li>
<li>Best price at DK Sportsbook today.</li>
<li>Top line: DK FD</li>
<li>DK Odds</li>
<li>DK SGP</li>
<li>IND -190 DK</li>
</ul></section>
<p>Closing line from DraftKings. Hard Rock Bet is posted.</p>
<p>Best price DK tonight.</p>
</article>`, ` data-lg="nfl"`);

const fixtures = {
  "/best-lines-today/": bestLines,
  "/best-lines-today/index.html": bestLines,
  "/pennsylvania/": statePage,
  "/pennsylvania/index.html": statePage,
  "/nfl/teams/pittsburgh-steelers/": steelers,
  "/nfl/teams/pittsburgh-steelers/index.html": steelers,
};

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json" };
const srv = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (fixtures[p]) { res.writeHead(200, { "content-type": "text/html" }); return res.end(fixtures[p]); }
  let f = path.join(site, p);
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
const BASE = `http://127.0.0.1:${srv.address().port}/`;
const chrome = process.env.CHROME_PATH || (fs.existsSync("/usr/local/bin/google-chrome") ? "/usr/local/bin/google-chrome" : "");
const browser = await chromium.launch({ headless: true, executablePath: chrome || undefined, args: ["--no-sandbox", "--disable-dev-shm-usage"] });

async function open(state, w, h, url) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, serviceWorkers: "block" });
  await ctx.addInitScript((st) => { localStorage.setItem("ls-age-ok", "1"); localStorage.setItem("ls-state", st); }, state);
  await ctx.route(/ipdata\.info|cloudflareinsights|the-odds-api|espncdn|site\.api\.espn|googleapis|gstatic|supabase/, (r) => r.abort());
  const page = await ctx.newPage();
  await page.goto(BASE + url, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(700);
  return { ctx, page };
}

try {
  for (const [st, w, h] of [["PA", 1280, 800], ["FL", 1280, 800], ["PA", 390, 844], ["FL", 390, 844]]) {
    const { ctx, page } = await open(st, w, h, "best-lines-today/");
    const m = await page.evaluate(() => {
      const cells = [...document.querySelectorAll(".sx-lines .bl-scroll td:first-child")].map((td) => {
        const r = td.getBoundingClientRect();
        const cs = getComputedStyle(td);
        const words = (td.innerText || "").trim().split(/\s+/);
        return { text: td.innerText.replace(/\s+/g, " ").trim(), w: r.width, wrap: cs.overflowWrap, minW: parseFloat(cs.minWidth) || 0, words };
      });
      return { overflow: document.documentElement.scrollWidth - window.innerWidth, cells };
    });
    check(m.overflow <= 1, `${w} ${st} best-lines: no page-level horizontal overflow (${m.overflow})`);
    check(m.cells.length >= 2, `${w} ${st} best-lines: NBA and NCAAB Game cells are present`);
    for (const cell of m.cells) {
      check(cell.w >= 120, `${w} ${st} Game column stays readable (${cell.text}: ${Math.round(cell.w)}px)`);
      check(cell.wrap !== "anywhere", `${w} ${st} Game column does not wrap anywhere (${cell.wrap})`);
      check(!cell.text.split("\n").some((line) => line.trim().length === 1), `${w} ${st} Game names do not wrap one letter per line (${cell.text})`);
    }
    if (st === "FL") {
      const text = await page.evaluate(() => document.body.innerText);
      check(!/DraftKings|FanDuel|\bDK\b|\bFD\b/.test(text), `${w} FL best-lines hides DraftKings/FanDuel names and DK/FD tags`);
    }
    if (w === 1280) {
      const last = await page.evaluate(() => {
        const td = document.querySelector(".sx-lines .bl-scroll tr td:last-child");
        const wrap = td && td.closest(".bl-scroll");
        if (!td || !wrap) return null;
        const r = td.getBoundingClientRect(), wbox = wrap.getBoundingClientRect();
        return { text: (td.innerText || "").trim(), visible: r.right <= wbox.right + 2, wrapRight: wbox.right, cellRight: r.right };
      });
      check(last && last.text && last.visible, `1280 ${st} best-lines last column stays fully visible (${last && last.text})`);
    }
    await ctx.close();
  }

  for (const [st, w, h] of [["FL", 390, 844], ["FL", 1280, 800], ["PA", 390, 844]]) {
    const { ctx, page } = await open(st, w, h, "nfl/teams/pittsburgh-steelers/");
    const m = await page.evaluate(() => {
      const link = [...document.querySelectorAll("a")].find((a) => /DK Metcalf props/.test(a.textContent || ""));
      const text = document.body.innerText || "";
      return {
        href: link ? link.getAttribute("href") : "",
        visible: !!(link && (link.offsetWidth || link.offsetHeight || link.getClientRects().length)),
        text,
        overflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    });
    check(m.visible && /dk-metcalf/.test(m.href), `${w} ${st} Steelers page keeps the DK Metcalf props link (${m.href})`);
    if (st === "FL") {
      check(!/DraftKings|FanDuel/.test(m.text), `${w} FL Steelers page names no DraftKings or FanDuel`);
      check(!/\bDK\b/.test(m.text.replace(/\bDK Metcalf\b/g, " ")) && !/\bFD\b/.test(m.text), `${w} FL Steelers page hides DK/FD sportsbook tags`);
      check(!/Best price at DK Sportsbook today/.test(m.text), `${w} FL Steelers page strips DK Sportsbook copy`);
      check(!/Top line: DK FD/.test(m.text), `${w} FL Steelers page strips DK FD tags`);
      check(!/\bDK Odds\b/.test(m.text), `${w} FL Steelers page strips DK Odds`);
      check(!/\bDK SGP\b/.test(m.text), `${w} FL Steelers page strips DK SGP`);
      check(!/IND -190 DK/.test(m.text), `${w} FL Steelers page strips IND -190 DK`);
    }
    check(m.overflow <= 1, `${w} ${st} Steelers page has no page-level horizontal overflow`);
    await ctx.close();
  }

  for (const [st, w, h] of [["PA", 390, 844], ["FL", 390, 844], ["PA", 1280, 800]]) {
    const { ctx, page } = await open(st, w, h, "pennsylvania/");
    const m = await page.evaluate(() => {
      const table = document.querySelector(".sx-state .pv-tbl table.pv-books");
      const wrap = table && table.closest(".pv-tbl");
      const rows = [...table.querySelectorAll("tr")].map((tr) => [...tr.children].map((c) => {
        const r = c.getBoundingClientRect();
        return { t: (c.innerText || "").replace(/\s+/g, " ").trim(), l: r.left, r: r.right, w: r.width };
      }));
      let overlap = false;
      for (const row of rows) {
        for (let i = 1; i < row.length; i++) if (row[i].l + 1 < row[i - 1].r) overlap = true;
      }
      return {
        overflow: document.documentElement.scrollWidth - window.innerWidth,
        layout: table ? getComputedStyle(table).tableLayout : "",
        wrapOverflow: wrap ? getComputedStyle(wrap).overflowX : "",
        wrapScroll: wrap ? wrap.scrollWidth > wrap.clientWidth + 1 : false,
        overlap,
        nowrap: table ? getComputedStyle(table.querySelector("td")).whiteSpace : "",
        gameW: rows[1] ? rows[1][0].w : 0,
      };
    });
    check(m.overflow <= 1, `${w} ${st} state page: no page-level horizontal overflow (${m.overflow})`);
    check(!m.overlap, `${w} ${st} state page: table columns do not overlap`);
    if (w <= 699) {
      check(m.layout === "auto", `${w} ${st} state table uses auto layout (${m.layout})`);
      check(m.wrapOverflow === "auto" || m.wrapOverflow === "scroll", `${w} ${st} state table scroll is inside .pv-tbl (${m.wrapOverflow})`);
      check(m.nowrap === "nowrap", `${w} ${st} state table cells stay nowrap (${m.nowrap})`);
      check(m.gameW >= 120, `${w} ${st} state Game column stays readable (${Math.round(m.gameW)}px)`);
    }
    await ctx.close();
  }
} finally {
  await browser.close();
  srv.close();
}
console.log(`${fail ? "FAIL" : "PASS"} page fixes: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
