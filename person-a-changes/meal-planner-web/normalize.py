"""Shared word cleaning, used by tools.py (filters) and memory.py (saving the profile).

A1: allergen synonyms   -> "lactose", "milk", "cheese" all mean the recipe tag "dairy"
A2: clean values        -> "Eggs." / " egg " / "EGG" all become "eggs"
"""
import re

# ingredient name variants -> the name used in recipes.json
ALIASES = {"egg": "eggs", "tomatoes": "tomato", "potatoes": "potato", "onions": "onion", "carrots": "carrot",
           "bananas": "banana", "lemons": "lemon", "chicken": "chicken breast", "tuna": "canned tuna",
           "beans": "black beans", "yoghurt": "greek yogurt", "yogurt": "greek yogurt", "lentil": "lentils",
           "chickpea": "chickpeas", "peppers": "bell pepper", "pepper": "bell pepper", "noodles": "pasta",
           "cucumbers": "cucumber", "potatos": "potato", "mushroom": "mushrooms", "oat": "oats"}

# A1: words people use -> allergen tag used in recipes.json ("allergens": [...])
ALLERGEN_SYNONYMS = {
    "dairy": ["dairy", "milk", "lactose", "lactose intolerant", "lactose intolerance", "cheese", "cream",
              "butter", "yogurt", "yoghurt", "greek yogurt", "casein", "whey"],
    "peanuts": ["peanuts", "peanut", "nuts", "nut", "peanut butter", "tree nuts"],
    "gluten": ["gluten", "wheat", "bread", "flour", "pasta", "celiac", "coeliac", "tortilla"],
    "fish": ["fish", "salmon", "tuna", "canned tuna", "cod", "seafood", "shellfish"],
    "eggs": ["eggs", "egg", "egg white", "egg yolk"],
    "soy": ["soy", "soya", "soy sauce", "tofu", "soybean", "soybeans"],
}
_ALLERGEN_LOOKUP = {word: tag for tag, words in ALLERGEN_SYNONYMS.items() for word in words}

GOALS = {"lose": "lose weight", "lose weight": "lose weight", "weight loss": "lose weight", "cut": "lose weight",
         "gain": "gain weight", "gain weight": "gain weight", "bulk": "gain weight", "gain muscle": "gain weight",
         "build muscle": "gain weight", "muscle": "gain weight", "weight gain": "gain weight",
         "maintain": "maintain", "maintain weight": "maintain", "stay the same": "maintain"}

DIETS = {"veggie": "vegetarian", "vegetarian": "vegetarian", "vegan": "vegan", "plant based": "vegan",
         "plant-based": "vegan", "low carb": "low-carb", "low-carb": "low-carb", "keto": "low-carb",
         "high protein": "high-protein", "high-protein": "high-protein"}

EMPTY = {"", "none", "null", "nothing", "no", "n/a", "-"}


def clean(text):
    """Lowercase, trim, drop punctuation at the ends and inside quotes: ' Eggs. ' -> 'eggs'."""
    t = str(text if text is not None else "").strip().lower()
    t = re.sub(r"^(i am |i'm |im |allergic to |an allergy to |allergy to |no )", "", t)
    t = re.sub(r"[\"'`.!?;:()\[\]]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def item(name):
    """Ingredient name -> recipe name ('Tomatoes.' -> 'tomato')."""
    n = clean(name)
    return ALIASES.get(n, n)


def allergen(word):
    """Allergy word -> allergen tag when known ('lactose' -> 'dairy'), else the cleaned ingredient name."""
    w = clean(word)
    return _ALLERGEN_LOOKUP.get(w) or _ALLERGEN_LOOKUP.get(item(w)) or item(w)


def goal(text):
    g = clean(text)
    for key, value in GOALS.items():
        if g == key:
            return value
    if "lose" in g:
        return "lose weight"
    if "gain" in g or "muscle" in g or "bulk" in g:
        return "gain weight"
    if "maintain" in g:
        return "maintain"
    return g or None


def diet(text):
    d = clean(text)
    return DIETS.get(d, d) or None


def split(text):
    """'rice, eggs and spinach' or ['rice','eggs'] -> list of cleaned words (empty values removed)."""
    if text is None:
        return []
    parts = text if isinstance(text, (list, tuple, set)) else re.split(r",|;|/|\band\b|&|\+", str(text))
    return [p for p in (clean(x) for x in parts) if p not in EMPTY]


def items(text):
    return [item(x) for x in split(text)]


def allergens(text):
    """Unique allergen tags, order kept."""
    out = []
    for a in (allergen(x) for x in split(text)):
        if a not in out:
            out.append(a)
    return out


def recipe_conflicts(recipe, blocked):
    """True if a recipe contains one of the blocked allergen tags / ingredients."""
    blocked = set(blocked)
    if not blocked:
        return False
    if blocked & set(recipe.get("allergens", [])):
        return True
    names = [item(i["item"]) for i in recipe["ingredients"]]
    # direct ingredient match, also inside longer names ("peanut" in "peanut butter")
    return any(b == n or b in n.split() or b in n for b in blocked for n in names)
