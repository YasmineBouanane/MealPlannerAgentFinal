"""Tools the agent can call. Each returns a JSON string and never raises (robust demo)."""
import json
import random
import re
from pathlib import Path

import memory
import normalize as nz

DATA = Path(__file__).parent / "data"
IMAGES = Path(__file__).parent / "static" / "images"
PANTRY_STAPLES = {"salt", "pepper", "oil", "olive oil", "water"}
SOME = "some"  # A4: quantity unknown ("we have rice") -> counts as enough


# ---------- helpers ----------
def _norm(name):
    return nz.item(name)


def _split(text):
    return nz.items(text)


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
    return memory.load(memory.INVENTORY_FILE) if memory.INVENTORY_FILE.exists() else {}


def _is_num(q):
    return isinstance(q, (int, float)) and not isinstance(q, bool)


def _blocked_words(extra_allergies=""):
    """A1: profile allergies + extra allergies as allergen tags (lactose -> dairy), plus dislikes."""
    p = memory.get_profile()
    return set(nz.allergens(p.get("allergies", [])) + nz.allergens(extra_allergies) + nz.items(p.get("dislikes", [])))


def remember_ingredients(text):
    """A5: ingredients the user mentions are added to the kitchen inventory (amount unknown)."""
    inv, added = inventory(), []
    for name in nz.items(text):
        if name and name not in inv and name not in PANTRY_STAPLES:
            inv[name] = {"qty": SOME, "unit": ""}
            added.append(name)
    if added:
        memory.save(memory.INVENTORY_FILE, inv)
    return added


def image_url(r):
    for ext in ("jpg", "jpeg", "png", "webp"):
        if (IMAGES / f"{slug(r['name'])}.{ext}").exists():
            return f"/static/images/{slug(r['name'])}.{ext}"
    return None


def blocked_by_profile(r):
    """Safety net: True if the recipe contains an allergen (synonyms included) or disliked food from memory."""
    return r is None or nz.recipe_conflicts(r, _blocked_words())
def reasons(r, ings):
    """Short 'why this meal' lines shown on the card."""
    p = memory.get_profile()
    out = []
    used = [i["item"] for i in ings if i["have"] and _norm(i["item"]) not in PANTRY_STAPLES]
    if used:
        out.append("uses your " + ", ".join(used[:3]))
    goal = p.get("goal") or ""
    if "lose" in goal and r["calories"] <= 550:
        out.append(f"light: {r['calories']} kcal")
    elif "gain" in goal and r["protein_g"] >= 30:
        out.append(f"high protein: {r['protein_g']} g")
    if p.get("diet") and p["diet"] in r["tags"]:
        out.append(p["diet"])
    if p.get("allergies"):
        out.append("no " + ", ".join(p["allergies"]))
    return out

def card(r, have=None, meal=None):
    """Data the UI needs to draw one meal card / detail view."""
    have = set(have or []) | set(inventory().keys())
    ings = []
    for i in r["ingredients"]:
        key = _norm(i["item"])
        ings.append({**i, "have": key in have or key in PANTRY_STAPLES})
    return {"name": r["name"], "slug": slug(r["name"]), "emoji": r.get("emoji", "🍽️"),
            "image": image_url(r), "calories": r["calories"], "protein_g": r["protein_g"],
            "time_min": r.get("time_min"), "tags": r["tags"], "allergens": r["allergens"],
            "ingredients": ings, "missing": [i["item"] for i in ings if not i["have"]], "steps": r["steps"], "why": reasons(r, ings), "meal": meal}


# ---------- TOOLS ----------
def check_inventory(ingredient="all"):
    inv = inventory()
    if not ingredient or str(ingredient).lower() in ("all", "everything"):
        return _out({"inventory": inv})
    key = _norm(ingredient)
    return _out({key: inv.get(key, "not in kitchen")})


def update_inventory(ingredient, quantity=None, unit="", action="add"):
    """A4: quantity is optional. 'add rice' -> rice (amount unknown); 'remove rice' -> rice gone."""
    inv, qty = inventory(), _num(quantity)
    names = _split(ingredient)
    if not names:
        return _out({"error": "no ingredient given"})
    for key in names:
        if str(action).lower() == "remove":
            if key not in inv:
                continue
            if qty is None or not _is_num(inv[key]["qty"]):
                del inv[key]  # remove completely
            else:
                inv[key]["qty"] = round(inv[key]["qty"] - qty, 1)
                if inv[key]["qty"] <= 0:
                    del inv[key]
        elif qty is None:
            inv.setdefault(key, {"qty": SOME, "unit": ""})
        elif key in inv and _is_num(inv[key]["qty"]):
            inv[key]["qty"] = round(inv[key]["qty"] + qty, 1)
        else:
            inv[key] = {"qty": qty, "unit": unit or "pcs"}
    memory.save(memory.INVENTORY_FILE, inv)
    return _out({"ok": True, "inventory": inv})


