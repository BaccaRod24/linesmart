/* LineSmart player props UI: the "Player props" section on game pages and "Prop lines" on player pages.
 * Logic lives in props-core.js (window.PropsCore); data from scripts/props.py: DraftKings lines via ESPN's free API, plus
 * Hard Rock Bet + FanDuel lines with prices from The Odds API (paid plan). Books not legal online in the visitor's state are
 * dimmed ("Not available in FL") and never linked; the graded line is the first legal book that posted the prop.
 * App helpers come from window.LSApp (app.js), read lazily because this file loads first. */
(() => {
  const C = window.PropsCore;
  const A = () => window.LSApp;
  const SUPPORTED = new Set(["nfl", "nba"]);
  const SHOW = 6;                 // players shown before "Show all"
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const load = lg => A().getJSON(`data/props/${lg}.json`);
  const RW = { o: "Over", u: "Under", p: "Push", x: "No game" };
  const BK = { draftkings: "DraftKings", hardrockbet: "Hard Rock Bet", fanduel: "FanDuel" };
  const BKS = { draftkings: "DK", hardrockbet: "Hard Rock", fanduel: "FanDuel" };
  const G = () => window.LSGeo || null;
  const avail = k => !G() || G().isAvailable(k);
  const flState = () => {
    const ev = G() && G().current && G().current();
    return !!(ev && ev.state === "FL");
  };
  // Florida never shows DraftKings or FanDuel names or prices. Other states still label an illegal book.
  const legalBooks = books => {
    const list = books || [];
    return flState() ? list.filter(b => avail(b.key)) : list;
  };
  const hrBook = p => ((p && p.books) || []).find(b => b && b.key === "hardrockbet" && C.isNum(b.line)) || null;
  /** Florida keeps a prop only when Hard Rock Bet posted it, and grades that line alone.
   *  A DraftKings or FanDuel number is not a stand-in, not a badge, and not a hit rate. */
  function statePlayer(pl) {
    if (!flState() || !pl) return pl;
    const props = [];
    for (const p of pl.props || []) {
      const hr = hrBook(p);
      if (!hr) continue;
      const same = Number(hr.line) === Number(p.line);
      props.push(Object.assign({}, p, {
        line: hr.line,
        book: "hardrockbet",
        open: p.book === "hardrockbet" ? p.open : null,
        tally: hr.tally != null ? hr.tally : (same ? p.tally : null),
        books: (p.books || []).filter(b => b.key === "hardrockbet"),
      }));
    }
    return Object.assign({}, pl, { props });
  }
  // books the visitor can bet, in state order (Florida: Hard Rock Bet only); the first that posted a prop sets its graded line
  const prefer = () => (G() ? G().sortBooks(C.BOOK_ORDER).filter(avail) : null);
  const multi = doc => !!(doc && (doc.altAt || doc.dkPriced)) || ((doc && doc.books) || []).some(k => k !== "draftkings");
  let MULTI = false;   // set per render: the file carries Odds API lines (Hard Rock / FanDuel / DraftKings prices), so show every row's per-book lines
  const am = v => (C.isNum(v) ? (v > 0 ? `+${v}` : `${v}`) : "");
  // Filled flame, one tip, inner cut-out. currentColor matches the badge. Not the emoji.
  const FLAME = `<svg class="pp-flame" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true" focusable="false"><path fill="currentColor" fill-rule="evenodd" d="M6.4.4 4.8 4.2 3.2 6.2Q2.2 8.5 2.6 11Q3.2 14.6 6.4 15.2Q10 16 13.2 13.6Q14.8 11.2 13.4 8.4L11.6 7.6 14.2 4.2 11.2 5.8 9.4 6.6 8.2 3.2zM8.1 9.6C7.3 10.5 7.3 11.8 8.1 12.5 8.9 13.2 10 12.8 10.2 11.8 10.4 10.8 9.6 9.8 8.8 9.4 8.6 9.3 8.3 9.4 8.1 9.6z"/></svg>`;

  /** One row's per-book lines: "Hard Rock 31.5  o-115 u-105 · FanDuel 30.5 ... · DK 30.5 (no prices)". */
  function bookLine(p) {
    const books = legalBooks(p.books);
    if (!MULTI || !books.length) return "";
    const line = flState() ? (books.find(b => b.key === "hardrockbet") || books[0]).line : p.line;
    const best = C.bestPrice(books, line, avail), td = p.mk === "anytime_td";
    const one = b => {
      const na = avail(b.key) ? "" : G().naLabel(b.key);
      const px = td ? (C.isNum(b.over) ? `<span class="pp-px${best.over === b.key ? " best" : ""}">Yes ${esc(am(b.over))}</span>` : `<span class="pp-px pp-nopx">no price</span>`)
        : C.isNum(b.over) || C.isNum(b.under) ? `<span class="pp-px${best.over === b.key ? " best" : ""}">o${esc(am(b.over) || "—")}</span><span class="pp-px${best.under === b.key ? " best" : ""}">u${esc(am(b.under) || "—")}</span>`
        : `<span class="pp-px pp-nopx">${b.key === "draftkings" ? "line only (ESPN)" : "no price"}</span>`;
      const ln = td ? "" : `<b>${esc(C.fmtNum(b.line))}</b>`;
      return `<span class="pp-bk${b.key === p.book && !na ? " prim" : ""}${na ? " na" : ""}"${na ? ` title="${esc(na)}"` : ""}><span class="pp-bn">${esc(BKS[b.key] || b.key)}</span>${ln}${px}${na ? `<span class="na-st">${esc(na)}</span>` : ""}</span>`;
    };
    const ord = [...books].sort((a, b) => (avail(b.key) - avail(a.key)) || (b.key === p.book) - (a.key === p.book));
    return `<div class="pp-bks" aria-label="Lines by sportsbook">${ord.map(one).join("")}</div>`;
  }

  /** One last-5 box. C.strip() is latest first (stats use it as-is); the row reverses it at render time so the newest game sits on the right.
   *  The M/D (straight from the ET date string, no Date/UTC parsing) is its own line under that box, in the same column. */
  function box(b, mk, last) {
    const date = b.d ? A().fmt(b.d + "T12:00:00Z", { month: "short", day: "numeric" }) : "";
    const tip = b.r === "x" ? `${date} ${b.ha} ${b.opp}: did not play / not in box score` : `${date} ${b.ha} ${b.opp}: ${C.fmtNum(b.v)} (${RW[b.r]})`;
    const val = b.r === "x" ? "DNP" : mk === "anytime_td" ? (b.v > 0 ? `${C.fmtNum(b.v)} TD` : "0") : C.fmtNum(b.v);
    const lab = last ? `${tip} (latest)` : tip;
    const md = /^\d{4}-\d{2}-\d{2}/.test(b.d || "") ? `${+b.d.slice(5, 7)}/${+b.d.slice(8, 10)}` : "";
    const when = md ? `<span class="pp-d" aria-hidden="true">${esc(md)}</span>` : "";
    return `<span class="pp-col" role="listitem"><span class="pp-b pp-${b.r}"${md ? ` data-d="${md}"` : ""} title="${esc(lab)}" aria-label="${esc(lab)}"><b>${esc(val)}</b><i>${esc(b.opp || "")}</i></span>${when}</span>`;
  }

  /** "+ Track" link: opens My Bets' add sheet with this player + prop picked (bets.js, window.LSBets). */
  function trackLink(p, ctx, name) {
    if (!ctx || !ctx.gid || !window.LSBets || !window.LSBets.propHref) return "";
    const href = window.LSBets.propHref(ctx.lg, ctx.gid, ctx.pid, p.mk, p.book, p.line);
    return `<a class="pp-trk" href="${esc(href)}" aria-label="${esc(`Track a bet: ${name} ${p.label}`)}">+ Track</a>`;
  }

  function moveHtml(mv) {
    if (!mv || typeof mv !== "object") return "";
    const dir = mv.dir === "up" ? "up" : "dn";
    const n = esc(C.fmtNum(mv.open)).replace(/-/g, "\u2212");
    return `<span class="pp-mv">opened ${n} <i class="tri ${dir}" aria-hidden="true"></i><span class="sr-only">${esc(mv.label)}</span></span>`;
  }

  function propRow(p, log, ctx, name) {
    if (flState() && !hrBook(p)) return "";
    const hr = flState() ? hrBook(p) : null;
    const line = hr ? hr.line : p.line;
    const tally = hr ? (hr.tally != null ? hr.tally : (Number(hr.line) === Number(p.line) ? p.tally : null)) : p.tally;
    const s = C.strip(log, p.mk, line, 5), sm = C.summary(log, p.mk, line, 5), l10 = C.rate(log, p.mk, line, 10), se = C.season(tally);
    const mv = moveHtml(C.moveText(line, hr ? (p.book === "hardrockbet" ? p.open : null) : p.open));
    const cls = sm.n ? (sm.o / sm.n > 0.5 ? "hot" : sm.o / sm.n < 0.5 ? "cold" : "") : "";
    const hot = C.isHot(log, p.mk, line);
    const l10v = l10.n ? `${l10.o}/${l10.n}` : "—";
    const seaN = se.n ? `${se.o}/${se.n}` : "—";
    const seaPct = se.pct == null ? "" : `(${se.pct}%)`;
    const track = trackLink(p, ctx, name);
    const bell = ctx && ctx.gid && window.LSAlerts && (p.books || []).some(b => avail(b.key) && C.isNum(b.line)) ? window.LSAlerts.propBell(ctx.lg, ctx.gid, ctx.pid, p.mk, name, p.label) : "";
    // Narrow screens still read "L10 6/10" and "Season 6/10 (60%)" stacked on the right (.pp-full).
    // At >=1100px the same nodes become a labeled band, and Track / Alert sit side by side (.pp-v).
    return `<div class="pp-row${hot ? " is-hot" : ""}" data-mk="${esc(p.mk)}" data-hot="${hot ? 1 : 0}">
      <div class="pp-mk"><span class="pp-lab">${esc(p.label)}${(hr || (MULTI && p.book)) ? ` <span class="pp-src">${esc(BKS[(hr || {}).key || p.book] || "")}</span>` : ""}</span><span class="pp-line">${esc(C.lineText(p.mk, line))}</span>${mv}</div>
      <div class="pp-strip pp-l5" role="list" aria-label="Last 5 games vs this line, oldest to newest">${s.length ? s.slice().reverse().map((b, i, a) => box(b, p.mk, i === a.length - 1)).join("") : `<span class="pp-none">No games yet this season</span>`}</div>
      <div class="pp-sum">
        <div class="pp-band">
          <span class="pp-hot-slot">${hot ? `<span class="pp-hot-tag">${FLAME}Hot</span>` : ""}</span>
          <div class="pp-st pp-hit"><em>Hit rate</em><b class="pp-xs ${cls}">${esc(sm.text)}</b></div>
          <div class="pp-st pp-l10"><em>L10</em><span class="pp-full">L10 ${esc(l10v)}</span><b class="pp-v">${esc(l10v)}</b></div>
          <div class="pp-st pp-sea"><em>Season</em><span class="pp-full">Season ${esc(se.text)}</span><b class="pp-v">${esc(seaN)}</b>${seaPct ? `<span class="pp-pct">${esc(seaPct)}</span>` : ""}</div>
        </div>
        <div class="pp-acts">${track}${bell}</div>
      </div>
      ${bookLine(p)}
    </div>`;
  }

  function playerCard(lg, pl, opts = {}) {
    const who = statePlayer(pl);
    const rows = (who.props || []).map(p => propRow(p, who.log, opts.gid ? { lg, gid: opts.gid, pid: who.pid } : null, who.n)).join("");
    if (!rows) {
      if (!flState()) return "";
      return `<div class="card note pp-fl-empty" data-team="${esc(pl.t)}" data-pid="${esc(pl.pid)}">No Hard Rock Bet line for ${esc(pl.n)}.</div>`;
    }
    return `<div class="pp-card" data-team="${esc(who.t)}" data-pid="${esc(who.pid)}">
      <div class="pp-h">${opts.noLink ? `<b>${esc(who.n)}</b>` : `<a href="#/p/${esc(lg)}/${esc(who.pid)}">${esc(who.n)}</a>`}<span class="pp-meta">${esc([who.pos, who.ta].filter(Boolean).join(" · "))}</span></div>
      ${rows}
    </div>`;
  }

  const legend = `<div class="pp-legend"><span><i class="pp-dot pp-o"></i>Over</span><span><i class="pp-dot pp-u"></i>Under</span><span><i class="pp-dot pp-p"></i>Push / no game</span><span class="pp-lt">Latest game first · graded vs today's line</span></div>`;
  // ESPN's per-line lastUpdated stamps run hours ahead of real time, so show when we last fetched the lines instead.
  function foot(doc) {
    const when = doc && doc.gen ? ` Lines checked ${A().fullET(doc.gen)}.` : "";
    const hist = doc && doc.historyScope ? ` History: ${esc(doc.historyScope)}.` : "";
    if (flState()) return `<div class="note pp-note">Lines: Hard Rock Bet.${when} Past games are graded against the current line, so hit rates describe history, not a prediction.${hist}</div>`;
    if (!multi(doc)) return `<div class="note pp-note">Lines: DraftKings, via ESPN's free odds feed.${when} Prices aren't shown. Past games are graded against the current line, so hit rates describe history, not a prediction.${hist}</div>`;
    const alt = doc.altAt ? ` (last pull ${A().fullET(doc.altAt)})` : "";
    const dkFb = "; when The Odds API has no DraftKings line, DraftKings falls back to ESPN's free feed (line only, no prices), which also gives DraftKings' opening line";
    const ev = G() ? G().current() : null, out = ev && ev.state ? C.BOOK_ORDER.filter(k => !avail(k)) : [];
    const outNote = out.length ? ` ${out.map(k => BK[k]).join(" and ")} ${out.length > 1 ? "aren't" : "isn't"} available in ${esc(ev.stateName)}; ${out.length > 1 ? "their" : "its"} odds are shown dimmed, for price comparison only.` : "";
    return `<div class="note pp-note">Lines: Hard Rock Bet, FanDuel and DraftKings via The Odds API with prices. The main markets refresh about every 2 h for games in the next 36 h; the other markets about every 6 h. NFL games further out, through 8 days, refresh about every 18 h${alt}${dkFb}. Each prop is graded against the first book you can bet in your state that posted it (labelled next to the market); best over/under price on that line is green.${outNote}${when} Past games are graded against the current line, so hit rates describe history, not a prediction.${hist}</div>`;
  }
  /** Section subtitle: the books in this file, legal-in-state first, others tagged "Not available in XX". */
  function subTitle(doc) {
    if (flState()) return `Hard Rock Bet · last 5 vs line`;
    if (!multi(doc)) return `DraftKings · last 5 vs line${G() ? G().naTag("draftkings") : ""}`;
    const ks = (G() ? G().sortBooks(doc.books) : doc.books).filter(k => BK[k]);
    return ks.map(k => `<span class="${avail(k) ? "" : "pp-na-bk"}">${esc(BK[k])}${avail(k) ? "" : G().naTag(k)}</span>`).join(" · ") + " · last 5 vs line";
  }

  /** Placeholder on the game page; mount() fills it. */
  function gameSlot(lg, g) {
    if (!SUPPORTED.has(lg) || !g || g.state !== "pre") return "";
    return `<div class="section-title" id="props">Player props <span class="st-sub" id="ppSub">last 5 vs line</span></div><div id="ppBox" class="pp"><div class="card note">Loading player props…</div></div>`;
  }

  async function mountGame(el, lg, g, alive = () => true) {
    let doc = null;
    try { doc = await load(lg); } catch (e) { /* no props file yet */ }
    if (!alive()) return;
    const order = [String(g.away.id), String(g.home.id)];
    MULTI = multi(doc);
    const players = doc ? C.byPlayer(doc, g.id, order, prefer()).map(statePlayer) : [];
    const sub = document.getElementById("ppSub");
    if (sub) sub.innerHTML = doc ? subTitle(doc) : (flState() ? "Hard Rock Bet · last 5 vs line" : `DraftKings · last 5 vs line${G() ? G().naTag("draftkings") : ""}`);
    if (!players.some(p => (p.props || []).length)) {
      el.innerHTML = `<div class="card note">${flState() ? "Hard Rock Bet hasn't" : doc && multi(doc) ? "No sportsbook has" : "DraftKings hasn't"} posted player props for this game yet${lg === "nba" ? " (NBA props usually appear the day before tip-off)" : " (NFL props fill in during game week)"}. Check back closer to game time.</div>`;
      return;
    }
    const teams = [[g.away.id, g.away.abbr], [g.home.id, g.home.abbr]];
    const mkts = Object.keys(doc.markets || {}).filter(m => players.some(p => p.props.some(x => x.mk === m)));
    const nHot = players.reduce((a, p) => a + p.props.filter(x => C.isHot(p.log, x.mk, x.line)).length, 0);
    const tabs = `<div class="pp-tabs" role="group" aria-label="Team">${[["", "All"], ...teams].map(([id, ab], i) => `<button class="${i ? "" : "on"}" data-f="${esc(id)}" aria-pressed="${!i}">${esc(ab)}</button>`).join("")}`
      + `<button class="pp-hot" data-hot aria-pressed="false" title="Only props that went over in at least 4 of his last 5 games (or all of them, with 2-4 games played)"><span class="pp-hot-lab">${FLAME}Hot: 4/5+ over</span><span class="pp-n">${nHot}</span></button></div>`;
    const chips = mkts.length > 1 ? `<div class="pp-chips" role="group" aria-label="Prop type"><button class="on" data-m="" aria-pressed="true">All props</button>${mkts.map(m => `<button data-m="${esc(m)}" aria-pressed="false">${esc(doc.markets[m][1])}</button>`).join("")}</div>` : "";
    el.innerHTML = tabs + chips + legend + `<div class="pp-list">${players.map(p => playerCard(lg, p, { gid: g.id })).join("")}</div>`
      + `<div class="card note pp-empty" hidden></div><button class="pp-more" hidden></button>` + foot(doc);
    if (window.LSAdv) window.LSAdv.decorateProps(el, lg).catch(() => {});   // usage chips (assets/adv.js)
    const f = { team: "", mk: "", hot: false };
    let open = false;
    const more = el.querySelector(".pp-more"), empty = el.querySelector(".pp-empty");
    const draw = () => {
      const cards = [...el.querySelectorAll(".pp-card")].filter(c => {
        let any = false;
        c.querySelectorAll(".pp-row").forEach(r => { const m = (!f.mk || r.dataset.mk === f.mk) && (!f.hot || r.dataset.hot === "1"); r.hidden = !m; any = any || m; });
        const m = any && (!f.team || c.dataset.team === f.team); c.hidden = !m; return m;
      });
      cards.forEach((c, i) => { if (!open && i >= SHOW) c.hidden = true; });
      more.hidden = open || cards.length <= SHOW;
      more.textContent = `Show all ${cards.length} players`;
      empty.hidden = cards.length > 0;
      empty.textContent = f.hot ? "No props over the line in 4 of the last 5 games (or every game, for players with fewer) for this selection." : "No props match this selection.";
      el.querySelectorAll(".pp-fl-empty").forEach(n => { n.hidden = !!f.hot || !!f.mk || (!!f.team && n.dataset.team !== f.team); });
    };
    const group = (sel, key, attr) => el.querySelectorAll(sel).forEach(b => b.addEventListener("click", () => {
      el.querySelectorAll(sel).forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
      f[key] = b.dataset[attr]; draw();
    }));
    group(".pp-tabs [data-f]", "team", "f");
    group(".pp-chips [data-m]", "mk", "m");
    const hb = el.querySelector(".pp-hot");
    hb.addEventListener("click", () => { f.hot = !f.hot; hb.classList.toggle("on", f.hot); hb.setAttribute("aria-pressed", String(f.hot)); draw(); });
    more.addEventListener("click", () => { open = true; draw(); });
    draw();
  }

  /** Player page: "Prop lines" for any upcoming game with props (DraftKings / Hard Rock Bet / FanDuel). Renders nothing when there are none. */
  async function mountPlayer(el, lg, pid, alive = () => true) {
    if (!SUPPORTED.has(lg) || !el) return;
    let doc = null, idx = null;
    try { [doc, idx] = await Promise.all([load(lg), A().getJSON(`data/${lg}/index.json`).catch(() => null)]); } catch (e) { return; }
    if (!alive()) return;
    MULTI = multi(doc);
    const games = C.forPlayer(doc, pid, prefer());
    if (!games.length) return;
    const byId = new Map(((idx && idx.games) || []).map(x => [String(x.id), x]));
    el.innerHTML = `<div class="section-title" id="props">Prop lines <span class="st-sub">${subTitle(doc)}</span></div><div class="pp">${legend}` + games.map(({ gid, player }) => {
      const g = byId.get(String(gid));
      const opp = g ? (String(g.home.id) === String(player.t) ? `vs ${g.away.abbr}` : `@ ${g.home.abbr}`) : "";
      const hdr = g ? `<a class="pp-game" href="#/g/${esc(lg)}/${esc(gid)}"><b>${esc(opp)}</b><span>${esc(A().fullET(g.date))}</span><span class="pp-go">Game <svg class="ic ic-arr" aria-hidden="true"><use href="#i-arrow"/></svg></span></a>` : "";
      return hdr + playerCard(lg, player, { noLink: true, gid: g && g.state === "pre" ? gid : null });
    }).join("") + foot(doc) + `</div>`;
  }

  const LAND_SHOW = 4;

  /** Props landing: today's (or the next upcoming) player lines, one block per game, using the same player cards as the game page. */
  async function mountLanding(el, lg, slate, allGames, alive = () => true, opts = {}) {
    if (!el || !SUPPORTED.has(lg)) return;
    let doc = null;
    try { doc = await load(lg); } catch (e) { /* no props file */ }
    if (!alive()) return;
    if (!doc || !doc.games) { el.innerHTML = ""; return; }
    MULTI = multi(doc);
    const hotOnly = !!(opts && opts.hot);
    const hotProps = p => (p.props || []).filter(x => C.isHot(p.log, x.mk, x.line));
    const hasLines = g => {
      const slot = g && doc.games[String(g.id)];
      if (!slot || !(slot.props || []).length) return false;
      const players = C.byPlayer(doc, g.id, [], prefer()).map(statePlayer);
      if (hotOnly) return players.some(p => hotProps(p).length);
      return players.some(p => (p.props || []).length) || flState();
    };
    let list = (slate || []).filter(hasLines);
    let head = hotOnly ? "Hot props" : "Today's prop lines";
    if (!list.length) {
      list = (allGames || []).filter(g => g && g.state === "pre" && hasLines(g)).sort((a, b) => String(a.date).localeCompare(String(b.date)));
      head = hotOnly ? "Hot props" : "Upcoming prop lines";
    }
    if (!list.length) {
      el.innerHTML = `<div class="section-title" id="psProps">${esc(head)}</div><div class="card note ps-empty">${hotOnly ? "No props went over in 4 of the last 5 games on this slate. The games below still open." : "No player props are posted for these games yet. The games below still open, and Stats still opens."}</div>`;
      return;
    }
    const when = g => (window.LiveCore && window.LiveCore.isCanceledOrPostponed && window.LiveCore.isCanceledOrPostponed(g)) ? (window.LiveCore.heldStatus ? window.LiveCore.heldStatus(g) : (g.statusDetail || "Canceled")) : g.state === "in" ? (g.statusDetail || "Live") : g.state === "post" ? "Final" : A().timeET(g.date);
    const nm = g => `${(g.away || {}).abbr || (g.away || {}).short || ""} @ ${(g.home || {}).abbr || (g.home || {}).short || ""}`;
    const blocks = [];
    let nLines = 0;
    for (const g of list) {
      let players = C.byPlayer(doc, g.id, [String((g.away || {}).id || ""), String((g.home || {}).id || "")], prefer()).map(statePlayer);
      if (hotOnly) players = players.map(p => Object.assign({}, p, { props: hotProps(p) })).filter(p => p.props.length);
      if (!players.length) continue;
      nLines += players.reduce((a, p) => a + p.props.length, 0);
      blocks.push({ g, players });
    }
    if (!alive()) return;
    if (!blocks.length) {
      el.innerHTML = `<div class="section-title" id="psProps">${esc(head)}</div><div class="card note ps-empty">${hotOnly ? "No props went over in 4 of the last 5 games on this slate. The games below still open." : "No player props are posted for these games yet. The games below still open, and Stats still opens."}</div>`;
      return;
    }
    const subBits = hotOnly ? `${nLines} at 4/5+ over · ${blocks.length} ${blocks.length === 1 ? "game" : "games"}` : `${nLines} lines · ${blocks.length} ${blocks.length === 1 ? "game" : "games"}`;
    el.innerHTML = `<div class="section-title" id="psProps">${esc(head)} <span class="st-sub">${subBits}</span></div><div id="psSubHome"><div class="ps-prop-sub">${subTitle(doc)}</div></div><div class="pp ps-props"><div id="psLegHome">${legend}</div>`
      + blocks.map(({ g, players }) => `<section class="ps-prop-g" aria-label="${esc(nm(g))}">
          <a class="pp-game" href="#/g/${esc(lg)}/${esc(g.id)}/props"><b>${esc(nm(g))}</b><span>${esc(when(g))}</span><span class="pp-go">All props</span></a>
          <div class="pp-list pp-players">${players.map(p => playerCard(lg, p, { gid: g.state === "pre" ? g.id : null })).join('<hr class="pp-player-rule">')}</div>
          <button type="button" class="pp-more" hidden>Show all ${players.length} players</button>
        </section>`).join("")
      + foot(doc) + `</div>`;
    if (window.LSAdv) window.LSAdv.decorateProps(el, lg).catch(() => {});
    placePropsRail();
    el.querySelectorAll(".ps-prop-g").forEach(sec => {
      const more = sec.querySelector(".pp-more");
      const cards = [...sec.querySelectorAll(".pp-card")];
      let open = false;
      const draw = () => {
        cards.forEach((c, i) => { c.hidden = !open && i >= LAND_SHOW; });
        sec.querySelectorAll(".pp-player-rule").forEach(rule => {
          const prev = rule.previousElementSibling, next = rule.nextElementSibling;
          const skip = el => !el || el.hidden || el.classList.contains("pp-fl-empty");
          rule.hidden = skip(prev) || skip(next);
        });
        if (more) { more.hidden = open || cards.length <= LAND_SHOW; more.textContent = `Show all ${cards.length} players`; }
      };
      if (more) more.addEventListener("click", () => { open = true; draw(); });
      draw();
    });
  }

  /** Props landing only. At >=1600px the sport chips, legend and book line sit in the left rail.
   *  Narrower widths put the legend and the book line back above the list, where they were. */
  function placePropsRail() {
    const wide = window.matchMedia("(min-width:1600px)").matches;
    const sub = document.querySelector(".ps-prop-sub");
    const legend = document.querySelector(".ps-props .pp-legend, #psRailLeg .pp-legend");
    const lineBox = document.getElementById("psRailLines");
    const legBox = document.getElementById("psRailLeg");
    const subHome = document.getElementById("psSubHome");
    const legHome = document.getElementById("psLegHome");
    if (wide && lineBox && legBox) {
      if (sub && !lineBox.contains(sub)) lineBox.appendChild(sub);
      if (sub && !sub.dataset.inline) {
        sub.dataset.inline = sub.innerHTML;
        const lines = [...sub.children].filter(el => el.tagName === "SPAN").map(s => s.outerHTML);
        sub.innerHTML = lines.join("") + `<span class="pp-sub-tail">last 5 vs line</span>`;
      }
      if (legend && !legBox.contains(legend)) legBox.appendChild(legend);
    } else {
      if (sub && sub.dataset.inline) { sub.innerHTML = sub.dataset.inline; delete sub.dataset.inline; }
      if (sub && subHome && !subHome.contains(sub)) subHome.appendChild(sub);
      if (legend && legHome && !legHome.contains(legend)) legHome.appendChild(legend);
    }
  }

  window.LSProps = { SUPPORTED, gameSlot, mountGame, mountPlayer, mountLanding, placeRail: placePropsRail, propRow, playerCard };
})();
