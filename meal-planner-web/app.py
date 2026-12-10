"""Web server for ChefBot.

Run:   python app.py                 (default model)
       python app.py qwen2.5:7b      (other model)
Open:  http://127.0.0.1:5000
"""
import json
import sys
import threading
from datetime import datetime

import ollama
from flask import Flask, jsonify, request, send_from_directory

import memory
import tools
from agent import Agent, DEFAULT_MODEL

app = Flask(__name__, static_folder="static")
memory.ensure_data()
agent = Agent(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL)
_last = memory.load_last_user()  # log back in as the last user after a restart
if _last:
    memory.set_user(_last)
lock = threading.Lock()  # one request to the model at a time


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.post("/api/chat")
def chat():
    text = (request.json or {}).get("message", "").strip()
    if not text:
        return jsonify({"reply": "Type something first 🙂", "meals": []})
    with lock:
        try:
            return jsonify(agent.ask(text))
        except Exception as e:  # Ollama down / model missing -> friendly message, no crash
            agent.reset()
            return jsonify({"reply": f"⚠️ I couldn't reach the model ({type(e).__name__}). "
                                     f"Is Ollama running and is '{agent.model}' pulled?", "meals": [], "error": True})


@app.get("/api/recipe/<path:name>")
def recipe(name):
    r = tools.find_recipe(name)
    return jsonify(tools.card(r)) if r else (jsonify({"error": "not found"}), 404)


@app.post("/api/plan")
def plan():
    """User confirmed their selection: details + calories + shopping list, and remember the choice."""
    names = (request.json or {}).get("meals", [])
    found = [tools.find_recipe(n) for n in names]
    found = [r for r in found if r]
    joined = ", ".join(r["name"] for r in found)
    memory.add_chosen([r["name"] for r in found])
    profile = memory.get_profile()
    return jsonify({
        "meals": [tools.card(r) for r in found],
        "calories": json.loads(tools.calculate_calories(joined)),
        "shopping": json.loads(tools.build_shopping_list(joined))["shopping_list"],
        "daily_target": profile.get("daily_calorie_target"),
        "goal": profile.get("goal"),
    })


@app.route("/api/profile", methods=["GET", "POST"])
def profile():
    if request.method == "POST":
        memory.replace_profile(request.json or {})
    return jsonify({"profile": memory.get_profile(), "history": memory.get_history(),
                    "inventory": tools.inventory()})


@app.post("/api/reset")
def reset():
    """scope 'chat' = new conversation (memory kept); 'all' = wipe memory too (fresh demo)."""
    scope = (request.json or {}).get("scope", "chat")
    agent.reset()
    if scope == "all":
        memory.ensure_data(reset=True)
    return jsonify({"ok": True})


# ---------- B5: "Cooked" button -> subtract ingredients from the inventory ----------
@app.post("/api/cooked")
def cooked():
    meal = (request.json or {}).get("meal", "")
    use = getattr(tools, "use_ingredients", None)  # written by Person A (task A6)
    if use is None:
        return jsonify({"ok": False, "error": "use_ingredients() is not in tools.py yet (task A6)."}), 501
    try:
        result = use(meal)
        data = json.loads(result) if isinstance(result, str) else (result or {})
    except Exception as e:
        return jsonify({"ok": False, "error": f"{type(e).__name__}: {e}"}), 500
    if data.get("error"):
        return jsonify({"ok": False, "error": data["error"]}), 400
    return jsonify({"ok": True, **data, "inventory": tools.inventory()})


# ---------- B6: user switcher ----------
current_user = {"name": None}


def list_users():
    if hasattr(memory, "list_users"):  # if Person A adds it
        return memory.list_users()
    users_dir = memory.DATA / "users"
    return sorted(p.name for p in users_dir.iterdir() if p.is_dir()) if users_dir.exists() else []


def user_info():
    name = memory.current_user() if hasattr(memory, "current_user") else current_user["name"]
    return {"current": name, "users": list_users(), "available": hasattr(memory, "set_user")}


@app.route("/api/user", methods=["GET", "POST"])
def user():
    if request.method == "POST":
        name = str((request.json or {}).get("name", "")).strip()
        if not name:
            return jsonify({**user_info(), "error": "Type a name first."}), 400
        if not hasattr(memory, "set_user"):  # written by Person A (task A8)
            return jsonify({**user_info(), "error": "set_user() is not in memory.py yet (task A8)."}), 501
        with lock:
            try:
                memory.set_user(name)
                memory.save_last_user(name)
            except Exception as e:
                return jsonify({**user_info(), "error": f"{type(e).__name__}: {e}"}), 500
            current_user["name"] = name
            agent.reset()  # new person -> new conversation; their long-term memory is loaded from their folder
    return jsonify({**user_info(), "profile": memory.get_profile()})

@app.post("/api/logout")
def logout():
    with lock:
        memory.set_user(memory.GUEST)
        memory.save_last_user("")
        agent.reset()
    return jsonify({"ok": True})


@app.get("/api/chats")
def chats():
    return jsonify({"chats": memory.list_chats(), "current": agent.chat_id})


@app.get("/api/chats/<chat_id>")
def open_chat(chat_id):
    chat = memory.load_chat(chat_id)
    if not chat:
        return jsonify({"error": "not found"}), 404
    with lock:
        agent.load(chat)
    return jsonify(chat)

@app.post("/api/chats/<chat_id>/delete")
def delete_chat(chat_id):
    with lock:
        memory.delete_chat(chat_id)
        if agent.chat_id == chat_id:  # deleted the open chat -> start a fresh one
            agent.reset()
    return jsonify({"ok": True})


@app.post("/api/chats/<chat_id>/rename")
def rename_chat(chat_id):
    memory.rename_chat(chat_id, (request.json or {}).get("title", ""))
    return jsonify({"ok": True})

@app.route("/api/weights", methods=["GET", "POST"])
def weights():
    if request.method == "POST":
        body = request.json or {}
        date = str(body.get("date", ""))
        try:
            datetime.strptime(date, "%Y-%m-%d")
            kg = float(body.get("kg"))
        except (ValueError, TypeError):
            return jsonify({"error": "Fill in a date and a weight in kg."}), 400
        if not 20 <= kg <= 400:
            return jsonify({"error": "That weight looks wrong (20-400 kg)."}), 400
        if date > datetime.now().strftime("%Y-%m-%d"):
            return jsonify({"error": "The date can't be in the future."}), 400
        return jsonify({"weights": memory.add_weight(date, kg)})
    return jsonify({"weights": memory.get_weights()})


@app.post("/api/weights/delete")
def delete_weight():
    return jsonify({"weights": memory.delete_weight(str((request.json or {}).get("date", "")))})

@app.route("/api/favorites", methods=["GET", "POST"])
def favorites():
    if request.method == "POST":
        r = tools.find_recipe(str((request.json or {}).get("name", "")).strip())
        if not r:
            return jsonify({"error": "Recipe not found"}), 404
        return jsonify({"favorites": memory.toggle_favorite(r["name"])})
    return jsonify({"favorites": memory.get_favorites()})

@app.get("/api/status")
def status():
    try:
        ollama.show(agent.model)
        return jsonify({"model": agent.model, "ok": True})
    except Exception:
        return jsonify({"model": agent.model, "ok": False})


if __name__ == "__main__":
    print(f"🍳 ChefBot running with model {agent.model} -> open http://127.0.0.1:5000")
    app.run(debug=False, port=5000)
