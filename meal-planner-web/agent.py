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
2. When the user wants meal ideas: call find_recipes (pass the ingredients they mention, their goal and the
   meal_type: breakfast, lunch, dinner or several for a day plan), then call show_meal_options with 6 recipe names from the results and pick = the number of meals they asked for (default 3).
3. If the user changes a requirement in the same chat ("don't use what I have", "make it vegetarian",
   "something lighter"), call find_recipes AGAIN with the changed settings (use_inventory=false to ignore the kitchen).
   Only use recipes returned by find_recipes. Never invent recipes or calories.
4. After show_meal_options, reply in 1-2 short sentences only (the app shows the pictures, steps and calories).
   Example: "Here are 6 light dinners using your rice, eggs and spinach!"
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
        self.shown = []  # meals already shown in this chat -> next search shows new ones
        self.last_search = {}  # settings of the last search, kept when the user only changes one thing

    def load(self, chat):
        """Reopen a saved chat: the model continues where it stopped."""
        self.history = chat["messages"]
        self.ui = chat["ui"]
        self.chat_id = chat["id"]
        self.shown = [m["name"] for u in self.ui for m in (u.get("meals") or [])]
        self.last_search = {}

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
        search, found = {}, {}  # arguments and result of the last find_recipes call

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
                if name == "find_recipes":
                    args = search = self._prepare_search(args, text)
                result = tools.run_tool(name, args)
                trace.append({"tool": name, "args": args})
                data = _safe_json(result)
                if name == "find_recipes":
                    found = data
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
        # day plan (breakfast + lunch + dinner): always 2 options per meal, in day order
        meal_of = {r["name"]: r.get("meal") for r in found.get("recipes", [])}
        if len(found.get("meal_types") or []) > 1:
            meals = []
            for t in found["meal_types"]:
                meals += [n for n in last_found if meal_of.get(n) == t][:2]
        if meals and not pick:
            m = re.search(r"\b(\d+)\b", text)
            pick = int(m.group(1)) if m and 0 < int(m.group(1)) <= 6 else 3
        if meals:
            pick = min(pick, len(meals))
            cards = [tools.card(tools.find_recipe(n), tools._split(mentioned), meal_of.get(n)) for n in meals]
            fresh = bool(self.shown) and not set(meals) & set(self.shown)  # follow-up that shows only new meals
            reply = _personal_reply(search, found, cards, fresh)
            self.shown += [n for n in meals if n not in self.shown]
            self.history.append({"role": "assistant", "content": reply})

        memory.add_request(text)
        result = {"reply": reply.strip(), "meals": cards if meals else [],
                  "pick": pick, "trace": trace, "memory_updated": memory_updated,
                  "seconds": round(time.time() - start, 1)}
        # save this conversation so it can be reopened later
        self.ui.append({"role": "user", "text": text})
        self.ui.append({"role": "bot", "text": result["reply"], "meals": result["meals"], "pick": pick,
                        "request": text, "trace": trace, "seconds": result["seconds"]})
        memory.save_chat(self.chat_id, self.history, self.ui)
        return result


IGNORE_KITCHEN = re.compile(r"(don'?t|do not|doesn'?t|ignore|without|no need to|forget)\b[^.?!]{0,30}"
                            r"\b(what i have|what's in my|my (kitchen|fridge|inventory|ingredients)|at home|in stock)")
USE_KITCHEN = re.compile(r"\b(with|from|using|use)\b.{0,20}\b(what i have|my kitchen|my fridge|at home)")


def _prepare_search(self, args, text):
    """Small models forget things: fill in meal type, kitchen setting and already-shown meals from the chat."""
    args = dict(args)
    low = text.lower()
    types = tools.meal_types_in(low)
    if types:  # the user's own words win over the model's guess
        args["meal_type"] = ", ".join(types)
    elif not args.get("meal_type") and self.last_search.get("meal_type"):
        args["meal_type"] = self.last_search["meal_type"]  # "now without my kitchen" keeps "breakfast, lunch, dinner"
    # keep only ingredients the user really wrote now (the model copies them from memory or earlier messages)
    raw = args.get("ingredients") or ""
    raw = raw if isinstance(raw, str) else ", ".join(map(str, raw))
    said = [i.strip() for i in raw.split(",") if i.strip() and any(w in low for w in re.findall(r"[a-z]{3,}", i.lower()))]
    if said:
        args["ingredients"] = ", ".join(said)
    else:
        args.pop("ingredients", None)
    if IGNORE_KITCHEN.search(low):
        args["use_inventory"] = False
        args.pop("ingredients", None)
    elif USE_KITCHEN.search(low) or said:
        args["use_inventory"] = True
    elif "use_inventory" not in args and "use_inventory" in self.last_search:
        args["use_inventory"] = self.last_search["use_inventory"]
    for k in ("diet", "max_calories", "goal"):  # keep the other settings of this chat when the model drops them
        if not args.get(k) and self.last_search.get(k):
            args[k] = self.last_search[k]
    self.last_search = {k: v for k, v in args.items() if k != "avoid"}
    args["avoid"] = ", ".join(self.shown)
    return args


Agent._prepare_search = _prepare_search


def _join(words):
    words = [w for w in words if w]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1] if words else ""


def _personal_reply(search, found, cards, fresh=False):
    """1-2 sentences that say WHY these meals fit this user (built in code: instant and always correct)."""
    p = memory.get_profile()
    goal, diet = found.get("goal") or "", found.get("diet") or ""
    types, budgets, target = found.get("meal_types") or [], found.get("budget_kcal") or {}, found.get("daily_target")
    why = []
    if goal and goal != "maintain":
        why.append(f"your goal to {goal}")
    if diet:
        why.append(f"your {diet} diet")
    if p.get("allergies"):
        why.append("no " + _join(p["allergies"]))
    if len(types) > 1:  # day plan: suggest one combination and add up the calories
        first = {}
        for c in cards:
            first.setdefault(c["meal"], c)
        total = sum(c["calories"] for c in first.values())
        plan = _join([f"{c['name']} for {t} ({c['calories']} kcal)" for t, c in first.items()])
        out = f"A day plan{f' for your {int(target)} kcal target' if target else ''}: {plan} = {total} kcal."
        if target and total <= target:
            out += f" That leaves {int(target - total)} kcal for snacks."
        out += " The other cards are swaps for each meal."
    else:
        t = types[0] if types else "meal"
        adj = "light " if "lose" in goal else "high-protein " if "gain" in goal else ""
        limit = budgets.get(t)
        out = f"{len(cards)} {adj}{t} ideas{f' under {int(limit)} kcal' if limit else ''}"
        out += f" for {_join(why)}." if why else "."
        why = []
    extra = []
    named = set(tools._split(search.get("ingredients") or ""))
    kitchen = set(tools.inventory()) if found.get("used_inventory", True) else set()
    used = sorted({i["item"] for c in cards[:3] for i in c["ingredients"]
                   if tools._norm(i["item"]) in named | kitchen and tools._norm(i["item"]) not in tools.PANTRY_STAPLES})
    if used:
        extra.append(f"the first ones use your {_join(used[:3])}")
    if found.get("used_inventory") is False:
        extra.append("picked without looking at your kitchen")
    if fresh:
        extra.append("all different from the ones I showed before")
    if why:
        extra.append("chosen for " + _join(why))
    extra = [e for e in extra if e]
    if extra:
        out += " " + extra[0][0].upper() + extra[0][1:] + ("; " + "; ".join(extra[1:]) if extra[1:] else "") + "."
    if found.get("message"):
        out += " " + found["message"]
    return out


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
