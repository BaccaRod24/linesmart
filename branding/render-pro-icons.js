// Renders the Pro home-screen rasters from branding/pro/icon_GL2_pro_1024.png.
// Same recipe as branding/render-icons.js: full-tile LANCZOS for 192, 512 and the
// apple-touch 180, and a 512 maskable icon with the master scaled to 340px,
// centred on #050b1c, inside the safe zone. The inner tile uses the same corner
// ratio as the standard icon (14/64) and a soft edge.
// Does not write the standard GL2 files. The supplied 180 stays in branding/pro/.
// Usage: node branding/render-pro-icons.js   (needs Pillow)
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const root = path.join(__dirname, '..');
const master = path.join(__dirname, 'pro/icon_GL2_pro_1024.png');
const out = path.join(root, 'site/assets/brand/pro');
if (!fs.existsSync(master)) {
  console.error('missing', master);
  process.exit(1);
}
fs.mkdirSync(out, { recursive: true });
execFileSync('python3', ['-c', `
from PIL import Image, ImageDraw, ImageFilter
from pathlib import Path
master = Image.open(${JSON.stringify(master)}).convert("RGB")
out = Path(${JSON.stringify(out)})
bg = (5, 11, 28)
def write(im, name):
    im.save(out / name, optimize=True)
for s, name in ((192, "icon-192.png"), (512, "icon-512.png"), (180, "apple-touch-icon.png")):
    write(master.resize((s, s), Image.Resampling.LANCZOS), name)
side, radius = 340, round(340 * 14 / 64)
ss = 4
alpha = Image.new("L", (side * ss, side * ss), 0)
ImageDraw.Draw(alpha).rounded_rectangle((ss, ss, side * ss - 1 - ss, side * ss - 1 - ss), radius=radius * ss, fill=255)
alpha = alpha.resize((side, side), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.15))
inner = master.resize((side, side), Image.Resampling.LANCZOS).convert("RGBA")
inner.putalpha(alpha)
mask = Image.new("RGBA", (512, 512), bg + (255,))
mask.paste(inner, ((512 - side) // 2, (512 - side) // 2), inner)
write(mask.convert("RGB"), "icon-maskable-512.png")
print("rendered Pro icons")
`], { stdio: 'inherit' });
