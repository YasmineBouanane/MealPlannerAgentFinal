# 🍳 ChefBot: Meal Planner Agent

ChefBot is a **local AI agent** that plans meals for you. You tell it your goal and what's in your kitchen in plain language, and it searches a recipe database with its own tools, respects your allergies and diet, and shows the results as cards with photos, ingredients and steps.

Everything runs **on your own laptop**: the language model runs in [Ollama](https://ollama.com) (`qwen2.5:3b`), and no data leaves your computer.

> *"I want to lose weight. We have rice, eggs and spinach. Plan 3 dinners."*
> → ChefBot saves your goal, searches matching recipes and shows 6 meal ideas, each with a 💡 line explaining why it was picked.

---

## ✨ Features

| Feature | What it does |
|---|---|
| 💬 **Chat agent** | Understands plain language and decides which tools to call (search recipes, update profile, show meals…) |
| 🍽️ **Meal cards** | Up to 6 meal ideas with photo, kcal, protein, time, ingredients you have or need to buy, and steps |
| 💡 **Why this meal?** | Each card explains its choice, e.g. *"uses your rice, spinach · light: 360 kcal · no eggs"* |
| 🗓️ **Day plans** | Ask for breakfast, lunch and dinner at once: you get 2 options per meal and the total kcal for the day |
| 🧺 **Kitchen-aware** | Uses what you said you have at home, or ignores it when you say *"don't look at what I have"* |
| 🔄 **No repeats** | Ask again in the same chat and you get new meals instead of the same ones |
| ❤️ **Favourite meals** | Tap 🤍 on a meal card (or in the recipe) to save it. Your favourites are listed in 🧠 My profile, and ChefBot takes them into account |
| 🧠 **Long-term memory** | Remembers your goal, allergies, diet, likes/dislikes and kitchen inventory between sessions |
| 🛡️ **Safety net** | Allergies and dislikes are also filtered **in code**, including synonyms (lactose → dairy, nuts → peanuts) |
| 👤 **Multiple users** | Welcome screen: pick your profile or create a new one. Each user has their own memory |
| 🔁 **Stay logged in** | Close and reopen the app and you continue as the same user. **Log out** switches accounts |
| 🗂️ **Saved chats** | Every conversation is saved in a sidebar. Reopen, ✏️ rename or 🗑 delete it |
| 📈 **Weight progress** | Log your weight and see the evolution in a graph, per **week**, **month** or **year** |
| 📴 **Works offline** | Recipes and photos are stored locally, so no internet is needed during use |

---

## 🚀 Getting started (Windows)

**You need:** [Python 3.10+](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download).

```powershell
git clone https://github.com/YasmineBouanane/MealPlannerAgentFinal.git
cd MealPlannerAgentFinal\meal-planner-web
ollama pull qwen2.5:3b
```

Then **double-click `start.bat`**. The first time, it creates the Python environment and installs the packages. After that, it starts Ollama and the app, and opens **http://127.0.0.1:5000** in your browser.

<details>
<summary>Manual start (without start.bat)</summary>

```powershell
cd meal-planner-web
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py                 # or: python app.py qwen2.5:7b
```
</details>

> 💡 The model runs on your CPU if you have no compatible GPU. The first answer is slower because the model has to load. Ask one test question before a demo.

---

## 🧠 How the agent works

```
You ──► Flask server ──► Agent loop ──► Ollama (qwen2.5:3b)
                            │  ▲
                   tool call│  │tool result
                            ▼  │
                          Tools ──► recipes.json + your memory (JSON files)
```

1. Your message goes to the model together with a **summary of your memory** (goal, allergies, diet, recent meals, inventory).
2. The model decides which **tools** to call, for example `update_user_profile` → `find_recipes` → `show_meal_options`.
3. The tools run in Python, filter the recipe database and return the results to the model.
4. `show_meal_options` is a **UI tool**: the server turns it into meal cards on screen and the loop stops, so you don't wait for an extra model round.
5. The short reply above the cards is **built in code** from your profile and the search (goal, diet, allergies, ingredients used), so it's instant and always correct.

Small models sometimes forget things, so the code also helps the model: it fills in the meal type, the kitchen setting and earlier search settings from the chat, and tops the cards up to 6 when the model passes fewer.

**Available tools:** `find_recipes`, `show_meal_options`, `update_user_profile`, `get_user_profile`, `check_inventory`, `update_inventory`, `use_ingredients`, `get_recipe`, `calculate_calories`, `calculate_calorie_target`, `build_shopping_list`

### Memory

| Type | Where | Content |
|---|---|---|
| Short-term | in the agent | The last 16 messages of the current chat |
| Profile | `data/users/<name>/profile.json` | Name, goal, calorie target, allergies, diet, likes, dislikes |
| History | `data/users/<name>/history.json` | Past requests and chosen meals |
| Inventory | `data/users/<name>/inventory.json` | What's in your kitchen (filled from the chat) |
| Favourites | `data/users/<name>/favorites.json` | The meals you marked with ❤️ |
| Chats | `data/users/<name>/chats/` | Every saved conversation |
| Weights | `data/users/<name>/weights.json` | Your weigh-ins for the progress graph |

The profile can be updated **by the agent** (*"I'm vegetarian now"*) or **by hand** in 🧠 My profile. User data is personal and is **not committed** to git (see `.gitignore`).

---

## 📁 Project structure

```
meal-planner-web/
├── app.py               Flask server + API routes
├── agent.py             Agent loop: LLM ↔ tools, system prompt, short-term memory
├── tools.py             The agent's tools + recipe filtering
├── memory.py            Long-term memory per user, saved chats, weights, favourites
├── normalize.py         Cleans user input (synonyms, allergens, goals, diets)
├── start.bat            One-click start on Windows
├── compare_models.py    Benchmark the agent on several Ollama models
├── download_images.py   Downloads recipe photos from TheMealDB (run once)
├── check_images.py      Gallery page to check every photo
├── data/
│   ├── recipes.json     Recipe database (kcal, protein, allergens, tags, steps)
│   ├── default/         Empty memory files for new users
│   └── users/           Each user's memory (not committed)
└── static/
    ├── index.html       UI
    ├── app.js           Front-end logic (chat, cards, favourites, sidebar, progress graph)
    ├── style.css        Styling
    └── images/          Recipe photos (committed so the app works offline)
```

---

## 🔌 API

| Endpoint | What it does |
|---|---|
| `POST /api/chat` | Message → agent → reply + meal cards |
| `GET /api/recipe/<name>` | One recipe |
| `GET/POST /api/user` | Current user / log in as a user |
| `POST /api/logout` | Back to the welcome screen |
| `GET/POST /api/profile` | Read or edit the profile, history and inventory |
| `GET /api/chats` | List of saved chats |
| `GET /api/chats/<id>` | Reopen a saved chat |
| `POST /api/chats/<id>/rename` · `/delete` | Rename or delete a chat |
| `GET/POST /api/weights` · `POST /api/weights/delete` | Read, add or delete weigh-ins |
| `GET/POST /api/favorites` | List favourites / add or remove a meal |
| `POST /api/reset` | `chat` = new conversation, `all` = wipe this user's memory |
| `GET /api/status` | Is the model available? |

---

## 🧪 Comparing models

```powershell
python compare_models.py                       # qwen2.5:3b, qwen2.5:7b, llama3.2:3b
python compare_models.py qwen2.5:3b qwen3:4b   # your own list
```
Runs 8 test prompts per model and measures correct tool use, respected allergies, saved profile updates and speed. Uses a separate `benchmark` user, so your own memory isn't touched.

---

## 🖼️ Recipe photos

Photos come from [TheMealDB](https://www.themealdb.com) and are stored in `static/images/`.
- Wrong photo? `python download_images.py --one "Lentil Soup" "red lentil soup"`
- Or save your own photo as `static/images/<recipe-slug>.jpg`
- A recipe without a photo shows an emoji instead.

---

## ⚠️ Limitations

- A small local model (3B) sometimes skips a tool or misreads unusual wording. That's why the profile can also be edited by hand, and why allergies are enforced in code.
- On a CPU-only laptop, an answer can take 1–2 minutes.
- ChefBot only knows the recipes in `data/recipes.json`.
- ChefBot gives general meal ideas, not medical or dietary advice.

---

*Final project for the AI course at Thomas More.*
