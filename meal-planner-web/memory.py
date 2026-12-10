"""Long-term memory of the agent, one folder per user (A8).

data/users/<name>/profile.json    who the user is (goal, calorie target, allergies, diet, likes, dislikes...)
data/users/<name>/history.json    what the user asked before and which meals they chose
data/users/<name>/inventory.json  what is in their kitchen (starts empty, A4)

Everything survives restarts. summary() is injected into the system prompt every turn.
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import normalize as nz

DATA = Path(__file__).parent / "data"
DEFAULT = DATA / "default"
USERS = DATA / "users"
GUEST = "guest"
HIDDEN_USERS = {GUEST, "benchmark"}  # not shown in the user switcher

LIST_FIELDS = ("allergies", "dislikes", "likes", "notes")
TEXT_FIELDS = ("name", "goal", "diet")
NUMBER_FIELDS = ("daily_calorie_target",)
PROFILE_FIELDS = TEXT_FIELDS + NUMBER_FIELDS + LIST_FIELDS

# paths of the CURRENT user (changed by set_user). Other modules read them as memory.PROFILE_FILE etc.
USER_DIR = USERS / GUEST
PROFILE_FILE = USER_DIR / "profile.json"
HISTORY_FILE = USER_DIR / "history.json"
INVENTORY_FILE = USER_DIR / "inventory.json"
_current_name = None


# ---------- files ----------
def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def ensure_data(reset=False):
    """Create the current user's files from data/default the first time (or on reset)."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("profile.json", "history.json", "inventory.json"):
        if reset or not (USER_DIR / name).exists():
            shutil.copy(DEFAULT / name, USER_DIR / name)
    if reset and _current_name:  # a reset wipes the memory but keeps who you are
        p = load(PROFILE_FILE)
        p["name"] = _current_name
        save(PROFILE_FILE, p)


# ---------- A8: multi-user ----------
def user_slug(name):
    """'Yasmine B.' -> 'yasmine-b' (safe folder name)."""
    s = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
    return s[:40] or GUEST


def set_user(name):
    """Switch every memory file to data/users/<name>/ (created on first use)."""
    global USER_DIR, PROFILE_FILE, HISTORY_FILE, INVENTORY_FILE, _current_name
    folder = user_slug(name)
    USER_DIR = USERS / folder
    PROFILE_FILE = USER_DIR / "profile.json"
    HISTORY_FILE = USER_DIR / "history.json"
    INVENTORY_FILE = USER_DIR / "inventory.json"
    ensure_data()
    if folder == GUEST:
        _current_name = None
        return folder
    p = load(PROFILE_FILE)
    if not p.get("name") and folder not in HIDDEN_USERS:  # new user: remember how they wrote their name
        p["name"] = str(name).strip()
        save(PROFILE_FILE, p)
    _current_name = p.get("name") or str(name).strip()
    return folder


def current_user():
    """Display name of the current user (None = guest)."""
    return _current_name


def list_users():
    if not USERS.exists():
        return []
    names = []
    for d in sorted(USERS.iterdir()):
        if d.is_dir() and d.name not in HIDDEN_USERS and (d / "profile.json").exists():
            names.append(load(d / "profile.json").get("name") or d.name)
    return names


# ---------- profile ----------
def _clean_profile(p):
    """A2: also cleans values saved before normalization existed ('Eggs.' -> 'eggs')."""
    p["allergies"] = nz.allergens(p.get("allergies") or [])
    for f in ("dislikes", "likes"):
        p[f] = list(dict.fromkeys(nz.items(p.get(f) or [])))
    p["notes"] = [str(n).strip() for n in (p.get("notes") or []) if str(n).strip()]
    if p.get("goal"):
        p["goal"] = nz.goal(p["goal"])
    if p.get("diet"):
        p["diet"] = nz.diet(p["diet"])
    return p


def get_profile():
    return _clean_profile(load(PROFILE_FILE))


def _normalize_list(field, value):
    if field == "allergies":
        return nz.allergens(value)
    if field in ("dislikes", "likes"):
        return nz.items(value)
    return [str(v).strip() for v in (value if isinstance(value, list) else [value]) if str(v).strip()]


def update_profile(field, value, action="set"):
    """action: 'set' (replace), 'add' (append to a list), 'remove' (delete from a list / clear)."""
    profile = get_profile()
    field = str(field).strip().lower().replace(" ", "_")
    if field in ("allergy", "allergen", "allergens", "intolerance", "intolerances"):
        field = "allergies"
    if field in ("calorie_target", "calories", "target", "daily_calories"):
        field = "daily_calorie_target"
    if field in ("dislike", "like"):
        field += "s"
    if field not in PROFILE_FIELDS:
        return {"error": f"unknown field '{field}'. Use one of {list(PROFILE_FIELDS)}"}
    action = str(action or "set").strip().lower()
    empty = nz.clean(value) in nz.EMPTY if not isinstance(value, list) else not value

    if field in LIST_FIELDS:
        new = _normalize_list(field, value)
        if action == "remove":
            profile[field] = [x for x in profile[field] if x not in new]
        elif action == "set" or empty:
            profile[field] = [] if empty else new
        else:  # add
            profile[field] += [i for i in new if i not in profile[field]]
    elif field in NUMBER_FIELDS:
        try:
            profile[field] = None if (empty or action == "remove") else round(float(value))
        except (TypeError, ValueError):
            return {"error": f"'{value}' is not a number"}
    else:
        old_goal = profile.get("goal")
        if empty or action == "remove":
            profile[field] = None
        elif field == "goal":
            profile[field] = nz.goal(value)
        elif field == "diet":
            profile[field] = nz.diet(value)
        else:
            profile[field] = str(value).strip()
        # A3: a new goal makes the old calorie target wrong -> forget it
        if field == "goal" and profile["goal"] != old_goal:
            profile["daily_calorie_target"] = None

    profile["updated_at"] = now()
    save(PROFILE_FILE, profile)
    return {"ok": True, "profile": profile}


