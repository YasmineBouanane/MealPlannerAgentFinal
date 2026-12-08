"""B2 - Check that every recipe photo matches its dish.

Run:   python check_images.py
It creates image_check.html and opens it in your browser: one tile per recipe with
the photo, the recipe name and the TheMealDB dish the photo really shows.

For each wrong photo, either:
  - search another word:   python download_images.py --one "Lentil Soup" "red lentil soup"
  - or save your own photo as static/images/<file name shown on the tile>
Then run this script again.
"""
import html
import json
import webbrowser
from pathlib import Path

from tools import slug

ROOT = Path(__file__).parent
IMAGES = ROOT / "static" / "images"


def find_image(name):
    for ext in ("jpg", "jpeg", "png", "webp"):
        f = IMAGES / f"{slug(name)}.{ext}"
        if f.exists():
            return f
    return None


def main():
    recipes = json.loads((ROOT / "data" / "recipes.json").read_text(encoding="utf-8"))
    sources_file = IMAGES / "sources.json"
    sources = json.loads(sources_file.read_text(encoding="utf-8")) if sources_file.exists() else {}

    tiles, missing = [], 0
    for r in recipes:
        img = find_image(r["name"])
        source = sources.get(r["name"], "your own photo / unknown")
        if img:
            pic = f'<img src="static/images/{img.name}">'
            info = f'<div class="src">photo shows: <b>{html.escape(source)}</b></div>'
        else:
            missing += 1
            pic = f'<div class="none">{r.get("emoji", "🍽️")}<br>no photo</div>'
            info = '<div class="src bad">missing</div>'
        tiles.append(f"""
        <div class="tile">{pic}
          <div class="name">{html.escape(r['name'])}</div>{info}
          <div class="file">static/images/{slug(r['name'])}.jpg</div>
          <label><input type="checkbox"> looks right</label>
        </div>""")

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Photo check</title>
<style>
body {{ font-family: Segoe UI, sans-serif; background:#faf7f2; margin: 24px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:16px; }}
.tile {{ background:#fff; border-radius:12px; overflow:hidden; box-shadow:0 4px 14px #0001; padding-bottom:10px; }}
.tile img, .none {{ width:100%; aspect-ratio:4/3; object-fit:cover; display:block; }}
.none {{ display:grid; place-items:center; font-size:40px; background:#fde3cf; text-align:center; }}
.name {{ font-weight:700; padding:8px 10px 2px; }}
.src, .file, label {{ font-size:12.5px; padding:2px 10px; color:#7a6f66; display:block; }}
.bad {{ color:#b3261e; font-weight:700; }}
.file {{ font-family:Consolas, monospace; }}
</style></head><body>
<h1>Recipe photo check</h1>
<p>{len(recipes)} recipes · {len(recipes) - missing} photos · {missing} missing.
Fix a wrong one with <code>python download_images.py --one "Recipe Name" "other search word"</code>
or save your own photo under the file name shown.</p>
<div class="grid">{''.join(tiles)}</div></body></html>"""

    out = ROOT / "image_check.html"
    out.write_text(page, encoding="utf-8")
    print(f"{len(recipes) - missing}/{len(recipes)} photos found. Opening {out.name} ...")
    webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
