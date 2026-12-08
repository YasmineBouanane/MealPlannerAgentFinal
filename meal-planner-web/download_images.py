"""Download one photo per recipe from TheMealDB (free API) into static/images/.

Run once (needs internet):   python download_images.py
Run again with --force to re-download everything.
Fix one wrong photo with another search word:
    python download_images.py --one "Lentil Soup" "red lentil soup"
Check all photos at once:    python check_images.py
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


SOURCES = IMAGES / "sources.json"  # which TheMealDB dish each photo came from (used by check_images.py)


def save_source(recipe_name, matched):
    data = json.loads(SOURCES.read_text(encoding="utf-8")) if SOURCES.exists() else {}
    data[recipe_name] = matched
    SOURCES.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def download_one(recipe_name, query):
    """Re-download the photo of one recipe using a search word you choose."""
    recipes = json.loads((ROOT / "data" / "recipes.json").read_text(encoding="utf-8"))
    r = next((x for x in recipes if x["name"].lower() == recipe_name.lower()), None)
    if not r:
        print(f"Recipe '{recipe_name}' not found. Names: {[x['name'] for x in recipes]}")
        return
    url, matched = find_photo({**r, "photo_queries": [query]})
    if not url:
        print(f"No TheMealDB dish found for '{query}'. Try another word, or put your own photo in "
              f"static/images/{slug(r['name'])}.jpg")
        return
    urllib.request.urlretrieve(url, IMAGES / f"{slug(r['name'])}.jpg")
    save_source(r["name"], matched)
    print(f"✓ {r['name']} <- '{matched}'")


def main():
    force = "--force" in sys.argv
    IMAGES.mkdir(parents=True, exist_ok=True)
    if "--one" in sys.argv:
        i = sys.argv.index("--one")
        if len(sys.argv) < i + 3:
            print('Usage: python download_images.py --one "Recipe Name" "search word"')
            return
        return download_one(sys.argv[i + 1], sys.argv[i + 2])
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
            save_source(r["name"], matched)
            print(f"✓ {r['name']:<35} <- '{matched}'")
        except Exception as e:
            print(f"✗ {r['name']:<35} download failed ({e})")
    print("\nDone. Now run:  python check_images.py   to check every photo matches its dish.")


if __name__ == "__main__":
    main()