def replace_profile(new_profile):
    """Used by the profile panel in the UI (manual edit)."""
    old = get_profile()
    profile = dict(old)
    for k in PROFILE_FIELDS:
        if k in new_profile:
            profile[k] = new_profile[k]
    profile = _clean_profile(profile)
    # A3: goal changed in the panel but the target was left as it was -> reset it
    if profile.get("goal") != old.get("goal") and profile.get("daily_calorie_target") == old.get("daily_calorie_target"):
        profile["daily_calorie_target"] = None
    profile["updated_at"] = now()
    save(PROFILE_FILE, profile)
    return profile


# ---------- history ----------
def add_request(text):
    h = load(HISTORY_FILE)
    h["requests"] = (h["requests"] + [{"date": now(), "text": text}])[-30:]
    save(HISTORY_FILE, h)


def add_chosen(meals):
    h = load(HISTORY_FILE)
    h["chosen"] = (h["chosen"] + [{"date": now(), "meals": meals}])[-30:]
    save(HISTORY_FILE, h)


def get_history():
    return load(HISTORY_FILE)


def summary():
    """Short text version of the memory for the system prompt (kept small = faster).
    A7: past requests are NOT included (they made the model repeat old questions); chosen meals are."""
    p, h = get_profile(), get_history()
    lines = []
    for k in PROFILE_FIELDS:
        v = p.get(k)
        if v not in (None, [], ""):
            lines.append(f"- {k}: {', '.join(map(str, v)) if isinstance(v, list) else v}")
    if not lines:
        lines.append("- (empty: nothing known yet)")
    favs = get_favorites()
    if favs:
        lines.append("Favourite meals (the user likes these): " + ", ".join(favs[-10:]))
    inv = load(INVENTORY_FILE) if INVENTORY_FILE.exists() else {}
    if inv:
        lines.append("Kitchen inventory: " + ", ".join(inv.keys()))
    return "\n".join(lines)




# ---------- last user (remembered between restarts) ----------
LAST_USER_FILE = DATA / "last_user.txt"


def save_last_user(name):
    LAST_USER_FILE.write_text(name or "", encoding="utf-8")


def load_last_user():
    return LAST_USER_FILE.read_text(encoding="utf-8").strip() if LAST_USER_FILE.exists() else ""


# ---------- saved chats: data/users/<name>/chats/<id>.json ----------
def new_chat_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def save_chat(chat_id, messages, ui):
    """messages = what the model sees, ui = what the screen shows (bubbles + meal cards)."""
    old = load_chat(chat_id)  # keep a title the user renamed
    title = old["title"] if old else next((m["text"] for m in ui if m["role"] == "user"), "New chat")
    save(USER_DIR / "chats" / f"{chat_id}.json",
         {"id": chat_id, "title": title[:50], "updated": now(), "messages": messages, "ui": ui})


def list_chats():
    folder = USER_DIR / "chats"
    if not folder.exists():
        return []
    chats = sorted((load(p) for p in folder.glob("*.json")), key=lambda c: c["id"], reverse=True)
    return [{"id": c["id"], "title": c["title"], "updated": c["updated"]} for c in chats]


def load_chat(chat_id):
    if not re.fullmatch(r"\d{8}-\d{6}", str(chat_id)):  # only real chat ids, no weird paths
        return None
    path = USER_DIR / "chats" / f"{chat_id}.json"
    return load(path) if path.exists() else None



def delete_chat(chat_id):
    if re.fullmatch(r"\d{8}-\d{6}", str(chat_id)):
        path = USER_DIR / "chats" / f"{chat_id}.json"
        if path.exists():
            path.unlink()


def rename_chat(chat_id, title):
    chat = load_chat(chat_id)
    if chat and str(title).strip():
        chat["title"] = str(title).strip()[:50]
        save(USER_DIR / "chats" / f"{chat_id}.json", chat)




# ---------- weight tracker: data/users/<name>/weights.json ----------
def get_weights():
    path = USER_DIR / "weights.json"
    return load(path) if path.exists() else []


def add_weight(date, kg):
    """One entry per date: a new weight on the same date replaces the old one."""
    entries = [e for e in get_weights() if e["date"] != date]
    entries.append({"date": date, "kg": round(float(kg), 1)})
    entries.sort(key=lambda e: e["date"])
    save(USER_DIR / "weights.json", entries)
    return entries


def delete_weight(date):
    entries = [e for e in get_weights() if e["date"] != date]
    save(USER_DIR / "weights.json", entries)
    return entries



# ---------- favourite meals: data/users/<name>/favorites.json ----------
def get_favorites():
    path = USER_DIR / "favorites.json"
    return load(path) if path.exists() else []


def toggle_favorite(name):
    """Add the meal to the favourites, or remove it if it's already there."""
    favs = get_favorites()
    favs = [f for f in favs if f != name] if name in favs else favs + [name]
    save(USER_DIR / "favorites.json", favs)
    return favs