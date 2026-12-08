# 🍳 ChefBot Web — Meal Planner Agent (Ollama + Flask)

Ask in plain language ("I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners.").
The local agent picks recipes with its tools and shows them as **cards with pictures**.
You click the meals you want, open **Steps** on any card at any time, then get your **plan**
(steps, ingredients you have / need to buy, calories, shopping list) and mark meals as **Cooked**.
Every user has their **own memory** (profile, past choices, kitchen inventory), updated when something changes.

## Setup (Windows)
```
cd meal-planner-web
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen2.5:3b
python download_images.py      # once, needs internet: 1 photo per recipe
python check_images.py         # check every photo matches its dish
python app.py                  # or: python app.py qwen2.5:7b
```
Open **http://127.0.0.1:5000**

## Structure
```
app.py              Flask server + API
agent.py            Agent loop: Ollama LLM <-> tools, short-term memory, system prompt
tools.py            Tools (find_recipes, show_meal_options, update_user_profile, use_ingredients, ...)
memory.py           Long-term memory per user: profile.json, history.json, inventory.json
compare_models.py   Benchmark: 8 test prompts on several models
download_images.py  Recipe photos from TheMealDB -> static/images/
check_images.py     Gallery page to check all photos at once
static/             index.html, style.css, app.js (UI)
data/recipes.json   20 recipes (kcal, protein, allergens, steps)
data/default/       Clean memory files for a new user / reset
data/users/<name>/  Memory of each user (not committed)
```

## API
| Endpoint | What it does |
|---|---|
| POST /api/chat | message -> agent -> reply + meal cards |
| GET /api/recipe/<name> | one recipe |
| POST /api/plan | chosen meals -> calories, shopping list; saves the choice to memory |
| POST /api/cooked | "Cooked ✓" button -> `use_ingredients()` subtracts the recipe from the inventory |
| GET/POST /api/user | current user, list of users / switch user (`set_user()`) |
| GET/POST /api/profile | read / edit the profile, history, inventory |
| POST /api/reset | `chat` = new conversation, `all` = wipe this user's memory |

## How the agent works
1. User message -> LLM (with the user's memory summary in the system prompt)
2. LLM calls tools: `update_user_profile` (if something changed) -> `find_recipes` -> `show_meal_options`
3. `show_meal_options` is a **UI tool**: the server turns it into cards on screen
4. "Show my plan" and "Cooked ✓" run the tools directly (no LLM) -> instant

## Memory
| Type | Where | Content |
|---|---|---|
| Short-term | agent.history | last 16 messages of this chat (context window 8192 tokens) |
| Profile | data/users/<name>/profile.json | name, goal, calorie target, allergies, diet, likes, dislikes |
| History | data/users/<name>/history.json | meals chosen before |
| Inventory | data/users/<name>/inventory.json | what's in the kitchen; filled from the chat, reduced by "Cooked ✓" |

- The agent updates the profile itself (`set` / `add` / `remove`): "I'm not vegetarian anymore".
- Allergy synonyms (lactose -> dairy, nuts -> peanuts...) are also filtered in code, as a safety net.
- Changing the goal resets the calorie target.

## Model comparison
```
python compare_models.py                        # qwen2.5:3b, qwen2.5:7b, llama3.2:3b
python compare_models.py qwen2.5:3b qwen3:4b    # your own list
```
8 prompts per model (meal plan, add allergy, remove allergy, goal change, lactose, stored allergy,
calorie target, vegetarian). Measures: correct tools, allergy respected, profile saved, seconds
(after a warm-up). Results: `model_comparison_summary.csv` -> table for the slides.
Your real memory is not touched (separate "benchmark" user).

## Photos
Wrong photo? `python download_images.py --one "Lentil Soup" "red lentil soup"`
or save your own as `static/images/<recipe-slug>.jpg`, then `python check_images.py` again.
Photos are committed to git so the demo works **without Wi-Fi**. No photo -> emoji card.

## Demo script (15 min)
Before: `ollama run qwen2.5:3b "hi"` (load the model), start `python app.py`, open the browser.

1. **Switch user** -> type a new name (fresh memory). Show 🧠 My profile: empty.
2. "I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners."
   -> tool chips under the reply, cards; open **Steps** on one card; pick 3 -> **Show my plan**.
3. Click **Cooked ✓** on one meal -> open 🧠 My profile: inventory went down, goal + chosen meals saved.
4. "I'm lactose intolerant now. Plan 2 dinners." -> 🧠 Profile updated, no dairy dishes.
5. "Now I want to gain weight." -> goal changed, calorie target reset, bigger meals.
6. Stop and restart `app.py`, switch to the same name -> "Welcome back", memory still there.
7. Switch to a second user -> different memory (multi-user).
8. Show the model comparison table and explain the model choice.

Backup: screen recording of a good run.
