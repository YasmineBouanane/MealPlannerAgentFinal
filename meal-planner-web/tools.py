"""Tools the agent can call. Each returns a JSON string and never raises (robust demo)."""
import json
import re
from pathlib import Path

import memory

DATA = Path(__file__).parent / "data"
IMAGES = Path(__file__).parent / "static" / "images"
PANTRY_STAPLES = {"salt", "pepper", "oil", "olive oil", "water"}
ALIASES = {"egg": "eggs", "tomatoes": "tomato", "potatoes": "potato", "onions": "onion", "carrots": "carrot",
           "bananas": "banana", "lemons": "lemon", "chicken": "chicken breast", "tuna": "canned tuna",
           "beans": "black beans", "yoghurt": "greek yogurt", "yogurt": "greek yogurt", "lentil": "lentils",
           "chickpea": "chickpeas", "peppers": "bell pepper", "pepper": "bell pepper", "noodles": "pasta"}


# ---------- helpers ----------
def _norm(name):
    n = str(name).strip().lower()
    return ALIASES.get(n, n)


def _split(text):
    if text is None:
        return []
    items = text if isinstance(text, list) else re.split(r",|;| and ", str(text))
    return [_norm(i) for i in items if str(i).strip() and str(i).strip().lower() not in ("none", "null", "nothing")]


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _out(obj):
    return json.dumps(obj, ensure_ascii=False)


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def recipes():
    return memory.load(DATA / "recipes.json")


def find_recipe(name):
    key = str(name).strip().lower()
    all_r = recipes()
    for r in all_r:
        if r["name"].lower() == key:
            return r
    for r in all_r:
        if key in r["name"].lower() or r["name"].lower() in key:
            return r
    return None


def inventory():
    return memory.load(memory.INVENTORY_FILE)


def image_url(r):
    for ext in ("jpg", "jpeg", "png", "webp"):
        if (IMAGES / f"{slug(r['name'])}.{ext}").exists():
            return f"/static/images/{slug(r['name'])}.{ext}"
    return None


def blocked_by_profile(r):
    """Safety net: True if the recipe contains an allergen or disliked food from memory."""
    p = memory.get_profile()
    blocked = set(_split(p.get("allergies", []))) | set(_split(p.get("dislikes", [])))
    items = {_norm(i["item"]) for i in r["ingredients"]}
    return bool(blocked & (set(r["allergens"]) | items))


def card(r, have=None):
    """Data the UI needs to draw one meal card / detail view."""
    have = set(have or []) | set(inventory().keys())
    ings = []
    for i in r["ingredients"]:
        key = _norm(i["item"])
        ings.append({**i, "have": key in have or key in PANTRY_STAPLES})
    return {"name": r["name"], "slug": slug(r["name"]), "emoji": r.get("emoji", "🍽️"),
            "image": image_url(r), "calories": r["calories"], "protein_g": r["protein_g"],
            "time_min": r.get("time_min"), "tags": r["tags"], "allergens": r["allergens"],
            "ingredients": ings, "missing": [i["item"] for i in ings if not i["have"]], "steps": r["steps"]}


# ---------- TOOLS ----------
def check_inventory(ingredient="all"):
    inv = inventory()
    if not ingredient or str(ingredient).lower() in ("all", "everything"):
        return _out({"inventory": inv})
    key = _norm(ingredient)
    return _out({key: inv.get(key, "not in kitchen")})


def update_inventory(ingredient, quantity, unit="pcs", action="add"):
    inv, key, qty = inventory(), _norm(ingredient), _num(quantity)
    if qty is None:
        return _out({"error": f"quantity '{quantity}' is not a number"})
    if str(action).lower() == "remove":
        if key not in inv:
            return _out({"error": f"{key} is not in the kitchen"})
        inv[key]["qty"] = max(0, inv[key]["qty"] - qty)
        if inv[key]["qty"] == 0:
            del inv[key]
    else:
        inv.setdefault(key, {"qty": 0, "unit": unit or "pcs"})
        inv[key]["qty"] += qty
    memory.save(memory.INVENTORY_FILE, inv)
    return _out({"ok": True, "inventory": inv})


