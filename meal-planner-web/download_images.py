"""Download one photo per recipe from TheMealDB (free API) into static/images/.

Run once (needs internet):   python download_images.py
Run again with --force to re-download everything.
Want a better photo? Just drop your own file in static/images/<recipe-slug>.jpg
(the slug is printed below for each recipe).
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
IMAGES = ROOT / "static" / "images"
API = "https://www.themealdb.com/api/json/v1/1/"

sys.path.insert(0, str(ROOT))
from tools import slug  # noqa: E402


def get_json(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode())


def find_photo(recipe):
    for q in recipe.get("photo_queries", []) + [recipe["name"]]:
        try:
            meals = get_json(API + "search.php?s=" + urllib.parse.quote(q)).get("meals")
        except Exception:
            meals = None
        if meals:
            return meals[0]["strMealThumb"], meals[0]["strMeal"]
    # fallback: any meal whose main ingredient matches
    main = recipe["ingredients"][0]["item"].replace(" ", "_")
    try:
        meals = get_json(API + "filter.php?i=" + urllib.parse.quote(main)).get("meals")
        if meals:
            return meals[0]["strMealThumb"], meals[0]["strMeal"]
    except Exception:
        pass
    return None, None


def main():
    force = "--force" in sys.argv
    IMAGES.mkdir(parents=True, exist_ok=True)
    recipes = json.loads((ROOT / "data" / "recipes.json").read_text(encoding="utf-8"))
    for r in recipes:
        target = IMAGES / f"{slug(r['name'])}.jpg"
        if target.exists() and not force:
            print(f"✓ {r['name']:<35} already there")
            continue
        url, matched = find_photo(r)
        if not url:
            print(f"✗ {r['name']:<35} no photo found -> add static/images/{target.name} yourself")
            continue
        try:
            urllib.request.urlretrieve(url, target)
            print(f"✓ {r['name']:<35} <- '{matched}'")
        except Exception as e:
            print(f"✗ {r['name']:<35} download failed ({e})")
    print("\nDone. Photos that don't match well can be replaced by your own .jpg with the same name.")


if __name__ == "__main__":
    main()
