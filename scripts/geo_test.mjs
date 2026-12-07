// State-aware offers: pure-logic tests for site/assets/geo-core.js + books-by-state.js (no network, no browser).
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const G = require("../site/assets/geo-core.js");
const DOC = require("../site/assets/books-by-state.js");
const fs = require("fs");
const RAW = JSON.parse(fs.readFileSync(new URL("../data/books-by-state.json", import.meta.url), "utf8"));
globalThis.window = {}; require("../site/assets/config.js");
const SHIPPED = window.SITE_CONFIG.offers;
// Legality checks below turn every book on. The shipped config (all off) is asserted later.
const OFFERS = {
  ...SHIPPED,
  enabled: true,
  books: Object.fromEntries(Object.entries(SHIPPED.books).map(([k, b]) => [k, { ...b, enabled: true }])),
};
let pass = 0, fail = 0;
const check = (ok, msg) => { if (ok) pass++; else { fail++; console.log("✗ " + msg); } };
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Pinned before the DraftKings card deadline so the state checks stay about legality, not the clock.
const SHOWN = Date.parse("2026-11-30T18:00:00-05:00");
const ev = (override, lookup, now = SHOWN) => G.evaluate(DOC, OFFERS, G.resolve(override, lookup), now);
const keys = e => e.offers.map(o => o.key);
check(JSON.stringify(DOC) === JSON.stringify(RAW), "books-by-state.js matches data/books-by-state.json");
check(G.helpline("FL").name === RAW.helplines.FL.name && G.helpline("NY").tel === RAW.helplines.NY.tel, "geo-core helplines come from the JSON");
check(Object.keys(G.HELPLINES).sort().join() === Object.keys(RAW.helplines).sort().join(), "HELPLINES is the JSON table");

// Florida: Hard Rock only, first and default; DraftKings/FanDuel/BetMGM hidden and labeled
const fl = ev(null, { country: "US", region: "FL" });
check(fl.status === "ok" && fl.state === "FL" && fl.source === "lookup", "FL lookup resolves to FL");
check(eq(keys(fl), ["hardrockbet"]), "FL: only a Hard Rock Bet offer");
check(!keys(fl).includes("draftkings") && !keys(fl).includes("fanduel") && !keys(fl).includes("betmgm"), "FL hides DraftKings, FanDuel and BetMGM offers");
check(fl.defaultBook === "hardrockbet" && fl.available[0] === "hardrockbet", "FL: Hard Rock Bet first and default");
check(G.naLabel(fl, "draftkings") === "Not available in FL" && G.naLabel(fl, "fanduel") === "Not available in FL" && G.naLabel(fl, "betmgm") === "Not available in FL" && G.naLabel(fl, "hardrockbet") === "", "FL: DK/FD/BetMGM labeled not available");
check(eq(G.sortBooks(fl, ["draftkings", "hardrockbet", "fanduel", "betmgm"]), ["hardrockbet", "draftkings", "fanduel", "betmgm"]), "FL: book columns sort Hard Rock first");
check(G.displayBook("Draft Kings") === "DraftKings" && G.displayBook("DraftKings") === "DraftKings", "Draft Kings displays as DraftKings");
check(G.displayBook("Hard Rock") === "Hard Rock Bet" && G.displayBook("Hard Rock Bet") === "Hard Rock Bet" && G.displayBook("FanDuel") === "FanDuel", "Hard Rock displays as Hard Rock Bet");
check(G.displayBook("ESPN (Draft Kings)") === "ESPN (DraftKings)" && G.displayBook("ESPN BET") === "ESPN BET", "source string and other books");
const legalCopy = "in Florida, Hard Rock Bet is the only legal online sportsbook. DraftKings and FanDuel prices are shown for comparison where they are legal.";
check(G.displayBook(legalCopy) === legalCopy, "Florida legal copy is not rewritten");

