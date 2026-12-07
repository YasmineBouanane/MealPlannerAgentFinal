"""Web server for ChefBot.

Run:   python app.py                 (default model)
       python app.py qwen2.5:7b      (other model)
Open:  http://127.0.0.1:5000
"""
import json
import sys
import threading

import ollama
from flask import Flask, jsonify, request, send_from_directory

import memory
import tools
from agent import Agent, DEFAULT_MODEL

app = Flask(__name__, static_folder="static")
memory.ensure_data()
agent = Agent(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL)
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
