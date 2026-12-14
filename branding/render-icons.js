// Renders the app-icon rasters from the standard GL2 master (branding/icon-gl2-1024.png).
// The glass glow, reflection and sheen are in that PNG. icon.svg is a simple fallback
// (navy tile and the three bars, no glow) for browsers that prefer SVG.
// Maskable: the master is scaled to 340px and centred on #050b1c in a 512px tile,
// inside the safe zone. Apple-touch, 192, 512 and the favicons are the full tile.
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
from PIL import Image
from pathlib import Path
master = Image.open(${JSON.stringify(master)}).convert("RGB")
brand = Path(${JSON.stringify(brand)})
bg = (5, 11, 28)
def write(im, name):
    im.save(brand / name, optimize=True)
for s, name in ((16, "favicon-16.png"), (32, "favicon-32.png"), (192, "icon-192.png"), (512, "icon-512.png"), (180, "apple-touch-icon.png")):
    write(master.resize((s, s), Image.Resampling.LANCZOS), name)
mask = Image.new("RGB", (512, 512), bg)
inner = master.resize((340, 340), Image.Resampling.LANCZOS)
off = (512 - 340) // 2
mask.paste(inner, (off, off))
write(mask, "icon-maskable-512.png")
ico = [master.resize((s, s), Image.Resampling.LANCZOS) for s in (48, 32, 16)]
ico[0].save(${JSON.stringify(path.join(root, "site/favicon.ico"))}, sizes=[(48, 48), (32, 32), (16, 16)], append_images=ico[1:])
print("rendered GL2 icons")
`], { stdio: 'inherit' });
