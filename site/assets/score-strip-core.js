/* Game-page score strip (B2). Pure markup, no DOM and no network.
 * Browser: window.ScoreStrip. Node: require("./score-strip-core.js").
 * The block is team names, scores, clock, down and distance, play text, venue,
 * network and weather. It never prints a sportsbook name or a price. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.ScoreStrip = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const FB = `<g transform="rotate(-35 12 12)"><ellipse cx="12" cy="12" rx="10.5" ry="6.4" fill="#22e1ff"/><path d="M7.2 12h9.6M10 10.2v3.6M12 10.2v3.6M14 10.2v3.6" stroke="#06142c" stroke-width="1.25" stroke-linecap="round" fill="none"/></g>`;
  const football = cls => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${FB}</svg>`;

  function cleanPeriod(s) {
    let t = String(s || "").trim().replace(/\s*(?:quarter|qtr\.?|period)$/i, "");
    if (/^half/i.test(t)) return "Half";
    let m = t.match(/^(\d+)\s*OT$/i) || t.match(/^OT\s*(\d+)$/i);
    if (m) return "OT" + m[1];
    if (/^OT$/i.test(t)) return "OT";
    return t;
  }

  function splitStatus(detail) {
    const raw = String(detail || "").replace(/\s+/g, " ").trim();
    if (!raw) return { period: "", clock: "", halftime: false, raw: "" };
    if (/^half(?:time)?$/i.test(raw)) return { period: "Half", clock: "", halftime: true, raw };
    let m = raw.match(/^(\d{1,2}:\d{2})\s*[-–]\s*(.+)$/);
    if (m) {
      const period = cleanPeriod(m[2]);
      return { clock: m[1], period, halftime: period === "Half", raw };
    }
    m = raw.match(/^(.+?)\s*(?:·|[-–])\s*(\d{1,2}:\d{2})$/);
    if (m && !/^\d{1,2}:\d{2}$/.test(m[1])) {
      const period = cleanPeriod(m[1]);
      return { clock: m[2], period, halftime: period === "Half", raw };
    }
    const period = cleanPeriod(raw);
    return { period, clock: "", halftime: period === "Half", raw };
  }

  function clockHTML(parts) {
    if (!parts || parts.halftime || parts.period === "Half") return `<span class="pc">Half</span>`;
    if (parts.period && parts.clock) return `<span class="pc">${esc(parts.period)}<em>·</em>${esc(parts.clock)}</span>`;
    const only = parts.clock || parts.period;
    return only ? `<span class="pc">${esc(only)}</span>` : "";
  }

  function spokenWhen(parts) {
    if (!parts || parts.halftime || parts.period === "Half") return "halftime";
    const p = parts.period, c = parts.clock;
    if (/^(1st|2nd|3rd|4th)$/i.test(p)) return c ? `${p} quarter ${c}` : `${p} quarter`;
    if (p && c) return `${p} ${c}`;
    return p || c || "";
  }

  function preWhen(iso, tz) {
    const d = new Date(iso);
    if (isNaN(+d)) return { wd: "", time: "", long: "" };
    const zone = tz || "America/New_York";
    let wd = "";
    let long = "";
    let time = "";
    try {
      wd = new Intl.DateTimeFormat("en-US", { timeZone: zone, weekday: "short" }).format(d).replace(/\./g, "").slice(0, 3).toUpperCase();
      long = new Intl.DateTimeFormat("en-US", { timeZone: zone, weekday: "long" }).format(d);
      time = new Intl.DateTimeFormat("en-US", { timeZone: zone, hour: "numeric", minute: "2-digit" }).format(d);
    } catch (e) {
      wd = "";
      long = "";
      time = "";
    }
    return { wd, time, long };
  }

  function scoreNum(t) {
    if (!t || t.score == null || t.score === "") return null;
    const n = Number(String(t.score).replace(/[^\d.-]/g, ""));
    return Number.isFinite(n) ? n : null;
  }
  function scoreText(t) {
    if (!t || t.score == null || t.score === "") return "0";
    return String(t.score);
  }
  function digits(t) {
    return String(t && t.score != null ? t.score : "").replace(/\D/g, "").length;
  }
  function scoreCls(mine, other) {
    if (mine == null || other == null) return "";
    if (mine === other) return "tie";
    return mine > other ? "lead" : "trail";
  }

  function shortName(t) {
    return String((t && (t.short || t.name || t.abbr)) || "").trim();
  }
  function cityName(t) {
    const name = String((t && t.name) || "").trim();
    const nick = String((t && t.short) || "").trim();
    if (nick && name.toLowerCase().endsWith(nick.toLowerCase()) && name.length > nick.length + 1)
      return name.slice(0, name.length - nick.length).trim();
    return nick || name || (t && t.abbr) || "Team";
  }

  function possSide(g, kind) {
    if (!g || g.state !== "in" || kind !== "football") return null;
    const id = g.live && g.live.situation && g.live.situation.possession;
    if (id == null || id === "") return null;
    const sid = String(id);
    if (g.away && String(g.away.id) === sid) return "away";
    if (g.home && String(g.home.id) === sid) return "home";
    return null;
  }

  function downRaw(sit) {
    if (!sit) return "";
    if (sit.downDistanceText) return String(sit.downDistanceText).trim();
    let t = String(sit.text || "").trim();
    t = t.replace(/\s*·\s*[A-Za-z0-9.]+\s+ball\s*$/i, "").trim();
    if (!t || /\bball$/i.test(t)) return "";
    return t;
  }
  function splitDown(text) {
    const m = String(text || "").match(/^(.*?)\s+(at\s+\S.*)$/i);
    if (!m) return { main: String(text || "").trim(), spot: "" };
    return { main: m[1].trim(), spot: m[2].trim() };
  }

  function defaultLogo(t) {
    if (!t || !t.logo) return "";
    return `<img class="logo" alt="" width="32" height="32" src="${esc(t.logo)}">`;
  }

  function dots(form) {
    const f = String(form || "");
    // Empty form keeps the 7px row so the venue line does not jump. No dash.
    if (!f) return `<span class="form form-hold" aria-hidden="true"></span>`;
    const bits = [...f].map(c => `<i class="f-${esc(c)}"></i>`).join("");
    return `<span class="form" title="${esc("Last " + f.length + ": " + f + " (most recent first)")}">${bits}</span>`;
  }

  function recLine(t, side) {
    const rec = (t && t.record) || "";
    const split = side === "home" ? t && t.homeRecord : t && t.awayRecord;
    const label = side === "home" ? "Home" : "Away";
    if (!rec && !split) return "";
    return split ? `${rec}${rec ? " · " : ""}${label} ${split}` : rec;
  }

  function teamName(t, lg) {
    const rank = t && t.rank ? `#${esc(t.rank)} ` : "";
    const label = esc((t && (t.name || t.abbr)) || "");
    if (!t || !t.id || !lg) return rank + label;
    return `${rank}<a class="tlink" href="#/t/${esc(lg)}/${esc(t.id)}">${label}</a>`;
  }

  function metaHTML(g) {
    const place = [g.venue, g.city].filter(Boolean).join(", ");
    const lines = [];
    if (place) lines.push(esc(place + (g.neutral ? " (neutral)" : "")));
    const net = (g.broadcasts || []).filter(Boolean).join(", ");
    if (net) lines.push(esc(net));
    if (g.note) lines.push(esc(g.note));
    return lines.join("<br>");
  }

  function summary(g, mode, kind, parts, down, poss, when, fin, heldText) {
    const A = g.away || {}, H = g.home || {};
    const sep = g.neutral ? "vs" : "at";
    if (mode === "pre") {
      const whenBit = [when.long, when.time].filter(Boolean).join(" ");
      return `${shortName(A)} ${sep} ${shortName(H)}${whenBit ? ", " + whenBit + " Eastern" : ""}`;
    }
    if (mode === "held") return `${shortName(A)} ${sep} ${shortName(H)}, ${heldText || "Postponed"}`;
    const hs = scoreText(H), as = scoreText(A);
    if (mode === "final") return `${shortName(H)} ${hs}, ${shortName(A)} ${as}, ${String(fin || "Final").toLowerCase()}`;
    const bits = [`${shortName(H)} ${hs}, ${shortName(A)} ${as}`];
    const whenBit = spokenWhen(parts);
    if (whenBit) bits.push(whenBit);
    if (poss === "home") bits.push(`${cityName(H)} has the ball`);
    else if (poss === "away") bits.push(`${cityName(A)} has the ball`);
    if (kind === "football" && down) bits.push(down.replace(/&/g, "and").replace(/\s+/g, " ").trim());
    return bits.join(", ");
  }

  function recordRows(c) {
    if (!c) return [];
    if (Array.isArray(c.record)) return c.record;
    if (Array.isArray(c.records)) return c.records;
    return [];
  }
  function pickRec(rows, types) {
    const want = types.map(t => t.toLowerCase());
    const row = rows.find(r => want.indexOf(String((r && (r.type || r.name)) || "").toLowerCase()) >= 0);
    if (!row) return "";
    return String(row.summary || row.displayValue || "").trim();
  }
  function logoUrl(team, boxTeam) {
    if (team && team.logo) return String(team.logo);
    const logos = (team && team.logos) || [];
    const full = logos.find(l => l && Array.isArray(l.rel) && l.rel.indexOf("full") >= 0) || logos[0];
    if (full && (full.href || full.url)) return String(full.href || full.url);
    if (boxTeam && boxTeam.logo) return String(boxTeam.logo);
    const blogs = (boxTeam && boxTeam.logos) || [];
    if (blogs[0] && (blogs[0].href || blogs[0].url)) return String(blogs[0].href || blogs[0].url);
    return "";
  }
  function shortOf(team, boxTeam, prev) {
    if (team && team.shortDisplayName) return team.shortDisplayName;
    if (boxTeam && boxTeam.shortDisplayName) return boxTeam.shortDisplayName;
    if (team && team.name && team.name !== team.displayName) return team.name;
    return (prev && prev.short) || (team && team.abbreviation) || "";
  }
  function boxTeamMap(sm) {
    const map = {};
    const rows = (sm && sm.boxscore && sm.boxscore.teams) || [];
    for (const row of rows) {
      const t = row && row.team;
      if (t && t.id != null) map[String(t.id)] = t;
    }
    return map;
  }
  function venueOf(comp, sm) {
    const onComp = comp && comp.venue;
    if (onComp && (onComp.fullName || (onComp.address && onComp.address.city))) return onComp;
    return (sm && sm.gameInfo && sm.gameInfo.venue) || {};
  }
  function broadcastNames(comp, prev) {
    const kept = prev && Array.isArray(prev.broadcasts) ? prev.broadcasts.filter(Boolean) : [];
    if (kept.length) return kept;
    const out = [];
    const add = s => {
      s = String(s || "").trim();
      if (s && out.indexOf(s) < 0) out.push(s);
    };
    for (const b of (comp && comp.broadcasts) || []) {
      if (!b) continue;
      if (b.media && b.media.shortName) add(b.media.shortName);
      else if (Array.isArray(b.names)) b.names.forEach(add);
      else if (typeof b === "string") add(b);
    }
    return out;
  }
  // ESPN lists lastFiveGames oldest first. The strip reads most recent first.
  function formFromLastFive(sm, teamId) {
    const blocks = (sm && sm.lastFiveGames) || [];
    const blk = blocks.find(b => String((b && b.team && b.team.id) || "") === String(teamId || ""));
    if (!blk) return "";
    const letters = [];
    for (const ev of blk.events || []) {
      const c = String((ev && ev.gameResult) || "").trim().toUpperCase().charAt(0);
      if (c && "WLTD".indexOf(c) >= 0) letters.push(c);
    }
    return letters.reverse().join("");
  }
  function formFromRecent(rows) {
    if (!Array.isArray(rows)) return "";
    return rows.map(r => String((r && (r.res || r.gameResult)) || "").trim().toUpperCase().charAt(0)).filter(c => c && "WLTD".indexOf(c) >= 0).join("");
  }

  // A finished game that left the league file is rebuilt from the ESPN summary.
  // Header competitors use record (singular) and team.logos, and the venue is on gameInfo.
  function fromSummary(sm, prev) {
    prev = prev || {};
    if (!sm || !sm.header) return prev;
    const comp = (sm.header.competitions || [])[0] || {};
    const st = (comp.status || {}).type || {};
    const boxes = boxTeamMap(sm);
    const cs = {};
    for (const c of comp.competitors || []) if (c && c.homeAway) cs[c.homeAway] = c;
    const venue = venueOf(comp, sm);
    const side = (which, c) => {
      const before = prev[which] || {};
      if (!c) return before;
      const team = c.team || {};
      const id = String(c.id || team.id || before.id || "");
      const box = boxes[id] || boxes[String(team.id || "")] || null;
      const rows = recordRows(c);
      const raw = c.score;
      const score = raw == null || raw === "" ? (before.score != null ? before.score : "") : String(typeof raw === "object" ? (raw.displayValue ?? raw.value ?? "") : raw);
      return Object.assign({}, before, {
        id,
        abbr: team.abbreviation || (box && box.abbreviation) || before.abbr || "",
        name: team.displayName || team.name || (box && box.displayName) || before.name || "",
        short: shortOf(team, box, before),
        logo: logoUrl(team, box) || before.logo || "",
        color: team.color || (box && box.color) || before.color || "",
        record: pickRec(rows, ["total", "overall"]) || before.record || "",
        homeRecord: pickRec(rows, ["home"]) || before.homeRecord || "",
        awayRecord: pickRec(rows, ["road", "away"]) || before.awayRecord || "",
        form: formFromLastFive(sm, id) || before.form || "",
        score,
        winner: st.state === "post" ? !!c.winner : before.winner,
      });
    };
    return Object.assign({}, prev, {
      id: String(sm.header.id || prev.id || ""),
      date: comp.date || sm.header.date || prev.date,
      state: st.state || prev.state,
      statusDetail: st.shortDetail || st.detail || prev.statusDetail || "",
      completed: st.completed != null ? !!st.completed : !!prev.completed,
      venue: venue.fullName || prev.venue || "",
      city: (venue.address && venue.address.city) || prev.city || "",
      broadcasts: broadcastNames(comp, prev),
      neutral: comp.neutralSite != null ? !!comp.neutralSite : !!prev.neutral,
      away: cs.away ? side("away", cs.away) : (prev.away || {}),
      home: cs.home ? side("home", cs.home) : (prev.home || {}),
    });
  }

  function html(g, opt) {
    opt = opt || {};
    g = g || {};
    const kind = opt.kind || "";
    const A = g.away || {}, H = g.home || {};
    const held = !!opt.held;
    const mode = held ? "held" : g.state === "pre" ? "pre" : g.state === "post" ? "final" : "live";
    const parts = mode === "live" ? splitStatus(g.statusDetail) : null;
    const poss = mode === "live" ? possSide(g, kind) : null;
    const sit = g.live && g.live.situation;
    const rawDown = mode === "live" && kind === "football" ? downRaw(sit) : "";
    const down = rawDown ? splitDown(rawDown) : null;
    const otherSit = mode === "live" && kind !== "football" && sit && sit.text ? String(sit.text) : "";
    const play = mode === "live" && sit && sit.lastPlay ? String(sit.lastPlay) : "";
    const aNum = scoreNum(A), hNum = scoreNum(H);
    const aCls = mode === "live" || mode === "final" ? scoreCls(aNum, hNum) : "";
    const hCls = mode === "live" || mode === "final" ? scoreCls(hNum, aNum) : "";
    const s3 = (mode === "live" || mode === "final") && (digits(A) >= 3 || digits(H) >= 3);
    const fin = mode === "final" ? (opt.finalLabel ? opt.finalLabel(g) : (g.statusDetail || "Final")) : "";
    const heldText = mode === "held" ? (opt.heldText || g.statusDetail || "Postponed") : "";
    const when = mode === "pre" ? preWhen(g.date, opt.tz) : null;
    const logoOf = typeof opt.logo === "function" ? opt.logo : defaultLogo;
    const barCls = "bar " + (mode === "live" ? "live" : mode === "final" ? "final" : "pre") + (s3 ? " s3" : "");

    const oneSide = (which, t, cls) => {
      const pre = mode === "pre" || mode === "held";
      const showScore = mode === "live" || mode === "final";
      const ball = poss === which ? football("fb pos") : "";
      const cue = cls === "lead" ? `<span class="cue" aria-hidden="true"></span>` : "";
      const score = showScore ? `<div class="sw"><span class="s${cls ? " " + cls : ""}">${esc(scoreText(t))}</span>${cue}</div>` : "";
      const logo = logoOf(t) || "";
      const ab = `<span class="ab">${esc(t.abbr || "")}</span>`;
      const grp = pre && which === "home" ? `<div class="grp">${ab}${logo}</div>` : `<div class="grp">${logo}${ab}</div>`;
      const inner = !pre && which === "home" ? `${score}${ball}${grp}` : `${ball}${grp}${score}`;
      return `<div class="side ${which === "home" ? "r" : "l"}${pre ? " pre" : ""}">${inner}</div>`;
    };

    let mid;
    if (mode === "pre") {
      mid = `<div class="mid pre"><span class="pd">${esc(when.wd)}</span><span class="pt">${esc(when.time)}</span><span class="pz">${esc(opt.tzLabel || "ET")}</span></div>`;
    } else if (mode === "final" || mode === "held") {
      mid = `<div class="mid final"><span class="fin">${esc(String(mode === "held" ? heldText : fin).toUpperCase())}</span></div>`;
    } else {
      mid = `<div class="mid"><span class="lv"><span class="ld" aria-hidden="true"></span>LIVE</span>${clockHTML(parts)}</div>`;
    }

    const names = `<div class="tn"><div><div class="n">${teamName(A, opt.lg)}</div><div class="rec num">${esc(recLine(A, "away"))}</div>${dots(A.form)}</div><div class="r"><div class="n">${teamName(H, opt.lg)}</div><div class="rec num">${esc(recLine(H, "home"))}</div>${dots(H.form)}</div></div>`;

    let dn = "";
    if (down) {
      const icon = poss ? football("fb") : "";
      const spot = down.spot ? ` <b>${esc(down.spot)}</b>` : "";
      dn = `<div class="dn num" aria-hidden="true">${icon}${esc(down.main)}${spot}</div>`;
    } else if (otherSit) {
      dn = `<div class="dn num" aria-hidden="true">${esc(otherSit)}</div>`;
    }
    const playHTML = play ? `<div class="play" aria-hidden="true">${esc(play)}</div>` : "";
    const meta = metaHTML(g);
    const weather = opt.weather || "";
    const mrow = (meta || weather) ? `<div class="mrow">${meta ? `<div class="meta" aria-hidden="true">${meta}</div>` : `<div class="meta" aria-hidden="true"></div>`}${weather}</div>` : "";
    const under = (dn || playHTML || mrow) ? `<div class="under">${dn}${playHTML}${mrow}</div>` : "";
    const downSpoken = down ? `${down.main}${down.spot ? " " + down.spot : ""}` : "";
    const sum = summary(g, mode, kind, parts, downSpoken, poss, when || {}, fin, heldText);

    return `<div class="match sb2"><p class="sr-only">${esc(sum)}</p><div class="sb2-in"><div class="${barCls}" aria-hidden="true">${oneSide("away", A, aCls)}${mid}${oneSide("home", H, hCls)}</div>${names}${under}</div></div>`;
  }

  return { html, splitStatus, possSide, esc, fromSummary, formFromRecent };
});