// New Jersey: all four
const nj = ev("NJ", null);
check(nj.status === "ok" && eq(keys(nj).sort(), ["betmgm", "draftkings", "fanduel", "hardrockbet"]), "NJ shows all four books (incl. BetMGM)");
const njMgm = nj.offers.find(o => o.key === "betmgm");
check(njMgm && njMgm.url === "https://sports.betmgm.com/" && njMgm.affiliate === false, "NJ: BetMGM links to its official site, not an affiliate link");
check(eq(keys(nj), ["hardrockbet", "draftkings", "fanduel", "betmgm"]), "NJ: offers follow config order, BetMGM last");
check(nj.unavailable.length === 0 && G.naLabel(nj, "draftkings") === "", "NJ: nothing labeled unavailable");

// non-legal states: no offers, neutral status
for (const st of ["TX", "CA", "GA", "UT", "WA", "MS", "WI"]) {
  const e = ev(st);
  check(e.status === "notlegal" && e.offers.length === 0 && e.available.length === 0, `${st}: not legal online -> no offers`);
}
// legal but none of our books
for (const st of ["DE", "RI", "NV"]) { const e = ev(st); check(e.status === "nobooks" && e.offers.length === 0, `${st}: legal online, none of our books -> no offers`); }
const nv = ev("NV");
check(nv.status === "nobooks" && !keys(nv).includes("betmgm") && !nv.available.includes("betmgm") && nv.uncertain, "NV: BetMGM hidden (our choice), no offers, flagged uncertain");
check(G.naLabel(nv, "betmgm") === "Not available in NV", "NV: BetMGM labeled not available");
// mixed states
check(eq(keys(ev("NY")).sort(), ["betmgm", "draftkings", "fanduel"]), "NY: DraftKings + FanDuel + BetMGM, no Hard Rock");
check(eq(keys(ev("NH")), ["draftkings"]) && eq(keys(ev("OR")), ["draftkings"]), "NH/OR: DraftKings only");
check(eq(keys(ev("ME")), ["draftkings"]), "ME: DraftKings, not FanDuel");
// BetMGM: shown only where it runs a legal online sportsbook; never FL; hidden elsewhere
for (const st of ["AZ", "CO", "DC", "IL", "IN", "IA", "KS", "KY", "LA", "MD", "MA", "MI", "MO", "NJ", "NY", "NC", "OH", "PA", "TN", "VA", "WV", "WY", "PR"])
  check(keys(ev(st)).includes("betmgm"), `${st}: BetMGM shown`);
for (const st of ["FL", "NV", "CT", "VT", "ME", "NH", "OR", "AR", "DE", "RI", "MS", "TX", "CA"]) {
  const e = ev(st);
  check(!keys(e).includes("betmgm") && !e.available.includes("betmgm"), `${st}: BetMGM hidden`);
}
check(G.naLabel(ev("CT"), "betmgm") === "Not available in CT" && G.naLabel(ev("NJ"), "betmgm") === "", "BetMGM N/A label in CT, none in NJ");
check(!DOC.states.FL.books.includes("betmgm") && ev(null, { country: "US", region: "FL" }).offers.every(o => o.key !== "betmgm"), "BetMGM never in Florida (data + lookup)");

// unknown / non-US: no offers until a state is picked
check(ev(null, null).status === "unknown" && ev(null, null).offers.length === 0, "no lookup -> unknown, no offers");
check(ev(null, { country: "US", region: null }).status === "unknown", "US without region -> unknown");
const ca = ev(null, { country: "CA", region: "ON" });
check(ca.status === "nonus" && ca.offers.length === 0 && G.naLabel(ca, "draftkings") === "", "Canada -> nonus, no offers, no labels");
check(ev(G.OUTSIDE, { country: "US", region: "NJ" }).status === "nonus", "picker 'Outside the US' overrides a US lookup");

// manual override beats the lookup
const ov = ev("NJ", { country: "US", region: "FL" });
check(ov.state === "NJ" && ov.source === "override" && keys(ov).length === 4, "override NJ beats FL lookup");
const ov2 = ev("FL", { country: "US", region: "NJ" });
check(ov2.state === "FL" && eq(keys(ov2), ["hardrockbet"]), "override FL beats NJ lookup");
check(ev("TX", { country: "US", region: "NJ" }).offers.length === 0, "override to a non-legal state hides offers");
check(ev("", { country: "US", region: "NJ" }).state === "NJ", "empty override = automatic (uses lookup)");

