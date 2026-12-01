// Icon set: one stroke (1.8) and three sizes (16 / 18 / 22). No Odds API.
import fs from "fs";
const css = fs.readFileSync("site/assets/styles.css", "utf8");
const geo = fs.readFileSync("site/assets/geo.js", "utf8");
let fail = 0;
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} icons: ${msg}`); if (!ok) fail++; };
check(/--ic-sm:16px;--ic-md:18px;--ic-lg:22px/.test(css), "three icon size tokens");
check(/\.ic\{[^}]*stroke-width:1\.8/.test(css), ".ic stroke is 1.8");
check(/\.bnav a \.ic\{width:var\(--ic-md\);height:var\(--ic-md\)\}/.test(css), "bottom-bar icons are 18 inside the same bar");
check(/height:var\(--bnav-h\)/.test(css) && !/--bnav-h:\s*(?!54px|0px)/.test(css), "bar height token unchanged");
check(/\.of-go \.ic\{width:var\(--ic-sm\)/.test(css), "offer arrow is the small inline size");
check(!/↗/.test(geo) && geo.includes('href="#i-arrow"'), "offer cards use the i-arrow symbol");
check(!/stroke-width:2\.2|stroke-width:2\.4/.test(css), "header strokes 2.2 and 2.4 are gone");
check(/\.tool \.ic\{[^}]*width:var\(--ic-md\);height:var\(--ic-md\);padding:6px;box-sizing:content-box/.test(css), "tool tile is 18px glyph plus 6px padding");
const weather = fs.readFileSync("site/assets/weather.js", "utf8");
check(/snow:[\s\S]*stroke-width="2\.6"/.test(weather), "snow dots keep the heavier stroke so the caps stay visible");
console.log(fail ? `\n${fail} failed` : "\nicons ok");
process.exit(fail ? 1 : 0);
