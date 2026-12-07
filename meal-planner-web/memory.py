"""Long-term memory of the agent.

- profile.json : who the user is (goal, calorie target, allergies, diet, likes, dislikes...)
- history.json : what the user asked before and which meals they chose
Both survive restarts. The summary below is injected into the system prompt every turn.
"""
import json
import shutil
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).parent / "data"
DEFAULT = DATA / "default"
PROFILE_FILE = DATA / "profile.json"
HISTORY_FILE = DATA / "history.json"
INVENTORY_FILE = DATA / "inventory.json"

LIST_FIELDS = ("allergies", "dislikes", "likes", "notes")
TEXT_FIELDS = ("name", "goal", "diet")
NUMBER_FIELDS = ("daily_calorie_target",)
PROFILE_FIELDS = TEXT_FIELDS + NUMBER_FIELDS + LIST_FIELDS


def ensure_data(reset=False):
    """Create the live data files from data/default the first time (or on reset)."""
    for name in ("profile.json", "history.json", "inventory.json"):
        if reset or not (DATA / name).exists():
            shutil.copy(DEFAULT / name, DATA / name)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------- profile ----------
def get_profile():
    return load(PROFILE_FILE)


def update_profile(field, value, action="set"):
    """action: 'set' (replace), 'add' (append to a list), 'remove' (delete from a list / clear)."""
    profile = get_profile()
    field = str(field).strip().lower().replace(" ", "_")
    if field in ("allergy", "allergen", "allergens"):
        field = "allergies"
    if field in ("calorie_target", "calories", "target"):
        field = "daily_calorie_target"
    if field not in PROFILE_FIELDS:
        return {"error": f"unknown field '{field}'. Use one of {list(PROFILE_FIELDS)}"}
    action = str(action or "set").strip().lower()
    empty = str(value).strip().lower() in ("", "none", "null", "nothing", "no")

    if field in LIST_FIELDS:
        items = [v.strip().lower() for v in str(value).replace(" and ", ",").split(",") if v.strip()]
        if action == "remove":
            profile[field] = [x for x in profile[field] if x not in items]
        elif action == "set" or empty:
            profile[field] = [] if empty else items
        else:  # add
            profile[field] += [i for i in items if i not in profile[field]]
    elif field in NUMBER_FIELDS:
        try:
            profile[field] = None if (empty or action == "remove") else round(float(value))
        except (TypeError, ValueError):
            return {"error": f"'{value}' is not a number"}
    else:
        profile[field] = None if (empty or action == "remove") else str(value).strip().lower()

    profile["updated_at"] = now()
    save(PROFILE_FILE, profile)
    return {"ok": True, "profile": profile}


def replace_profile(new_profile):
    """Used by the profile panel in the UI (manual edit)."""
    profile = get_profile()
    for k in PROFILE_FIELDS:
        if k in new_profile:
            profile[k] = new_profile[k]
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
    """Short text version of the memory for the system prompt (kept small = faster)."""
    p, h = get_profile(), get_history()
    lines = []
    for k in PROFILE_FIELDS:
        v = p.get(k)
        if v not in (None, [], ""):
            lines.append(f"- {k}: {', '.join(v) if isinstance(v, list) else v}")
    if not lines:
        lines.append("- (empty: nothing known yet)")
    recent = [r["text"] for r in h["requests"][-5:]]
    if recent:
        lines.append("Previous requests: " + " | ".join(recent))
    chosen = [m for c in h["chosen"][-5:] for m in c["meals"]]
    if chosen:
        lines.append("Meals chosen recently (user liked these; avoid repeating all of them): " + ", ".join(chosen))
    return "\n".join(lines)
