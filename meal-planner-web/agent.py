"""The agent loop: LLM (Ollama) <-> tools, with short-term and long-term memory."""
import json
import re
import time

import ollama

import memory
import tools

DEFAULT_MODEL = "qwen2.5:3b"
MAX_TOOL_ROUNDS = 6
MAX_HISTORY = 16  # short-term memory (messages)
OPTIONS = {"temperature": 0.2, "num_ctx": 4096, "num_predict": 300}

SYSTEM_PROMPT = """You are ChefBot, a meal-planning assistant inside a web app.

HOW TO WORK
1. If the user tells you something lasting about themselves (goal, allergy, diet, dislike, like, calorie target, name)
   or says something CHANGED ("I'm not vegetarian anymore", "now I want to gain weight"),
   FIRST call update_user_profile (action 'remove' for things no longer true, 'set' to replace).
2. When the user wants meal ideas: call find_recipes (pass the ingredients they mention and their goal),
   then call show_meal_options with 6 recipe names from the results and pick = the number of meals they asked for (default 3).
3. Only use recipes returned by find_recipes. Never invent recipes or calories.
4. After show_meal_options, reply in 1-2 short sentences only (the app shows the pictures, steps and calories).
   Example: "Here are 6 light dinners using your rice, eggs and spinach - pick your 3 favourites!"
5. For other questions answer briefly. Use calculate_calorie_target if the user gives weight, height and age.

WHAT YOU KNOW ABOUT THE USER (long-term memory - always respect allergies and goal):
{memory}
"""


class Agent:
    def __init__(self, model=DEFAULT_MODEL):
        self.model = model
        self.reset()

    def reset(self):
        self.history = []  # what the model sees
        self.ui = []  # what the screen shows (saved so the chat can be reopened)
        self.chat_id = memory.new_chat_id()

    def load(self, chat):
        """Reopen a saved chat: the model continues where it stopped."""
        self.history = chat["messages"]
        self.ui = chat["ui"]
        self.chat_id = chat["id"]

    def _messages(self):
        recent = self.history[-MAX_HISTORY:]
        while recent and recent[0]["role"] == "tool":  # never start with an orphan tool result
            recent = recent[1:]
        return [{"role": "system", "content": SYSTEM_PROMPT.format(memory=memory.summary())}] + recent

    def ask(self, text):
        """Returns {reply, meals, pick, trace, memory_updated, seconds}."""
        start = time.time()
        self.history.append({"role": "user", "content": text})
        trace, meals, pick, memory_updated, last_found, mentioned = [], [], None, False, [], ""

        reply = "Sorry, I needed too many steps. Could you rephrase?"
        for _ in range(MAX_TOOL_ROUNDS):
            res = ollama.chat(model=self.model, messages=self._messages(), tools=tools.TOOL_SCHEMAS,
                              options=OPTIONS, keep_alive="30m")
            msg = res.message
            entry = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                entry["tool_calls"] = [{"function": {"name": tc.function.name,
                                                     "arguments": dict(tc.function.arguments or {})}}
                                       for tc in msg.tool_calls]
            self.history.append(entry)

            if not msg.tool_calls:
                reply = msg.content or ""
                break

            for tc in msg.tool_calls:
                name, args = tc.function.name, dict(tc.function.arguments or {})
                result = tools.run_tool(name, args)
                trace.append({"tool": name, "args": args})
                data = _safe_json(result)
                if name == "find_recipes":
                    last_found = [r["name"] for r in data.get("recipes", [])]
                    mentioned = args.get("ingredients", "")
                elif name == "show_meal_options" and data.get("ok"):
                    meals, pick = data["shown_to_user"], data["user_will_pick"]
                elif name == "update_user_profile" and data.get("ok"):
                    memory_updated = True
                self.history.append({"role": "tool", "content": result, "tool_name": name})

            if meals:  # cards are ready, skip the extra slow LLM rounds
                break

        # Fallback: the model found recipes but forgot to call show_meal_options
        if not meals and last_found:
            meals = [n for n in last_found if not tools.blocked_by_profile(tools.find_recipe(n))][:6]
        # top up: small models often pass only 3 names -> fill up to 6 from the search results
        if meals and len(meals) < 6:
            extra = [n for n in last_found if n not in meals and not tools.blocked_by_profile(tools.find_recipe(n))]
            meals = meals + extra[:6 - len(meals)]
        if meals and not pick:
            m = re.search(r"\b(\d+)\b", text)
            pick = int(m.group(1)) if m and 0 < int(m.group(1)) <= 6 else 3
        if meals:
            pick = min(pick, len(meals))
            reply = f"Here are {len(meals)} ideas - pick your {pick} favourites!"
            self.history.append({"role": "assistant", "content": reply})

        memory.add_request(text)
        have = tools._split(mentioned)
        result = {"reply": reply.strip(), "meals": [tools.card(tools.find_recipe(n), have) for n in meals],
                  "pick": pick, "trace": trace, "memory_updated": memory_updated,
                  "seconds": round(time.time() - start, 1)}
        # save this conversation so it can be reopened later
        self.ui.append({"role": "user", "text": text})
        self.ui.append({"role": "bot", "text": result["reply"], "meals": result["meals"], "pick": pick,
                        "request": text, "trace": trace, "seconds": result["seconds"]})
        memory.save_chat(self.chat_id, self.history, self.ui)
        return result


def _safe_json(text):
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}


def _short(text):
    """Small models sometimes list the recipes anyway; keep only the first 2 sentences (cards show the rest).
    Also removes a trailing colon ("Here are some options:") because the list itself is shown as cards."""
    text = (text or "").strip().split("\n")[0]
    text = re.split(r"\s\d+[.)]\s", text)[0]
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = " ".join(parts[:2]).strip()
    if ":" in out:  # "Here are options: Omelette, Soup" -> "Here are options"
        out = out.split(":")[0]
    out = out.rstrip(" :;,-\u2013\u2014")
    if out and out[-1] not in ".!?":
        out += "."
    return out if len(out) > 1 else ""