// lookup parsing (ipdata.info shape) and junk
check(eq(G.parseLookup({ country_code: "US", region_code: "FL", ip: "x" }), { country: "US", region: "FL" }), "parse ipdata.info response");
check(eq(G.parseLookup({ country_code: "us", region_code: "US-nj" }), { country: "US", region: "NJ" }), "parse lowercase / ISO-3166-2 region");
check(G.parseLookup({}) === null && G.parseLookup(null) === null && G.parseLookup("x") === null, "junk responses -> null");

// config / data invariants
check(G.evaluate(DOC, { ...OFFERS, enabled: false }, G.resolve("NJ")).offers.length === 0, "offers.enabled=false -> no offers");
const aff = G.evaluate(DOC, { ...OFFERS, books: { ...OFFERS.books, hardrockbet: { ...OFFERS.books.hardrockbet, affiliateUrl: "https://example.com/aff" } } }, G.resolve("FL"));
check(aff.offers[0].affiliate === true && aff.offers[0].url === "https://example.com/aff", "affiliateUrl, when set, is used and flagged");
check(G.evaluate(DOC, { ...OFFERS, books: { ...OFFERS.books, hardrockbet: { enabled: true, name: "x", officialUrl: "http://insecure" } } }, G.resolve("FL")).offers.length === 0, "non-https offer URL is dropped");
const bad = Object.entries(DOC.states).filter(([, s]) => !s.onlineLegal && s.books.length);
check(bad.length === 0, "no books listed in a state without legal online betting");
check(Object.keys(DOC.states).length === 52 && DOC.asOf && DOC.sources.hardrockbet.length && DOC.sources.draftkings.length && DOC.sources.fanduel.length && DOC.sources.betmgm.length, "data file: 50 states + DC + PR, dated, sourced");
check(eq(DOC.states.FL.books, ["hardrockbet"]), "data: Florida = Hard Rock Bet only");
const DK_OFFER = "Bet $5, get $150 in bonus bets";
const HR_OFFER = "Bet $5, get up to $500 in No Sweat Bets";
const FD_OFFER = "Bet $5, get $200 in bonus bets";
const FD_DETAIL = "$20 a day for 10 days. Each $20 expires 24 hours after it's credited. New users. Ends Dec 31.";
const cfgText = JSON.stringify(OFFERS);
check(OFFERS.books.draftkings.offer === DK_OFFER && OFFERS.books.draftkings.detail === "Paid out over 14 days. Ends Jan 10, 2027." && OFFERS.books.draftkings.endsAt === "2027-01-10T23:59:00-05:00", "DraftKings card: $150 in bonus bets, paid over 14 days, ends Jan 10, 2027 11:59 PM ET");
check(OFFERS.books.fanduel.offer === FD_OFFER && OFFERS.books.fanduel.detail === FD_DETAIL && OFFERS.books.fanduel.endsAt === "2026-12-31T23:59:00-05:00", "FanDuel card: $200 in bonus bets, $20 a day for 10 days, ends Dec 31, 2026 11:59 PM ET");
check(OFFERS.books.hardrockbet.offer === HR_OFFER && OFFERS.books.hardrockbet.detail === "New users. Through December 31." && !OFFERS.books.hardrockbet.endsAt, "Hard Rock card: $500 No Sweat line, new users through December 31");
check(!/free bets?/i.test(cfgText) && !/\bguaranteed\b/i.test(cfgText) && !/League Pass/.test(cfgText), "offers config: no free bet, no guaranteed, no League Pass");
check(!cfgText.split(DK_OFFER).join("").split(HR_OFFER).join("").split(FD_OFFER).join("").split(FD_DETAIL).join("").match(/\$\d|bonus|promo/i), "the three approved lines are the only bonus claims in the offers config");
check(OFFERS.books.betmgm && OFFERS.books.betmgm.affiliateUrl === "" && OFFERS.books.betmgm.officialUrl === "https://sports.betmgm.com/", "BetMGM config: official URL, no affiliate link");
check(eq(G.BOOK_KEYS, ["hardrockbet", "draftkings", "fanduel", "betmgm"]), "BOOK_KEYS include BetMGM");

