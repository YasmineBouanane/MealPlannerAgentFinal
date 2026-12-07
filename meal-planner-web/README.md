# 🍳 ChefBot Web — Meal Planner Agent (Ollama + Flask)

Ask in plain language ("I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners.").
The local agent picks recipes with its tools and shows them as **cards with pictures**.
You click the meals you want, open **Steps** on any card at any time, then get your **plan**
(steps, ingredients you have / need to buy, calories, shopping list).
It **remembers your profile and past requests** and updates them when something changes.

## Setup (Windows)
```
cd meal-planner-web
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen2.5:3b
python download_images.py      # once, needs internet: 1 photo per recipe
python app.py                  # or: python app.py qwen2.5:7b
```
Open **http://127.0.0.1:5000**

## Structure
```
app.py              Flask server + API (/api/chat, /api/plan, /api/profile, /api/reset)
agent.py            Agent loop: Ollama LLM <-> tools, short-term memory, system prompt
tools.py            10 tools (find_recipes, show_meal_options, update_user_profile, ...)
memory.py           Long-term memory: profile.json + history.json
download_images.py  Gets recipe photos from TheMealDB into static/images/
static/             index.html, style.css, app.js (UI)
data/recipes.json   20 recipes (kcal, protein, allergens, steps)
data/default/       Clean copies used by "Reset all memory"
```

## How the agent works
1. User message -> LLM (with memory summary in the system prompt)
2. LLM calls tools: `update_user_profile` (if something about the user changed) -> `find_recipes` -> `show_meal_options`
3. `show_meal_options` is a **UI tool**: the server turns it into the cards on screen
4. Clicking "Show my plan" calls `/api/plan`: calories + shopping list (same tools, no LLM -> instant) and saves the choice to memory

## Memory
| Type | Where | Content |
|---|---|---|
| Short-term | agent.history | last 10 messages of this chat |
| Long-term profile | data/profile.json | name, goal, calorie target, allergies, diet, likes, dislikes |
| Long-term history | data/history.json | past requests + meals chosen |

- The agent updates the profile itself (`set` / `add` / `remove`), e.g. "I'm not vegetarian anymore".
- The profile panel (🧠 My profile) lets you check or edit it manually.
- Allergies & dislikes are also filtered in code (safety net even if the model forgets).

## Photos
`download_images.py` searches TheMealDB for a similar dish. If a photo doesn't fit, put your own
image in `static/images/<recipe-slug>.jpg` (slug = name in lowercase with dashes, e.g. `lentil-soup.jpg`).
Without a photo, the card shows a styled emoji, so the app also works offline.

## Demo script (15 min)
1. "Reset all memory" in the profile panel (fresh start)
2. "I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners." -> cards, open Steps, pick 3 -> plan
3. Show 🧠 My profile: goal saved + request + chosen meals
4. "I'm allergic to eggs now. Plan 2 dinners." -> profile updated, no egg dishes
5. Restart `app.py`, open profile -> still remembered
6. "I'm not allergic to eggs anymore" -> removed from memory
