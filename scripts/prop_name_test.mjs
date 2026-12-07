// Prop card headers show the whole player name. A long name wraps; it is not clipped
// with an ellipsis. The position/team label stays beside the name or drops below it.
// Free cards and the Pro panel. No network and no Odds API.
// Usage: env -u ODDS_API_KEY node scripts/prop_name_test.mjs
import { chromium } from "playwright";
import fs from "fs";
import http from "http";
import path from "path";

delete process.env.ODDS_API_KEY;

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const site = path.join(root, "site");
const proCss = fs.readFileSync(path.join(root, "pro/pro.css"), "utf8");
let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("FAIL " + msg); } };

const NAMES = ["Amon-Ra St. Brown", "Bartholomew Maximillian Weatherington-Smythe III"];
const META = "QB · DAL";
const card = (name, tag) => `<div class="pp-card" data-name="${name}"><div class="pp-h">${tag === "b" ? `<b>${name}</b>` : `<a href="#/p/nfl/1">${name}</a>`}<span class="pp-meta">${META}</span></div><div class="av-chips" title="Last 3 vs season"><span>Car <b>18%</b><small>14%</small></span><span>Snap <b>92%</b><small>88%</small></span></div></div>`;
const html = (pro) => `<!doctype html><html><head>
<link rel="stylesheet" href="/assets/styles.css">
${pro ? `<style>${proCss}</style>` : ""}
</head><body class="app"><main class="wrap">
<section class="ps-prop-g"><div class="pp-list pp-players" id="land">${NAMES.map(n => card(n, "a")).join("")}</div></section>
<div class="pp-list" id="game">${NAMES.map(n => card(n, "b")).join("")}</div>
<div class="ppv-players" id="panel">${NAMES.map(n => `<section class="ppv-player" data-name="${n}"><h4 class="ppv-player-h"><b>${n}</b><span class="ppv-player-team">DAL</span></h4></section>`).join("")}</div>
</main></body></html>`;

const types = { ".css": "text/css", ".woff2": "font/woff2", ".html": "text/html" };
const srv = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (u === "/free") { res.writeHead(200, { "content-type": "text/html" }); return res.end(html(false)); }
  if (u === "/pro") { res.writeHead(200, { "content-type": "text/html" }); return res.end(html(true)); }
  const f = path.join(site, u);
  if (!f.startsWith(site) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end("no"); }
  res.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" });
  res.end(fs.readFileSync(f));
}).listen(0);
await new Promise(r => srv.once("listening", r));
const base = `http://127.0.0.1:${srv.address().port}`;

function overlaps(a, b) {
  return !(a.right <= b.left + 0.5 || b.right <= a.left + 0.5 || a.bottom <= b.top + 0.5 || b.bottom <= a.top + 0.5);
}

const browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
try {
  for (const mode of ["free", "pro"]) {
    for (const width of [360, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto(`${base}/${mode}`, { waitUntil: "load" });
      await page.evaluate(() => document.fonts.ready);
      const rows = await page.evaluate(() => {
        const box = el => {
          const r = el.getBoundingClientRect();
          return { top: r.top, right: r.right, bottom: r.bottom, left: r.left, width: r.width, height: r.height };
        };
        const read = (nameEl, metaEl, cardEl) => {
          const cs = getComputedStyle(nameEl);
          const range = document.createRange();
          range.selectNodeContents(nameEl);
          const text = range.getBoundingClientRect();
          return {
            name: nameEl.textContent,
            meta: metaEl.textContent,
            textOverflow: cs.textOverflow,
            whiteSpace: cs.whiteSpace,
            sw: nameEl.scrollWidth,
            cw: nameEl.clientWidth,
            metaSw: metaEl.scrollWidth,
            metaCw: metaEl.clientWidth,
            nameBox: box(nameEl),
            metaBox: box(metaEl),
            textBox: { top: text.top, right: text.right, bottom: text.bottom, left: text.left, width: text.width, height: text.height },
            chips: cardEl.querySelector(".av-chips") ? box(cardEl.querySelector(".av-chips")) : null,
            card: box(cardEl),
          };
        };
        const land = [...document.querySelectorAll("#land .pp-card")].map(c => read(c.querySelector(".pp-h a"), c.querySelector(".pp-meta"), c));
        const game = [...document.querySelectorAll("#game .pp-card")].map(c => read(c.querySelector(".pp-h b"), c.querySelector(".pp-meta"), c));
        const panel = [...document.querySelectorAll("#panel .ppv-player")].map(c => read(c.querySelector(".ppv-player-h b"), c.querySelector(".ppv-player-team"), c));
        return {
          land, game, panel,
          pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        };
      });
      const surfaces = mode === "pro" ? [["landing", rows.land], ["game", rows.game], ["panel", rows.panel]] : [["landing", rows.land], ["game", rows.game]];
      for (const [surface, list] of surfaces) {
        for (const row of list) {
          const where = `${mode} ${width} ${surface} ${row.name}`;
          const textFits = row.textBox.right <= row.nameBox.right + 1 && row.textBox.bottom <= row.nameBox.bottom + 1 && row.textBox.left >= row.nameBox.left - 1;
          check(NAMES.includes(row.name) && row.meta.length > 0, `${where} renders the full name`);
          check(row.textOverflow !== "ellipsis" && row.whiteSpace !== "nowrap", `${where} does not use an ellipsis (${row.textOverflow}, ${row.whiteSpace})`);
          check(row.sw <= row.cw + 1 && row.metaSw <= row.metaCw + 1, `${where} name fits its box (${row.sw} > ${row.cw})`);
          check(textFits, `${where} name text is inside the name box`);
          check(!overlaps(row.nameBox, row.metaBox), `${where} name overlaps the position/team`);
          check(row.nameBox.right <= row.card.right + 1 && row.metaBox.right <= row.card.right + 1, `${where} header stays inside the card`);
          if (row.chips) check(!overlaps(row.nameBox, row.chips) && !overlaps(row.metaBox, row.chips) && row.chips.top >= row.nameBox.top, `${where} chips overlap the name`);
          const beside = row.metaBox.left >= row.nameBox.right - 1;
          const below = row.metaBox.top >= row.nameBox.bottom - 1;
          check(beside || below, `${where} position/team is neither beside nor below the name`);
        }
      }
      check(rows.pageOverflow <= 1, `${mode} ${width} page does not scroll sideways (${rows.pageOverflow}px)`);
      await page.close();
    }
  }
} finally {
  await browser.close();
  srv.close();
}

console.log(fail ? `FAIL prop names: ${pass} passed, ${fail} failed` : `PASS prop names: ${pass}/${pass}`);
process.exit(fail ? 1 : 0);
