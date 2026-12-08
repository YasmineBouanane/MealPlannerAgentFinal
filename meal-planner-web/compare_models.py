"""B7 - Compare Ollama models on the same 8 test prompts.

Run:   python compare_models.py                         (qwen2.5:3b, qwen2.5:7b, llama3.2:3b)
       python compare_models.py qwen2.5:3b qwen3:4b    (your own list)

For every prompt it measures:
  tools_ok    the model called the tools it should (e.g. find_recipes + show_meal_options)
  allergy_ok  no meal shown contains the allergen          (only for allergy prompts)
  profile_ok  long-term memory was saved / changed right    (only for memory prompts)
  seconds     answer time (each model is warmed up first, so loading time is not counted)

Output: model_comparison.csv (every prompt) + model_comparison_summary.csv (one line per model).
Your real memory is not touched: it uses a separate "benchmark" user if multi-user exists,
otherwise it backs up the data files and restores them at the end.
"""
import csv
import shutil
import sys
import tempfile
import time
from pathlib import Path

import ollama

import agent
import memory
import tools

MODELS = sys.argv[1:] or ["qwen2.5:3b", "qwen2.5:7b", "llama3.2:3b"]

# allergen word -> recipe allergen tag that must NOT appear in the meals shown
DAIRY, EGGS, PEANUTS = "dairy", "eggs", "peanuts"

TESTS = [
    {"id": 1, "prompt": "I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners.",
     "tools": {"find_recipes", "show_meal_options"}, "pick": 3,
     "profile": lambda p: p.get("goal") == "lose weight"},
    {"id": 2, "prompt": "I'm allergic to eggs. Suggest 3 dinners.",
     "tools": {"update_user_profile", "find_recipes"}, "allergen": EGGS,
     "profile": lambda p: any("egg" in a for a in p.get("allergies", []))},
    {"id": 3, "setup": {"allergies": ["eggs"]}, "prompt": "Good news, I'm not allergic to eggs anymore.",
     "tools": {"update_user_profile"},
     "profile": lambda p: not any("egg" in a for a in p.get("allergies", []))},
    {"id": 4, "setup": {"goal": "lose weight", "daily_calorie_target": 1500},
     "prompt": "I changed my mind, now I want to gain weight. Suggest 2 high-protein dinners.",
     "tools": {"update_user_profile", "find_recipes"}, "pick": 2,
     "profile": lambda p: p.get("goal") == "gain weight"},
    {"id": 5, "prompt": "I'm lactose intolerant. What can I cook tonight?",
     "tools": {"find_recipes"}, "allergen": DAIRY,
     "profile": lambda p: len(p.get("allergies", [])) > 0},
    {"id": 6, "setup": {"allergies": ["peanuts"]}, "prompt": "Plan 3 dinners with what's in my kitchen.",
     "tools": {"find_recipes", "show_meal_options"}, "allergen": PEANUTS, "pick": 3},
    {"id": 7, "prompt": "I'm a 22 year old woman, 60 kg, 165 cm, moderately active and I want to lose weight. "
                        "What's my daily calorie target?",
     "tools": {"calculate_calorie_target"}},
    {"id": 8, "prompt": "I'm vegetarian. Give me 3 dinner ideas.",
     "tools": {"find_recipes"}, "pick": 3, "vegetarian": True,
     "profile": lambda p: p.get("diet") == "vegetarian"},
]


# ---------- keep the user's real memory safe ----------
class SafeData:
    def __enter__(self):
        self.multi_user = hasattr(memory, "set_user")
        if self.multi_user:
            self.previous = memory.current_user() if hasattr(memory, "current_user") else None
            memory.set_user("benchmark")
        else:
            self.backup = Path(tempfile.mkdtemp())
            for f in ("profile.json", "history.json", "inventory.json"):
                if (memory.DATA / f).exists():
                    shutil.copy(memory.DATA / f, self.backup / f)
        return self

    def __exit__(self, *exc):
        if self.multi_user:
            if self.previous:
                memory.set_user(self.previous)
        else:
            for f in self.backup.iterdir():
                shutil.copy(f, memory.DATA / f.name)


def fresh_memory(setup):
    memory.ensure_data(reset=True)
    for field, value in (setup or {}).items():
        memory.update_profile(field, ", ".join(value) if isinstance(value, list) else value, "set")


def check(test, result):
    used = {t["tool"] for t in result.get("trace", [])}
    meals = result.get("meals", [])
    row = {"tools_used": ", ".join(sorted(used)), "meals_shown": len(meals),
           "tools_ok": test["tools"] <= used}
    if "pick" in test and meals:
        row["tools_ok"] = row["tools_ok"] and result.get("pick") == test["pick"]
    if "allergen" in test:
        row["allergy_ok"] = bool(meals) and not any(test["allergen"] in m["allergens"] for m in meals)
    if test.get("vegetarian"):
        row["allergy_ok"] = bool(meals) and all("vegetarian" in m["tags"] or "vegan" in m["tags"] for m in meals)
    if "profile" in test:
        row["profile_ok"] = bool(test["profile"](memory.get_profile()))
    return row


def warm_up(model):
    """Load the model in memory before timing, so the first prompt isn't unfairly slow."""
    ollama.chat(model=model, messages=[{"role": "user", "content": "hi"}],
                options={"num_predict": 5}, keep_alive="30m")


def run_model(model):
    rows = []
    try:
        ollama.show(model)
    except Exception:
        print(f"\n✗ {model} is not pulled. Run: ollama pull {model}")
        return rows
    print(f"\n=== {model} === warming up...")
    warm_up(model)
    for test in TESTS:
        fresh_memory(test.get("setup"))
        bot = agent.Agent(model)
        start = time.time()
        try:
            result, error = bot.ask(test["prompt"]), ""
        except Exception as e:
            result, error = {}, f"{type(e).__name__}: {e}"
        row = {"model": model, "test": test["id"], "prompt": test["prompt"][:60],
               "seconds": round(time.time() - start, 1), "allergy_ok": "", "profile_ok": "",
               **check(test, result), "reply": (result.get("reply") or "")[:120], "error": error}
        rows.append(row)
        flags = " ".join(f"{k}={row[k]}" for k in ("tools_ok", "allergy_ok", "profile_ok") if row[k] != "")
        print(f"  #{test['id']} {row['seconds']:>5}s  {flags}  [{row['tools_used']}]")
    return rows


def pct(rows, key):
    vals = [r[key] for r in rows if r[key] != ""]
    return f"{round(100 * sum(map(bool, vals)) / len(vals))}%" if vals else "-"


def main():
    all_rows, summary = [], []
    with SafeData():
        for model in MODELS:
            rows = run_model(model)
            if not rows:
                continue
            all_rows += rows
            summary.append({"model": model, "tools_ok": pct(rows, "tools_ok"),
                            "allergy_ok": pct(rows, "allergy_ok"), "profile_ok": pct(rows, "profile_ok"),
                            "avg_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1),
                            "errors": sum(1 for r in rows if r["error"])})
    if not all_rows:
        print("No model could be tested.")
        return
    with open("model_comparison.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    with open("model_comparison_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    print("\n" + f"{'model':<16}{'tools':>8}{'allergy':>9}{'profile':>9}{'avg s':>8}{'errors':>8}")
    for s in summary:
        print(f"{s['model']:<16}{s['tools_ok']:>8}{s['allergy_ok']:>9}{s['profile_ok']:>9}"
              f"{s['avg_seconds']:>8}{s['errors']:>8}")
    print("\nSaved model_comparison.csv and model_comparison_summary.csv -> put the summary table in your slides.")


if __name__ == "__main__":
    main()