def find_recipes(ingredients="", goal="", max_calories=None, allergies="", diet="", limit=8):
    profile = memory.get_profile()
    have = set(_split(ingredients)) | set(inventory().keys())
    mentioned = set(_split(ingredients))
    blocked = set(_split(allergies)) | set(_split(profile.get("allergies", []))) | set(_split(profile.get("dislikes", [])))
    diet = str(diet or profile.get("diet") or "").strip().lower()
    diet = "" if diet in ("none", "null", "any", "no") else diet
    goal = str(goal or profile.get("goal") or "maintain").lower()
    max_cal = _num(max_calories)
    if not max_cal and profile.get("daily_calorie_target"):
        max_cal = profile["daily_calorie_target"] * 0.4  # one meal ~ 40% of the day max
    if not max_cal and "lose" in goal:
        max_cal = 550  # light meals for weight loss
    limit = int(_num(limit, 8) or 8)

    out = []
    for r in recipes():
        items = [_norm(i["item"]) for i in r["ingredients"] if _norm(i["item"]) not in PANTRY_STAPLES]
        if blocked & (set(r["allergens"]) | set(items)):
            continue
        if diet and diet not in r["tags"]:
            continue
        if max_cal and r["calories"] > max_cal:
            continue
        uses = len([i for i in items if i in mentioned])  # bonus: uses what the user named
        avail = [i for i in items if i in have]
        out.append({"name": r["name"], "calories": r["calories"], "protein_g": r["protein_g"],
                    "match_pct": round(100 * len(avail) / len(items)), "uses_your_ingredients": uses,
                    "missing": [i for i in items if i not in have]})

    if "lose" in goal:
        out.sort(key=lambda x: (-x["uses_your_ingredients"], -x["match_pct"], x["calories"]))
    elif "gain" in goal or "muscle" in goal:
        out.sort(key=lambda x: (-x["uses_your_ingredients"], -x["match_pct"], -x["protein_g"]))
    else:
        out.sort(key=lambda x: (-x["uses_your_ingredients"], -x["match_pct"]))
    if not out:
        return _out({"recipes": [], "message": "No recipe matches. Try relaxing max_calories or diet."})
    return _out({"goal": goal, "recipes": out[:limit]})


def get_recipe(name):
    r = find_recipe(name)
    return _out(r) if r else _out({"error": f"recipe '{name}' not found"})


def calculate_calories(recipes_list, servings=1):
    servings = _num(servings, 1) or 1
    found, unknown, cal, prot = [], [], 0, 0
    for n in [x.strip() for x in str(recipes_list).split(",") if x.strip()]:
        r = find_recipe(n)
        if not r:
            unknown.append(n)
            continue
        found.append({"name": r["name"], "calories": round(r["calories"] * servings)})
        cal += r["calories"] * servings
        prot += r["protein_g"] * servings
    return _out({"meals": found, "total_calories": round(cal), "total_protein_g": round(prot),
                 "average_per_meal": round(cal / len(found)) if found else 0, "unknown_recipes": unknown})


def calculate_calorie_target(weight_kg, height_cm, age, sex="female", activity="moderate", goal="maintain"):
    w, h, a = _num(weight_kg), _num(height_cm), _num(age)
    if None in (w, h, a):
        return _out({"error": "weight_kg, height_cm and age must be numbers"})
    bmr = 10 * w + 6.25 * h - 5 * a + (5 if str(sex).lower().startswith("m") else -161)
    factor = {"low": 1.2, "light": 1.375, "moderate": 1.55, "high": 1.725, "very high": 1.9}.get(str(activity).lower(), 1.55)
    tdee = bmr * factor
    g = str(goal).lower()
    target = max(1200, tdee - 500 if "lose" in g else tdee + 400 if "gain" in g else tdee)
    return _out({"bmr": round(bmr), "maintenance": round(tdee), "daily_target": round(target),
                 "suggested_dinner_budget": round(target * 0.35)})


def build_shopping_list(recipes_list, servings=1):
    servings = _num(servings, 1) or 1
    inv, needed, unknown = inventory(), {}, []
    for n in [x.strip() for x in str(recipes_list).split(",") if x.strip()]:
        r = find_recipe(n)
        if not r:
            unknown.append(n)
            continue
        for ing in r["ingredients"]:
            key = _norm(ing["item"])
            if key in PANTRY_STAPLES:
                continue
            needed.setdefault(key, {"qty": 0, "unit": ing["unit"]})
            needed[key]["qty"] += ing["qty"] * servings
    to_buy = [{"item": k, "buy": round(v["qty"] - inv.get(k, {}).get("qty", 0), 1), "unit": v["unit"]}
              for k, v in needed.items() if inv.get(k, {}).get("qty", 0) < v["qty"]]
    return _out({"shopping_list": to_buy, "unknown_recipes": unknown})


def get_user_profile():
    return _out({"profile": memory.get_profile(), "history": memory.get_history()})


def update_user_profile(field, value, action="set"):
    return _out(memory.update_profile(field, value, action))