MEAL_TYPES = ("breakfast", "lunch", "dinner")
MEAL_WORDS = {"breakfast": "breakfast", "brunch": "breakfast", "lunch": "lunch", "dinner": "dinner", "supper": "dinner",
              "dinners": "dinner", "lunches": "lunch", "breakfasts": "breakfast"}
DAY_SHARE = {"breakfast": 0.25, "lunch": 0.35, "dinner": 0.40}  # how a daily calorie target is split over the day


def meal_types_in(text):
    """'breakfast, lunch and dinner' -> ['breakfast', 'lunch', 'dinner'] (day order, no duplicates)."""
    found = {MEAL_WORDS[w] for w in re.findall(r"[a-z]+", str(text or "").lower()) if w in MEAL_WORDS}
    return [t for t in MEAL_TYPES if t in found]


def _bool(v, default=True):
    if isinstance(v, bool):
        return v
    t = str(v).strip().lower()
    return default if t in ("", "none", "null") else t not in ("false", "no", "0", "off")


def find_recipes(ingredients="", goal="", max_calories=None, allergies="", diet="", meal_type="",
                 use_inventory=True, avoid="", limit=8):
    profile = memory.get_profile()
    remember_ingredients(ingredients)  # A5
    use_inventory = _bool(use_inventory)
    mentioned = set(_split(ingredients))
    have = mentioned | (set(inventory().keys()) if use_inventory else set())
    blocked = _blocked_words(allergies)  # A1
    diet = nz.diet(diet or profile.get("diet") or "") or ""
    diet = "" if diet in ("none", "null", "any", "no") else diet
    goal = nz.goal(goal or profile.get("goal") or "maintain") or "maintain"
    types = meal_types_in(meal_type)
    avoid = {a.strip().lower() for a in str(avoid or "").split(",") if a.strip()}
    target = _num(profile.get("daily_calorie_target"))
    limit = int(_num(limit, 8) or 8)

    def budget(t):
        """Max kcal for one meal of type t (None = no limit). The strictest limit wins, so a day plan meets the target."""
        limits = [_num(max_calories)]
        if target:
            limits.append(round(target * (DAY_SHARE[t] if t else 0.4)))  # one meal ~ 40% of the day max
        limits = [x for x in limits if x]
        if limits:
            return min(limits)
        if "lose" in goal:
            return 400 if t == "breakfast" else 550  # light meals for weight loss
        return None

    def search(t, max_cal, taken=()):
        out = []
        for r in recipes():
            if r["name"] in taken:  # already used for an earlier meal of the day
                continue
            items = [_norm(i["item"]) for i in r["ingredients"] if _norm(i["item"]) not in PANTRY_STAPLES]
            if nz.recipe_conflicts(r, blocked):
                continue
            if diet and diet not in r["tags"]:
                continue
            if t and t not in r.get("meal_types", MEAL_TYPES):
                continue
            if max_cal and r["calories"] > max_cal:
                continue
            uses = len([i for i in items if i in mentioned])  # bonus: uses what the user named
            avail = [i for i in items if i in have]
            out.append({"name": r["name"], "calories": r["calories"], "protein_g": r["protein_g"],
                        "match_pct": round(100 * len(avail) / len(items)), "uses_your_ingredients": uses,
                        "missing": [i for i in items if i not in have], **({"meal": t} if t else {})})
        rnd = random.Random()

        def key(x):
            if "gain" in goal or "muscle" in goal:
                fit = x["protein_g"]
            elif budget(t):  # a calorie budget: aim close to it (not far below), so a day plan meets the target
                fit = -abs(budget(t) * 0.85 - x["calories"])
            else:
                fit = -x["calories"] if "lose" in goal else 0
            return (x["name"].lower() in avoid,  # meals already shown in this chat go last -> new ideas
                    -x["uses_your_ingredients"], -x["match_pct"] if use_inventory else 0, -fit, rnd.random())
        out.sort(key=key)
        return out

    found, budgets, over = [], {}, []
    for t in (types or [None]):
        max_cal = budget(t)
        taken = {x["name"] for x in found}
        res = search(t, max_cal, taken)
        if not res and max_cal:  # nothing fits the budget -> show the lightest ones, and say so
            res = sorted(search(t, None, taken), key=lambda x: x["calories"])
            over.append(t or "meal")
        budgets[t or "meal"] = max_cal
        found += res[: (3 if len(types) > 1 else limit)]
    if not found:
        return _out({"recipes": [], "message": "No recipe matches. Try relaxing max_calories or diet."})
    out = {"goal": goal, "diet": diet, "meal_types": types, "budget_kcal": budgets, "daily_target": target,
           "used_inventory": use_inventory, "recipes": found}
    if over:
        out["message"] = f"No {', '.join(over)} fits the calorie budget; showing the lightest ones."
    return _out(out)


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
    to_buy = []
    for k, v in needed.items():
        have = inv.get(k, {}).get("qty", 0)
        if not _is_num(have):  # "some" -> assume enough
            continue
        if have < v["qty"]:
            to_buy.append({"item": k, "buy": round(v["qty"] - have, 1), "unit": v["unit"]})
    return _out({"shopping_list": to_buy, "unknown_recipes": unknown})


