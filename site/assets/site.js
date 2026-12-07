/* LineSmart shared page script (loaded on the app and on the legal pages, before app.js).
 * - One-time 21+ notice: an accessible dialog, not a gate. The page content stays in the DOM (so it is
 *   readable by search engines and screen readers once dismissed). Dismissal is remembered in localStorage.
 * - Affiliate disclosure component, driven by SITE_CONFIG.affiliate.enabled (config.js).
 * - Cloudflare Web Analytics beacon, only on the production hostnames (SITE_CONFIG.analytics).
 * - Service worker registration (same worker/scope as the app). */
(function () {
  "use strict";
  const CFG = window.SITE_CONFIG || {};
  const AFF = CFG.affiliate || {};
  const AGE_KEY = "ls-age-ok";
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---------- affiliate disclosure (hidden unless affiliate links exist)
  const affOn = () => AFF.enabled === true && !!AFF.text;
  function affDisclosure(cls = "") {
    if (!affOn()) return "";
    return `<p class="aff-disc ${esc(cls)}" role="note"><span class="aff-tag">Ad</span> ${esc(AFF.text)} <a href="affiliate-disclosure.html">Affiliate disclosure</a></p>`;
  }
  function applyAffSlots(root = document) {
    root.querySelectorAll("[data-aff-disclosure]").forEach(el => {
      if (affOn()) { el.innerHTML = `<span class="aff-tag">Ad</span> ${esc(AFF.text)} <a href="affiliate-disclosure.html">Affiliate disclosure</a>`; el.hidden = false; }
      else { el.textContent = ""; el.hidden = true; }
    });
  }

  // ---------- 21+ notice
  // The markup is in the static HTML (site/index.html, copied onto generated pages) so it paints
  // before this script. An inline script beside that markup dismisses it on the first tap.
  // Reuse that node. Pages without it still get the same dialog injected once. Don't bind twice.
  const ageOk = () => { try { return !!localStorage.getItem(AGE_KEY); } catch (e) { return false; } };
  let sessionOk = false; // if storage is blocked, don't nag again in this page session
  const ageCall = () => (window.LSGeo ? window.LSGeo.rgCall() : `Call or text <a href="tel:18004262537">1-800-GAMBLER</a>. In Florida: <a href="tel:18337529947">1-833-PLAYWISE</a>.`);
  function ageNoticeHTML() {
    return `<div class="age-backdrop"></div>
      <div class="age-sheet" role="dialog" aria-modal="true" aria-labelledby="ageTitle" aria-describedby="ageDesc">
        <div class="age-badge" aria-hidden="true">21+</div>
        <h2 id="ageTitle">For adults 21 and over</h2>
        <div id="ageDesc">
          <p>${esc(CFG.name || "LineSmart")} shows sports betting odds and stats for people 21+ where sports betting is legal. We don't take bets. Odds are for reference only.</p>
          <p class="age-help">Gambling problem? <span data-rg-call>${ageCall()}</span></p>
        </div>
        <div class="age-actions">
          <button type="button" class="age-ok" id="ageOk">I'm 21 or older</button>
          <a class="age-more" href="responsible-gambling.html">Responsible gambling</a>
        </div>
        <p class="age-fine">If you're under 21, please leave this site.</p>
      </div>`;
  }
  function removeAgeNotice() {
    const el = document.getElementById("ageNotice");
    if (el) el.remove();
    const root = document.documentElement;
    root.classList.remove("age-open", "age-locked");
    if (ageOk() || sessionOk || window.__lsAgeDismissed) root.classList.add("age-dismissed");
    root.style.overflow = "";
    document.querySelectorAll("[inert]").forEach(n => n.removeAttribute("inert"));
  }
  function showAgeNotice() {
    if (ageOk() || sessionOk || window.__lsAgeDismissed) { removeAgeNotice(); return; }
    let wrap = document.getElementById("ageNotice");
    if (wrap && wrap.dataset.wired) return;
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "age-wrap";
      wrap.id = "ageNotice";
      wrap.innerHTML = ageNoticeHTML();
      document.body.appendChild(wrap);
    } else if (!wrap.querySelector(".age-sheet")) {
      wrap.innerHTML = ageNoticeHTML();
    }
    wrap.dataset.wired = "1";
    const prev = document.activeElement;
    const others = [...document.body.children].filter(el => el !== wrap);
    others.forEach(el => el.setAttribute("inert", ""));
    document.documentElement.classList.add("age-open");
    document.documentElement.classList.remove("age-dismissed");
    const sheet = wrap.querySelector(".age-sheet");
    const focusables = () => [...sheet.querySelectorAll("a[href],button")];
    const close = () => {
      try { localStorage.setItem(AGE_KEY, new Date().toISOString()); } catch (e) {}
      sessionOk = true;
      window.__lsAgeDismissed = true;
      others.forEach(el => el.removeAttribute("inert"));
      const root = document.documentElement;
      root.classList.remove("age-open", "age-locked");
      root.classList.add("age-dismissed");
      root.style.overflow = "";
      if (document.body) document.body.style.overflow = "";
      document.removeEventListener("keydown", onKey, true);
      if (wrap.isConnected) wrap.remove();
      if (prev && prev.focus && document.contains(prev)) prev.focus();
    };
    const onKey = e => {
      if (!wrap.isConnected) return;
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.key === "Tab") { // keep focus inside the dialog
        const f = focusables();
        if (!f.length) return;
        const i = f.indexOf(document.activeElement);
        if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
      }
    };
    document.addEventListener("keydown", onKey, true);
    const btn = wrap.querySelector("#ageOk");
    // Static HTML binds #ageOk before this file loads. A second click listener would
    // dismiss twice and can drop the gesture onto the page underneath.
    if (btn && btn.dataset.lsAge !== "1") btn.addEventListener("click", close);
    // following a link out of the notice also counts as having seen it
    sheet.querySelectorAll("a[href]").forEach(a => a.addEventListener("click", close));
    const backdrop = wrap.querySelector(".age-backdrop");
    if (backdrop && btn) backdrop.addEventListener("click", () => btn.focus());
    if (btn) btn.focus();
  }

  // ---------- Cloudflare Web Analytics (cookieless). Same as the official snippet
  // <script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{"token": "…"}'></script>
  // placed before </body>, but injected only when a token is set AND we're on a production host.
  const AN = CFG.analytics || {};
  const analyticsAllowed = () => !!AN.cfToken && (AN.hosts || []).includes(location.hostname);
  function loadAnalytics() {
    if (!analyticsAllowed() || document.querySelector("script[data-cf-beacon]")) return false;
    const s = document.createElement("script");
    s.type = "module";
    s.src = "https://static.cloudflareinsights.com/beacon.min.js";
    s.setAttribute("data-cf-beacon", JSON.stringify({ token: AN.cfToken }));
    document.body.appendChild(s);
    return true;
  }

  window.LineSmart = Object.assign(window.LineSmart || {}, { affDisclosure, applyAffSlots, showAgeNotice, AGE_KEY, analyticsAllowed });
  const init = () => {
    document.querySelectorAll("[data-brand]").forEach(e => (e.textContent = CFG.name || "LineSmart"));
    applyAffSlots();
    // weekly-email confirm/unsubscribe pages: the visitor already confirmed 21+ at signup, so don't cover the page
    if (!(document.body && document.body.dataset.newsPage)) showAgeNotice();
    loadAnalytics();
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();

  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    let reg = null;
    const showUpdateBanner = () => {
      if (document.getElementById("lsUpdate")) return;
      const b = document.createElement("button");
      b.type = "button";
      b.id = "lsUpdate";
      b.className = "ls-update";
      b.textContent = "Update ready - tap to refresh";
      b.addEventListener("click", () => location.reload());
      (document.body || document.documentElement).appendChild(b);
    };
    window.addEventListener("load", () => {
      const had = !!navigator.serviceWorker.controller;
      let once = false;
      navigator.serviceWorker.addEventListener("controllerchange", () => {
        if (!had || once) return;   // first install has nothing to replace; an update asks once
        once = true;
        showUpdateBanner();
      });
      navigator.serviceWorker.register("sw.js", { scope: "./", updateViaCache: "none" }).then(r => { reg = r; }).catch(e => console.warn("SW registration failed", e));
    });
    // iOS standalone resumes a frozen page without a new navigation, so the browser may not
    // check sw.js until the next full load. Ask when the app comes back to the foreground.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible") return;
      const ready = reg ? Promise.resolve(reg) : navigator.serviceWorker.getRegistration();
      ready.then(r => { if (r && r.update) return r.update(); }).catch(() => {});
    });
  }
  // More sheet on the phone bar. Stats, Search, Value and Account live here.
  // Closes on an outside tap or Esc. Focus starts on Stats and stays inside while it is open.
  const moreBtn = document.getElementById("bnavMore");
  const moreSheet = document.getElementById("moreSheet");
  if (moreBtn && moreSheet) {
    const panel = moreSheet.querySelector(".more-panel");
    const focusables = () => [...panel.querySelectorAll("a, button")];
    let last = null;
    const SHEET = new Set(["stats", "search", "value", "account"]);
    const mark = () => {
      const key = (location.hash.replace(/^#\/?/, "").split("/")[0] || "").split("?")[0];
      const on = SHEET.has(key);
      moreBtn.classList.toggle("on", on);
      panel.querySelectorAll("[data-more]").forEach(a => {
        const hit = a.dataset.more === key;
        a.classList.toggle("on", hit);
        if (hit) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      });
    };
    const open = () => {
      last = document.activeElement;
      moreSheet.hidden = false;
      moreBtn.setAttribute("aria-expanded", "true");
      const first = panel.querySelector("[data-more]") || focusables()[0];
      if (first) first.focus();
    };
    const close = () => {
      if (moreSheet.hidden) return;
      moreSheet.hidden = true;
      moreBtn.setAttribute("aria-expanded", "false");
      if (last && typeof last.focus === "function") last.focus();
    };
    moreBtn.addEventListener("click", () => { moreSheet.hidden ? open() : close(); });
    moreSheet.addEventListener("click", e => { if (e.target === moreSheet) close(); });
    panel.querySelectorAll("a").forEach(a => a.addEventListener("click", () => close()));
    const closer = document.getElementById("moreClose");
    if (closer) closer.addEventListener("click", () => close());
    const wide = window.matchMedia("(min-width:761px)");
    const onWide = () => { if (wide.matches) close(); };
    if (wide.addEventListener) wide.addEventListener("change", onWide);
    document.addEventListener("keydown", e => {
      if (moreSheet.hidden) return;
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.key !== "Tab") return;
      const list = focusables();
      if (!list.length) return;
      const i = list.indexOf(document.activeElement);
      if (e.shiftKey) {
        if (i <= 0) { e.preventDefault(); list[list.length - 1].focus(); }
      } else if (i < 0 || i === list.length - 1) {
        e.preventDefault(); list[0].focus();
      }
    });
    window.addEventListener("hashchange", () => setTimeout(mark, 0));
    mark();
  }

  // State links ship open for desktop. A phone starts them folded; the summary stays a 44px control.
  if (window.matchMedia("(max-width:760px)").matches) {
    document.querySelectorAll("details.ft-states").forEach(d => { d.open = false; });
  }
})();