def show_meal_options(recipes_list, pick=3):
    """Displays meal cards in the app. The agent module turns this into UI data."""
    shown = [r["name"] for r in (find_recipe(n) for n in str(recipes_list).split(",")) if r and not blocked_by_profile(r)]
    if not shown:
        return _out({"error": "none of these recipes exist (or they conflict with allergies). Call find_recipes first."})
    return _out({"ok": True, "shown_to_user": shown, "user_will_pick": int(_num(pick, 3) or 3)})


# ---------- registry ----------
def _schema(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


S, N = {"type": "string"}, {"type": "number"}
GOAL = {"type": "string", "enum": ["lose weight", "gain weight", "maintain"]}

TOOLS = {
    "check_inventory": check_inventory, "update_inventory": update_inventory, "find_recipes": find_recipes,
    "get_recipe": get_recipe, "calculate_calories": calculate_calories,
    "calculate_calorie_target": calculate_calorie_target, "build_shopping_list": build_shopping_list,
    "get_user_profile": get_user_profile, "update_user_profile": update_user_profile,
    "show_meal_options": show_meal_options,
}

TOOL_SCHEMAS = [
    _schema("find_recipes", "Search the recipe database. Ranks recipes by the ingredients the user has and filters by goal, calories, allergies and diet. Profile allergies/diet are applied automatically.",
            {"ingredients": {**S, "description": "comma-separated ingredients the user says they have"},
             "goal": GOAL, "max_calories": {**N, "description": "max kcal per serving"},
             "allergies": {**S, "description": "comma-separated allergens to avoid"},
             "diet": {**S, "description": "vegetarian, vegan, low-carb, high-protein or empty"}}, []),
    _schema("show_meal_options", "Show meal cards with pictures in the app so the user can pick. Call this after find_recipes with 6 recipe names (about twice the number of meals asked).",
            {"recipes_list": {**S, "description": "comma-separated exact recipe names from find_recipes"},
             "pick": {**N, "description": "how many meals the user should pick (e.g. 3 for '3 dinners')"}},
            ["recipes_list", "pick"]),
    _schema("update_user_profile", "Save or change something about the user in long-term memory (goal, allergies, diet, dislikes, likes, calorie target, name). Use action 'remove' when something is no longer true.",
            {"field": {**S, "enum": list(memory.PROFILE_FIELDS)}, "value": S,
             "action": {**S, "enum": ["set", "add", "remove"]}}, ["field", "value"]),
    _schema("get_user_profile", "Read the saved profile and the history of past requests and chosen meals.", {}, []),
    _schema("check_inventory", "See what is in the kitchen ('all' or one ingredient).", {"ingredient": S}, []),
    _schema("update_inventory", "Add or remove an ingredient from the kitchen.",
            {"ingredient": S, "quantity": N, "unit": S, "action": {**S, "enum": ["add", "remove"]}}, ["ingredient", "quantity"]),
    _schema("get_recipe", "Ingredients and steps of one recipe.", {"name": S}, ["name"]),
    _schema("calculate_calories", "Total calories and protein for a list of recipes.",
            {"recipes_list": {**S, "description": "comma-separated recipe names"}, "servings": N}, ["recipes_list"]),
    _schema("calculate_calorie_target", "Daily calorie target from body data (Mifflin-St Jeor).",
            {"weight_kg": N, "height_cm": N, "age": N, "sex": {**S, "enum": ["female", "male"]},
             "activity": {**S, "enum": ["low", "light", "moderate", "high", "very high"]}, "goal": GOAL},
            ["weight_kg", "height_cm", "age"]),
    _schema("build_shopping_list", "What to buy for some recipes, minus what is in the kitchen.",
            {"recipes_list": {**S, "description": "comma-separated recipe names"}, "servings": N}, ["recipes_list"]),
]

# small models sometimes use other argument names
ARG_ALIASES = {"recipes": "recipes_list", "recipe_names": "recipes_list", "meals": "recipes_list",
               "number": "pick", "count": "pick", "recipe": "name"}


def run_tool(name, args):
    func = TOOLS.get(name)
    if func is None:
        return _out({"error": f"unknown tool '{name}'. Available: {list(TOOLS)}"})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    args = {ARG_ALIASES.get(k, k): (", ".join(map(str, v)) if isinstance(v, list) else v) for k, v in (args or {}).items()}
    allowed = func.__code__.co_varnames[: func.__code__.co_argcount]
    try:
        return func(**{k: v for k, v in args.items() if k in allowed})
    except Exception as e:
        return _out({"error": f"{type(e).__name__}: {e}"})