// state helplines: Florida -> 1-833-PLAYWISE; verified states -> their line; everyone else (incl. Michigan) -> 1-800-GAMBLER
check(G.helpline("FL").name === "1-833-PLAYWISE" && G.helpline("FL").tel === "18337529947" && G.helpline("FL").local, "helpline: Florida = 1-833-PLAYWISE");
check(G.helpline("NY").tel === "18778467369" && G.helpline("AZ").tel === "18006398783" && G.helpline("IN").tel === "18009948448" && G.helpline("IA").tel === "18002387633", "helpline: NY/AZ/IN/IA state lines");
check(["NJ", "MI", "NV", "CA", null, "", "XX"].every(c => G.helpline(c).name === "1-800-GAMBLER" && !G.helpline(c).local), "helpline: other states / unknown -> 1-800-GAMBLER");
check(G.helpline("fl").name === "1-833-PLAYWISE", "helpline: case-insensitive");
// Nevada hides BetMGM
check(!ev("NV").offers.some(o => o.key === "betmgm"), "Nevada: no BetMGM offer");
check(eq(keys(ev("FL")), ["hardrockbet"]), "Florida: Hard Rock Bet offer only");

// Card endsAt. Hidden at and after the instant. A bad date stays hidden.
const beforeFd = Date.parse("2026-12-31T23:58:00-05:00");
const atFd = Date.parse("2026-12-31T23:59:00-05:00");
const beforeDk = Date.parse("2027-01-10T23:58:00-05:00");
const atDk = Date.parse("2027-01-10T23:59:00-05:00");
const later = Date.parse("2030-01-01T00:00:00-05:00");
check(keys(ev("PA", null, beforeFd)).includes("draftkings") && keys(ev("PA", null, beforeFd)).includes("fanduel"), "PA before Dec 31, 2026 11:59 PM ET: DraftKings and FanDuel cards show");
check(!keys(ev("PA", null, atFd)).includes("fanduel") && keys(ev("PA", null, atFd)).includes("draftkings"), "FanDuel card hides at 2026-12-31 11:59 PM ET; DraftKings stays");
check(ev("PA", null, atFd).available.includes("fanduel"), "FanDuel stays a legal PA book after its card ends");
check(keys(ev("PA", null, beforeDk)).includes("draftkings") && !keys(ev("PA", null, beforeDk)).includes("fanduel"), "PA before Jan 10, 2027: DraftKings card still shows and FanDuel has already ended");
check(!keys(ev("PA", null, atDk)).includes("draftkings") && !keys(ev("PA", null, atDk)).includes("fanduel") && !keys(ev("PA", null, later)).includes("fanduel"), "DraftKings card hides at 2027-01-10 11:59 PM ET; FanDuel stays hidden");
check(ev("PA", null, atDk).available.includes("draftkings"), "DraftKings stays a legal PA book after its card ends");
const badDk = G.evaluate(DOC, { ...OFFERS, books: { ...OFFERS.books, draftkings: { ...OFFERS.books.draftkings, endsAt: "not-a-date" } } }, G.resolve("PA"), beforeDk);
check(!keys(badDk).includes("draftkings") && badDk.available.includes("draftkings"), "a bad DraftKings endsAt hides the card and leaves the book legal");
check(!keys(ev("FL", null, beforeFd)).includes("fanduel") && eq(keys(ev("FL", null, beforeFd)), ["hardrockbet"]), "FL hides FanDuel during the promo window");
check(!keys(ev("FL", null, beforeDk)).includes("draftkings") && !keys(ev("FL", null, later)).includes("fanduel") && eq(keys(ev("FL", null, later)), ["hardrockbet"]), "FL: Hard Rock card only, before and after the DraftKings deadline");
const dk = ev("PA").offers.find(o => o.key === "draftkings");
const fd = ev("PA", null, beforeFd).offers.find(o => o.key === "fanduel");
const hr = ev("FL").offers.find(o => o.key === "hardrockbet");
check(dk && dk.offer === DK_OFFER && dk.detail === "Paid out over 14 days. Ends Jan 10, 2027.", "PA DraftKings card carries the $150 line and the 14-day detail");
check(fd && fd.offer === FD_OFFER && fd.detail === FD_DETAIL, "PA FanDuel card carries the $200 line and the 10-day detail");
check(hr && hr.offer === HR_OFFER && hr.detail === "New users. Through December 31.", "FL Hard Rock card carries the $500 No Sweat line");

