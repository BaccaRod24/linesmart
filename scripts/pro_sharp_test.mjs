// Where the Pro Sharp bubble is allowed to appear. Slate cards get a slot only when the flag is sharp.
// No network, no Odds API, no Pro account.
// Usage: env -u ODDS_API_KEY node scripts/pro_sharp_test.mjs
import { createRequire } from "module";
import fs from "fs";

const require = createRequire(import.meta.url);
const F = require("../pro/pro-features.js");
const fails = [];
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} sharp: ${msg}`); if (!ok) fails.push(msg); };
const ui = fs.readFileSync("pro/pro-ui.js", "utf8");
const css = fs.readFileSync("pro/pro.css", "utf8");
const hist = fs.readFileSync("scripts/line_history.py", "utf8");

const slate = ui.slice(ui.indexOf("function slateSlot"), ui.indexOf("function watchApp"));
check(/function enhanceSlate/.test(slate) && /if \(slot\.show !== "sharp"\) return/.test(slate), "slate cards skip the slot when there is no sharp flag");
check(/sharpSlot\(/.test(slate), "the slot uses the shared sharp rule");
check(!/pro-sharp-empty/.test(slate) && /slot\.label/.test(slate), "a game with no flag is not given an empty bubble");
check(/className = "pro-sharp pro-frame"/.test(slate), "the bubble keeps the emerald sharp classes");
check(/data-pro-badge/.test(slate), "the slot is marked so a later paint does not add a second one");
check(/querySelector\("\.status"\)/.test(slate) && /status\.after\(s\)/.test(slate), "a sharp flag is inserted in the time row, after .status");
check(/pub\.hidden = true/.test(slate), "the public line-move chip hides when the sharp flag shows");

check(/a\.game \.game-top \.pro-sharp\{[^}]*position:static/.test(css), "the slot is a child of .game-top, position static");
check(!/margin-bottom:40px/.test(css), "no 40px margin under the header");
check(!/position:absolute;top:46px/.test(css), "the bubble is not pinned in the corner");
check(!/\.game-top:has\(\.pro-sharp\)\{flex-wrap:wrap/.test(css), "the header no longer wraps the bubble onto a random line");
check(/a\.game \.game-top \.pro-sharp\{[^}]*white-space:nowrap/.test(css), "the label stays one line");
check(/\.pro-sharp\{[^}]*-webkit-backdrop-filter:saturate\(170%\) blur\(12px\)/.test(css) || /pro-sharp,[\s\S]{0,500}-webkit-backdrop-filter:saturate\(170%\) blur\(12px\)/.test(css), "emerald glass blur still applies to the bubble");

check(/abs\(sp\["delta"\]\) >= 1\.5/.test(hist), "football and basketball spreads flag at 1.5 points");
check(/for k in \(3, 7\)/.test(hist), "NFL and NCAAF also flag a cross of 3 or 7");
check(/"football": 2, "basketball": 3/.test(hist), "totals flag at 2 points in football and 3 in basketball");
check(/BOOK_ORDER = \["draftkings", "hardrockbet", "fanduel"\]/.test(hist), "the note is the primary book, DraftKings then Hard Rock Bet then FanDuel");

const flagged = F.sharpSlot({ state: "pre", move: { notable: ["Spread moved 2 pts"], spread: { delta: 2 } }, odds: { homeSpread: -3 } }, "football", "nfl");
check(flagged.show === "sharp" && flagged.label === "Sharp" && flagged.why === "Spread moved 2 pts", "a pre-game note is the Sharp bubble");
const live = F.sharpSlot({ state: "in", move: { notable: ["Spread moved 2 pts"] } }, "football", "nfl");
check(live.show === "empty" && /have not started/.test(live.why) && /live/.test(live.why), "a live game explains that flags are only before the start");
const done = F.sharpSlot({ state: "post", odds: { homeSpread: -3 } }, "football", "nfl");
check(done.show === "empty" && /finished/.test(done.why), "a finished game explains that it is finished");
const canceled = F.sharpSlot({ state: "post", statusDetail: "Canceled", completed: false, odds: { homeSpread: -3 } }, "football", "mls");
check(canceled.show === "empty" && /Canceled/.test(canceled.why) && !/finished/.test(canceled.why), "a canceled game is not called finished");
const quiet = F.sharpSlot({ state: "pre", move: { spread: { delta: 0.5 }, notable: [] }, odds: { homeSpread: -3 } }, "football", "nfl");
check(quiet.show === "empty" && quiet.label === "No flag" && /1\.5 points/.test(quiet.why) && /cross of 3 or 7/.test(quiet.why) && /2 points/.test(quiet.why), "a small NFL move names the flag bars");
const hoops = F.sharpSlot({ state: "pre", odds: { total: 220 }, move: { total: { delta: 1 }, notable: [] } }, "basketball", "nba");
check(hoops.show === "empty" && /3 points/.test(hoops.why) && !/cross of 3 or 7/.test(hoops.why), "an NBA total names 3 points and does not mention football key numbers");
const blank = F.sharpSlot({ state: "pre" }, "hockey", "nhl");
check(blank.show === "empty" && /No line is stored/.test(blank.why), "a game with no line says there is nothing to flag");
const same = [flagged, live, quiet, blank].every(s => s.label === "Sharp" || s.label === "No flag");
check(same, "every slot uses one of the two labels");

const guide = F.proGuide();
const flat = [...guide.includes, ...guide.updates, ...guide.down].join(" ");
check(guide.includes.length >= 5 && /Hard Rock Bet, DraftKings, and FanDuel/.test(flat), "the guide names the three books the code reads");
check(/every 30 minutes/.test(flat) && /every 2 hours/.test(flat) && /36 hours/.test(flat), "the guide states the 30-minute refresh and the 2-hour props window");
check(/60, 90, 120, 180, 240, or 360/.test(flat), "the guide states the slowed game-line steps");
check(/18 hours/.test(flat) && /marks them delayed/.test(flat) && /marked closed/.test(flat), "the guide states last-good ESPN data and a closed book after the start");
check(/does not call the odds provider/.test(flat) && /25 active line alerts/.test(flat) && /5 a day/.test(flat), "the guide states no odds call, 25 active alerts, and the email cap");
check(!/stripe|checkout|payment provider/i.test(flat), "the guide does not invent a checkout");

check(!/class="ppv-line pro-prop"/.test(ui) && !/\.ppv-line\.pro-prop/.test(css), "price gaps, line moves, and prop edges no longer use the prop glow class");
check(/function playerGroups/.test(ui) && /class="ppv-player"/.test(ui) && /ppv-player-team/.test(ui), "hot props and the props panel group rows under a player header");
check((ui.match(/playerGroups\(/g) || []).length >= 6, "price gaps, line moves, and hot streaks group players on the screen and the panel");
function rowClass(marker) {
  const at = ui.indexOf(marker);
  const slice = at < 0 ? "" : ui.slice(at, at + 1600);
  const m = /<div class="(ppv-line[^"]*)"/.exec(slice);
  return m ? m[1] : "";
}
const hotScreenRow = rowClass('id="ppvHotStreaks"');
const hotPanelRow = rowClass(">Hot streaks</h3>");
const gapScreenRow = rowClass('id="ppvGaps"');
const moveScreenRow = rowClass('id="ppvMoves"');
const edgeScreenRow = rowClass("Props edges");
const gapPanelRow = rowClass(">Price gaps on the same line</h3>");
const movePanelRow = rowClass(">Prop line moves</h3>");
check(hotScreenRow === "ppv-line" && hotPanelRow === "ppv-line", "hot streak rows use the plain site row on the screen and the panel");
check(gapScreenRow === "ppv-line" && moveScreenRow === "ppv-line" && edgeScreenRow === "ppv-line", "price gaps, line moves, and prop edges use the plain site row on the screen");
check(gapPanelRow === "ppv-line" && movePanelRow === "ppv-line", "price gaps and line moves use the plain site row on the props panel");
const plainRow = css.slice(css.indexOf(".ppv-line{"), css.indexOf("}", css.indexOf(".ppv-line{")));
check(/border:1px solid var\(--line\)/.test(plainRow) && /box-shadow:var\(--inner\)/.test(plainRow), "plain rows use the site outline");
check(!/rgba\(16,\s*185,\s*129/.test(plainRow) && !/0 0 14px/.test(plainRow), "plain rows have no green box-shadow");
check(!/linear-gradient\(135deg,#d4ffe8/.test(plainRow) && !/#d4ffe8|#10b981|#5eead4/.test(plainRow) && !/::before/.test(plainRow), "plain rows have no emerald gradient edge");
check(!/0 0 14px -3px rgba\(16,185,129,\.55\)/.test(plainRow) && !/\.ppv-line\.pro-prop::before/.test(css), "the prop-row emerald glow and gradient edge are gone");
const bubbles = css.slice(css.indexOf(".pp-card .pp-b{"));
const bubbleBase = css.slice(css.indexOf(".pp-card .pp-b{"), css.indexOf(".pp-card .pp-b.pp-o"));
const miss = css.slice(css.indexOf(".pp-card .pp-b.pp-u{"), css.indexOf(".pp-card .pp-b.pp-p"));
const missDay = (css.split(':root[data-theme="daylight"] .pp-card .pp-b.pp-u{')[1] || "").split("}")[0];
check(/border:1px solid rgba\(16,185,129/.test(bubbleBase) && /box-shadow:none/.test(bubbleBase), "last-5 hits keep a 1px emerald edge and no glow");
check(!/inset:-1px/.test(bubbleBase) && !/inset 0 1px 0/.test(bubbleBase), "last-5 corners are not shifted by an outset ring or a top-only inset");
check(/\.pp-card \.pp-l5\{[^}]*padding:/.test(css), "the last-5 row stays padded");
check(!/\.pp-card \.pp-b::before/.test(css), "last-5 chips draw no halo");
check(/1px solid rgba\(251,113,133/.test(miss) && /box-shadow:none/.test(miss), "misses use a rose edge and no glow");
check(/rgba\(255,214,220,\.18\),rgba\(244,63,94,\.14\)/.test(miss), "miss centers are a light frosted rose, not a solid fill");
check(!/16,185,129|#10b981|#5eead4|#d4ffe8|#881337/.test(miss), "misses do not keep an emerald edge or a solid rose fill");
check(/rgba\(244,63,94/.test(missDay) && !/16,185,129/.test(missDay) && /box-shadow:none/.test(missDay), "daylight misses stay rose with no glow");
check(!/backdrop-filter:saturate\(160%\) blur\(4px\)/.test(bubbles), "last-5 bubbles have no frosted blur");
const cardAt = css.indexOf("\n.pp-card{");
const cardRule = css.slice(cardAt, css.indexOf("}", cardAt));
check(/var\(--glass-card\)/.test(cardRule) && /var\(--glass-edge\)/.test(cardRule) && /border:1px solid var\(--line\)/.test(cardRule) && /border-radius:var\(--r\)/.test(cardRule), "the big prop card uses the site glass and blue outline");
check(!/16,185,129|184,255,220|#10b981|#5eead4|#d4ffe8|0 0 14px|backdrop-filter/.test(cardRule), "the big prop card has no emerald tint, ring, or glow");
check(!/\.pp-card::before\{/.test(css), "the big prop card draws no gradient edge");
const playerBlock = css.slice(css.indexOf(".ppv-player{"), css.indexOf("}", css.indexOf(".ppv-player{")));
check(/border:1px solid var\(--line2\)/.test(playerBlock) && !/16,185,129|184,255,220|#10b981/.test(playerBlock), "the Pro player block outline stays the site line, not emerald");
check(/\.ppv-players\{[^}]*gap:18px/.test(css) && /\.ppv-player-h\{[^}]*border-bottom:1px solid var\(--line2\)/.test(css), "Pro player blocks keep a header divider and space between players");
check(!/#22c55e|#34d399/.test(css), "the Pro stylesheet stays off the win greens");
check(!/\.hc-prop/.test(css), "the free homepage hot-props strip is not restyled from Pro CSS");
const freeCss = fs.readFileSync("site/assets/styles.css", "utf8");
const freeProps = fs.readFileSync("site/assets/props.js", "utf8");
check(!/\.pro-prop|0 0 14px -3px rgba\(16,185,129/.test(freeCss), "the free stylesheet does not pick up the Pro glow");
const freeSep = freeCss.slice(freeCss.indexOf(".ps-prop-g .pp-players{"), freeCss.indexOf(".pp-player-rule[hidden]") + 40);
check(/pp-players/.test(freeProps) && /pp-player-rule/.test(freeProps) && /\.pp-player-rule\{border:0/.test(freeCss), "today's prop lines separate players with a header rule and a divider");
check(!/16,185,129|0 0 14px|backdrop-filter/.test(freeSep), "the free player divider has no Pro glow or edge");
check(/\.hc-prop \.pp-b\{width:32px/.test(freeCss) && /\.pp-o\{background:color-mix\(in srgb,var\(--win\)/.test(freeCss), "free hot-props bubbles and hit colors stay the site greens");

console.log(fails.length ? `\n${fails.length} FAILED` : "\nall passed");
process.exit(fails.length ? 1 : 0);
