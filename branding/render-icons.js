// Renders the app-icon rasters from the standard GL2 master (branding/icon-gl2-1024.png).
// The glass glow, reflection and sheen are in that PNG. icon.svg is a simple fallback
// (navy tile and the three bars, no glow) for browsers that prefer SVG.
// Maskable: the master is scaled to 340px and centred on #050b1c in a 512px tile,
// inside the safe zone. The inner tile uses the same corner ratio as the icon
// (14/64) and a soft edge, so the glass rim is not a hard square. favicon-16 is
// a flat mark with thicker bars and no glass. Apple-touch, 192, 512, favicon-32
// and the larger ico sizes are the full tile.
// Does not render the Pro variant, and does not touch logo.svg or og-image.png.
// Usage: node branding/render-icons.js   (needs Pillow)
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const root = path.join(__dirname, '..');
const master = path.join(__dirname, 'icon-gl2-1024.png');
const brand = path.join(root, 'site/assets/brand');
if (!fs.existsSync(master)) {
  console.error('missing', master);
  process.exit(1);
}
execFileSync('python3', ['-c', `
from PIL import Image, ImageDraw, ImageFilter
from pathlib import Path
master = Image.open(${JSON.stringify(master)}).convert("RGB")
brand = Path(${JSON.stringify(brand)})
bg = (5, 11, 28)
def write(im, name):
    im.save(brand / name, optimize=True)
def favicon16():
    im = Image.new("RGB", (16, 16), bg)
    px = im.load()
    for y in range(16):
        t = y / 15
        col = (int(11 + (5 - 11) * t), int(26 + (11 - 26) * t), int(58 + (28 - 58) * t))
        for x in range(16):
            px[x, y] = col
    d = ImageDraw.Draw(im)
    d.rectangle((1, 4, 10, 7), fill=(61, 155, 255))
    d.rectangle((1, 9, 7, 12), fill=(34, 225, 255))
    d.rectangle((10, 2, 13, 13), fill=(232, 238, 255))
    return im
for s, name in ((32, "favicon-32.png"), (192, "icon-192.png"), (512, "icon-512.png"), (180, "apple-touch-icon.png")):
    write(master.resize((s, s), Image.Resampling.LANCZOS), name)
write(favicon16(), "favicon-16.png")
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
ico16 = favicon16()
ico = [master.resize((s, s), Image.Resampling.LANCZOS) for s in (48, 32)]
ico[0].save(${JSON.stringify(path.join(root, "site/favicon.ico"))}, sizes=[(48, 48), (32, 32), (16, 16)], append_images=[ico[1], ico16])
print("rendered GL2 icons")
`], { stdio: 'inherit' });