def use_ingredients(recipe_names, servings=1):
    """A6: the user cooked these recipes -> subtract their ingredients from the kitchen inventory."""
    servings = _num(servings, 1) or 1
    names = recipe_names if isinstance(recipe_names, list) else str(recipe_names).split(",")
    inv, used, not_in_kitchen, finished, unknown = inventory(), [], [], [], []
    for n in [str(x).strip() for x in names if str(x).strip()]:
        r = find_recipe(n)
        if not r:
            unknown.append(n)
            continue
        for ing in r["ingredients"]:
            key = _norm(ing["item"])
            if key in PANTRY_STAPLES:
                continue
            if key not in inv:
                not_in_kitchen.append(key)
                continue
            need = ing["qty"] * servings
            if _is_num(inv[key]["qty"]):
                inv[key]["qty"] = round(inv[key]["qty"] - need, 1)
                used.append({"item": key, "qty": need, "unit": ing["unit"]})
                if inv[key]["qty"] <= 0:
                    del inv[key]
                    finished.append(key)
            else:  # amount unknown: we can't subtract, keep it
                used.append({"item": key, "qty": need, "unit": ing["unit"]})
    memory.save(memory.INVENTORY_FILE, inv)
    if unknown and not used:
        return _out({"error": f"recipe(s) not found: {', '.join(unknown)}"})
    return _out({"ok": True, "used": used, "finished": finished, "not_in_kitchen": sorted(set(not_in_kitchen)),
                 "unknown_recipes": unknown, "inventory": inv})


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
    "show_meal_options": show_meal_options, "use_ingredients": use_ingredients,
}

TOOL_SCHEMAS = [
    _schema("find_recipes", "Search the recipe database. Ranks recipes by the ingredients the user has and filters by goal, calories, allergies and diet. Profile allergies/diet are applied automatically.",
            {"ingredients": {**S, "description": "comma-separated ingredients the user says they have"},
             "goal": GOAL, "max_calories": {**N, "description": "max kcal per serving"},
             "allergies": {**S, "description": "comma-separated allergens to avoid"},
             "diet": {**S, "description": "vegetarian, vegan, low-carb, high-protein or empty"},
             "meal_type": {**S, "description": "breakfast, lunch, dinner, or several comma-separated for a day plan"},
             "use_inventory": {"type": "boolean", "description": "false when the user says to ignore what they have at home"}}, []),
    _schema("show_meal_options", "Show meal cards with pictures in the app so the user can pick. Call this after find_recipes with 6 recipe names (about twice the number of meals asked).",
            {"recipes_list": {**S, "description": "comma-separated exact recipe names from find_recipes"},
             "pick": {**N, "description": "how many meals the user should pick (e.g. 3 for '3 dinners')"}},
            ["recipes_list", "pick"]),
    _schema("update_user_profile", "Save or change something about the user in long-term memory (goal, allergies, diet, dislikes, likes, calorie target, name). Use action 'remove' when something is no longer true.",
            {"field": {**S, "enum": list(memory.PROFILE_FIELDS)}, "value": S,
             "action": {**S, "enum": ["set", "add", "remove"]}}, ["field", "value"]),
    _schema("get_user_profile", "Read the saved profile and the history of past requests and chosen meals.", {}, []),
    _schema("check_inventory", "See what is in the kitchen ('all' or one ingredient).", {"ingredient": S}, []),
    _schema("update_inventory", "Add or remove ingredients in the kitchen. Quantity is optional.",
            {"ingredient": {**S, "description": "one or more ingredients, comma-separated"}, "quantity": N, "unit": S,
             "action": {**S, "enum": ["add", "remove"]}}, ["ingredient"]),
    _schema("use_ingredients", "The user cooked a recipe: remove its ingredients from the kitchen inventory.",
            {"recipe_names": {**S, "description": "comma-separated recipe names that were cooked"}}, ["recipe_names"]),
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
ARG_ALIASES = {"recipes": "recipes_list", "meals": "recipes_list",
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
    if "recipe_names" in allowed:  # use_ingredients: accept the other names small models use
        for k in ("recipes_list", "name", "recipe"):
            if k in args and "recipe_names" not in args:
                args["recipe_names"] = args.pop(k)
    try:
        return func(**{k: v for k, v in args.items() if k in allowed})
    except Exception as e:
        return _out({"error": f"{type(e).__name__}: {e}"})
