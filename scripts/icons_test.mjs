// Icon set: one stroke (1.8) and three sizes (16 / 18 / 22), plus the GL2 app icon rasters. No Odds API.
import fs from "fs";
import crypto from "crypto";
const css = fs.readFileSync("site/assets/styles.css", "utf8");
const geo = fs.readFileSync("site/assets/geo.js", "utf8");
let fail = 0;
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"} icons: ${msg}`); if (!ok) fail++; };
function pngInfo(file) {
  const buf = fs.readFileSync(file);
  const sig = buf.subarray(0, 8).toString("hex");
  return { sig, w: buf.readUInt32BE(16), h: buf.readUInt32BE(20), color: buf[25], sha: crypto.createHash("sha256").update(buf).digest("hex") };
}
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

// Standard GL2 app icon (not the Pro variant). Rasters are the glass master; icon.svg is the simple fallback.
const GL2 = {
  "site/assets/brand/apple-touch-icon.png": { w: 180, h: 180, sha: "c9862225efc990e6dc582ffd14a04a9309f74a1b1082b3e20b448bbd426e0378" },
  "site/assets/brand/icon-192.png": { w: 192, h: 192, sha: "18c48eb6791835bdc28bacb357d1ce42ac36d7c005ccf66e18924ada5bf97ed0" },
  "site/assets/brand/icon-512.png": { w: 512, h: 512, sha: "24ae445ac592b6db094d3bb50926d971dcee83e40c0f75f63d347c522a2633b5" },
  "site/assets/brand/icon-maskable-512.png": { w: 512, h: 512, sha: "d1359df186e1d590327ad8c11549b4cbe68840daf39fefaa3d2fe57c0da258c6" },
  "site/assets/brand/favicon-16.png": { w: 16, h: 16, sha: "0638f6511c8b4f57de41608f1791fa052d45f614d654a53d6b12bfa49d4df195" },
  "site/assets/brand/favicon-32.png": { w: 32, h: 32, sha: "33503e227502e9e92a7fc403af5d2d8e6f5cc43558725bfcf40a53b0d39e2284" },
  "site/favicon.ico": { sha: "46ea8b0ec1648878857d0d1974abf9bd3821a52f35e659452b8f8dbf52a0e6e5" },
  "branding/icon-gl2-1024.png": { w: 1024, h: 1024, sha: "4bcf6e87a074da2dc5a4f1b94d5730875a8eb68a3b6030aaaecde165161be753" },
};
for (const [file, want] of Object.entries(GL2)) {
  const info = pngInfo(file.endsWith(".ico") ? file : file);
  if (file.endsWith(".ico")) {
    check(info.sha === want.sha, `${file} is the GL2 favicon`);
    continue;
  }
  check(info.sig === "89504e470d0a1a0a" && info.w === want.w && info.h === want.h && info.color === 2 && info.sha === want.sha, `${file} is ${want.w}x${want.h} GL2 RGB`);
}
const svg = fs.readFileSync("site/assets/brand/icon.svg", "utf8");
check(!/feGaussianBlur|<filter|pro/i.test(svg) && svg.includes("#3d9bff") && svg.includes("#22e1ff") && svg.includes("#e8eeff") && svg.includes("#050b1c"), "icon.svg is a simple GL2 fallback with no glass filter and no Pro mark");
const manifest = fs.readFileSync("site/manifest.webmanifest", "utf8");
check(manifest.includes("assets/brand/icon-192.png") && manifest.includes("assets/brand/icon-512.png") && manifest.includes("assets/brand/icon-maskable-512.png") && !/icon-gl2-pro|pro-icon|purpose": "pro/.test(manifest), "manifest still points at the three icon sizes and has no Pro icon");
const renderer = fs.readFileSync("branding/render-icons.js", "utf8");
check(renderer.includes("icon-gl2-1024.png") && renderer.includes("340") && !/icon_GL2_pro|add_pro_badge/.test(renderer), "renderer uses the standard GL2 master and the maskable safe-zone inset");
console.log(fail ? `\n${fail} failed` : "\nicons ok");
process.exit(fail ? 1 : 0);