// Shipped config: every card off. Turning one book on is the two flags; the offer text stays.
check(SHIPPED.enabled === false && ["hardrockbet", "draftkings", "fanduel", "betmgm"].every(k => SHIPPED.books[k] && SHIPPED.books[k].enabled === false), "shipped config: master switch and every book are off");
check(SHIPPED.books.fanduel.offer === FD_OFFER && SHIPPED.books.hardrockbet.offer === HR_OFFER && SHIPPED.books.draftkings.offer === DK_OFFER, "shipped config keeps the FanDuel, Hard Rock and DraftKings lines");
const shipped = st => G.evaluate(DOC, SHIPPED, G.resolve(st), SHOWN);
check(shipped("NJ").offers.length === 0 && shipped("PA").offers.length === 0 && shipped("FL").offers.length === 0, "shipped config: NJ, PA and FL show no cards");
check(shipped("FL").status === "ok" && shipped("FL").available.join() === "hardrockbet" && shipped("FL").unavailable.includes("draftkings") && shipped("FL").unavailable.includes("fanduel"), "shipped config: Florida odds availability is still Hard Rock Bet only");
function onlyBook(key) {
  return { ...SHIPPED, enabled: true, books: { ...SHIPPED.books, [key]: { ...SHIPPED.books[key], enabled: true } } };
}
const only = (key, st, now = SHOWN) => G.evaluate(DOC, onlyBook(key), G.resolve(st), now);
check(eq(keys(only("hardrockbet", "FL")), ["hardrockbet"]) && eq(keys(only("hardrockbet", "NJ")), ["hardrockbet"]), "switch: Hard Rock on shows only that card in FL and NJ");
check(only("hardrockbet", "PA").offers.length === 0 && only("hardrockbet", "NY").offers.length === 0 && only("hardrockbet", "TX").offers.length === 0, "switch: Hard Rock card stays off in PA, NY and TX");
check(eq(keys(only("fanduel", "PA")), ["fanduel"]) && only("fanduel", "PA").offers[0].offer === FD_OFFER, "switch: FanDuel on shows only that card in PA, with the saved line");
check(only("fanduel", "FL").offers.length === 0 && only("fanduel", "FL").available.join() === "hardrockbet", "switch: FanDuel card stays off in FL; Hard Rock remains the only odds book");
check(only("fanduel", "PA", atFd).offers.length === 0, "switched-on FanDuel card still ends at its deadline");
check(G.evaluate(DOC, { ...onlyBook("hardrockbet"), enabled: false }, G.resolve("FL"), SHOWN).offers.length === 0, "global enabled false hides a book whose own flag is true");
const hrOff = { ...OFFERS, books: { ...OFFERS.books, hardrockbet: { ...OFFERS.books.hardrockbet, enabled: false } } };
check(!keys(G.evaluate(DOC, hrOff, G.resolve("NJ"), SHOWN)).includes("hardrockbet") && G.evaluate(DOC, hrOff, G.resolve("FL"), SHOWN).offers.length === 0, "per-book enabled false hides that card, including the only legal book in FL");

console.log(`${fail ? "FAIL" : "PASS"} geo: ${pass}/${pass + fail}`);
process.exit(fail ? 1 : 0);
