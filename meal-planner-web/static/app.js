// ChefBot front-end: chat + meal cards + recipe modal + plan view + profile drawer
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const state = { meals: [], pick: 3, selected: [] }; // selected = list of recipe names (in click order)

// ---------- helpers ----------
async function api(url, body) {
  const res = await fetch(url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  return res.json();
}
function photo(meal, cls = "") {
  return meal.image
    ? `<img class="photo ${cls}" src="${meal.image}" alt="${esc(meal.name)}">`
    : `<div class="photo placeholder ${cls}">${meal.emoji}</div>`;
}
function toast(text) {
  const t = $("#toast");
  t.textContent = text;
  t.classList.remove("hidden");
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.add("hidden"), 2600);
}
function show(view) {
  for (const id of ["emptyState", "optionsView", "planView"]) $("#" + id).classList.toggle("hidden", id !== view);
  $("#content").scrollTop = 0;
}

// ---------- chat ----------
function addMsg(role, text, extra = {}) {
  const div = document.createElement("div");
  div.className = `msg ${role}` + (extra.typing ? " typing" : "");
  let html = `<div class="bubble">${esc(text)}</div>`;
  if (extra.trace?.length) {
    html += `<div class="trace">${extra.trace
      .map((t) => `<span class="${t.tool === "update_user_profile" ? "mem" : ""}" title="${esc(JSON.stringify(t.args))}">🔧 ${t.tool}</span>`)
      .join("")}</div>`;
  }
  if (extra.seconds) html += `<div class="meta">${extra.seconds}s</div>`;
  div.innerHTML = html;
  $("#messages").appendChild(div);
  $("#messages").scrollTop = 1e9;
  return div;
}

async function send(text) {
  if (!text.trim()) return;
  $("#suggestions").classList.add("hidden");
  addMsg("user", text);
  $("#input").value = "";
  $("#sendBtn").disabled = true;
  const typing = addMsg("bot", "ChefBot is thinking… 0s", { typing: true });
  const t0 = Date.now();
  const timer = setInterval(() => (typing.querySelector(".bubble").textContent = `ChefBot is thinking… ${Math.round((Date.now() - t0) / 1000)}s`), 1000);
  try {
    const data = await api("/api/chat", { message: text });
    typing.remove();
    addMsg("bot", data.reply || "(no answer)", data);
    if (data.memory_updated) {
      toast("🧠 Profile updated");
      if (!$("#drawer").classList.contains("hidden")) loadProfile();
    }
    if (data.meals?.length) showOptions(data.meals, data.pick || 3, text);
        loadChats();
  } catch (e) {
    typing.remove();
    addMsg("bot", "⚠️ The server did not answer. Is app.py still running?");
  } finally {
    clearInterval(timer);
    $("#sendBtn").disabled = false;
    $("#input").focus();
  }
}

$("#chatForm").addEventListener("submit", (e) => { e.preventDefault(); send($("#input").value); });
$("#suggestions").addEventListener("click", (e) => { if (e.target.tagName === "BUTTON") send(e.target.textContent); });
$("#newChatBtn").addEventListener("click", async () => {
  await api("/api/reset", { scope: "chat" });
  $("#messages").innerHTML = "";
  addMsg("bot", "New conversation started. I still remember your profile 🧠");
  show("emptyState");
    loadChats();
});

// ---------- options grid ----------
function showOptions(meals, pick, request) {
  state.meals = meals;
  state.pick = pick;
  state.selected = [];
  $("#optionsTitle").textContent = `Pick your ${pick} favourite meal${pick > 1 ? "s" : ""}`;
  $("#optionsSub").textContent = `Click a card to select it · open "Steps" to see how to cook it · for: “${request}”`;
  renderGrid();
  show("optionsView");
}

function renderGrid() {
  $("#grid").innerHTML = state.meals
    .map((m) => {
      const idx = state.selected.indexOf(m.name);
      const have = m.ingredients.length - m.missing.length;
      return `
      <div class="card ${idx >= 0 ? "selected" : ""}" data-name="${esc(m.name)}">
        <div class="check">${idx >= 0 ? idx + 1 : ""}</div>
        ${photo(m)}
        <div class="card-body">
          <div class="card-title">${esc(m.name)}</div>
          <div class="stats">
            <span class="stat kcal">🔥 ${m.calories} kcal</span>
            <span class="stat">💪 ${m.protein_g} g</span>
            ${m.time_min ? `<span class="stat">⏱ ${m.time_min} min</span>` : ""}
            <span class="stat ${m.missing.length ? "" : "have"}">🧺 ${have}/${m.ingredients.length} at home</span>
          </div>
          ${m.why?.length ? `<div class="why">💡 ${m.why.map(esc).join(" · ")}</div>` : ""}
          <button class="btn steps-btn" data-steps="${esc(m.name)}">📖 Steps</button>
        </div>
      </div>`;
    })
    .join("");
  updateSelectBar();
}

function toggleSelect(name) {
  const i = state.selected.indexOf(name);
  if (i >= 0) state.selected.splice(i, 1);
  else if (state.selected.length >= state.pick) return toast(`You can pick ${state.pick}. Unselect one first.`);
  else state.selected.push(name);
  renderGrid();
}

function updateSelectBar() {
  const n = state.selected.length;
  $("#selCount").textContent = `${n} / ${state.pick} selected`;
  $("#selThumbs").innerHTML = state.selected.map((s) => `<span>${esc(s)}</span>`).join("");
  $("#planBtn").disabled = n !== state.pick;
}

$("#grid").addEventListener("click", (e) => {
  const stepsBtn = e.target.closest("[data-steps]");
  if (stepsBtn) return openRecipe(stepsBtn.dataset.steps);
  const card = e.target.closest(".card");
  if (card) toggleSelect(card.dataset.name);
});

// ---------- recipe modal ----------
function detailHTML(m, label = "", withCooked = false) {
  return `
    <div class="detail-body">
      ${label ? `<div class="day-label">${label}</div>` : ""}
      <h2>${m.emoji} ${esc(m.name)}</h2>
      <div class="stats" style="justify-content:flex-start">
        <span class="stat kcal">🔥 ${m.calories} kcal</span>
        <span class="stat">💪 ${m.protein_g} g protein</span>
        ${m.time_min ? `<span class="stat">⏱ ${m.time_min} min</span>` : ""}
        ${m.tags.map((t) => `<span class="stat">${esc(t)}</span>`).join("")}
      </div>
      <div class="two-col">
        <div>
          <h3>Ingredients (1 serving)</h3>
          <ul class="ing">${m.ingredients
            .map((i) => `<li><span>${i.qty} ${esc(i.unit)} ${esc(i.item)}</span><span class="tag ${i.have ? "ok" : "buy"}">${i.have ? "✓ have" : "🛒 buy"}</span></li>`)
            .join("")}</ul>
        </div>
        <div>
          <h3>Steps <span class="muted small">(click a step when done)</span></h3>
          <ol class="steps">${m.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>
        </div>
      </div>
      ${withCooked ? `<div class="cooked-row"><button class="btn primary" data-cooked="${esc(m.name)}">🍳 Cooked ✓</button>
        <span class="muted small">removes the ingredients from your kitchen inventory</span></div>` : ""}
    </div>`;
}

function openRecipe(name) {
  const m = state.meals.find((x) => x.name === name);
  if (!m) return;
  const selected = state.selected.includes(name);
  $("#modalBody").innerHTML = `
    <div class="detail">${photo(m)}${detailHTML(m)}
      <div class="detail-body" style="padding-top:0">
        <div class="modal-actions"><button class="btn primary" id="modalSelect">${selected ? "Unselect this meal" : "✓ Select this meal"}</button></div>
      </div>
    </div>`;
  $("#modalSelect").onclick = () => { toggleSelect(name); closeModal(); };
  $("#modal").classList.remove("hidden");
}
function closeModal() { $("#modal").classList.add("hidden"); }
$("#closeModal").onclick = closeModal;
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); $("#drawer").classList.add("hidden"); } });
document.addEventListener("click", (e) => { if (e.target.matches(".steps li")) e.target.classList.toggle("done"); });

// ---------- plan view ----------
$("#planBtn").addEventListener("click", async () => {
  const plan = await api("/api/plan", { meals: state.selected });
  const c = plan.calories;
  let budget = "";
  if (plan.daily_target) {
    const perMeal = Math.round(plan.daily_target * 0.35);
    const ok = c.average_per_meal <= perMeal;
    budget = `<div class="sum-box"><span class="muted">Dinner budget</span><b>${perMeal} kcal</b>
      <span class="small" style="color:${ok ? "var(--green)" : "#b3261e"}">${ok ? "✓ within your target" : "⚠ above your target"}</span></div>`;
  }
  $("#planSummary").innerHTML = `
    <div class="sum-box"><span class="muted">Total</span><b>${c.total_calories} kcal</b><span class="small muted">for ${plan.meals.length} meals</span></div>
    <div class="sum-box"><span class="muted">Average per meal</span><b>${c.average_per_meal} kcal</b><span class="small muted">${c.total_protein_g} g protein in total</span></div>
    ${budget}
    <div class="sum-box shop"><span class="muted">🛒 Shopping list</span>
      ${plan.shopping.length
        ? `<ul>${plan.shopping.map((s) => `<li>${s.buy} ${esc(s.unit)} ${esc(s.item)}</li>`).join("")}</ul>`
        : `<b style="font-size:16px;color:var(--green)">You have everything ✓</b>`}
    </div>`;
  $("#planMeals").innerHTML = plan.meals
    .map((m, i) => `<div class="plan-meal">${photo(m)}${detailHTML(m, `Meal ${i + 1}`, true)}</div>`)
    .join("");
  show("planView");
  toast("🧠 Saved your choice to memory");
});
$("#backBtn").addEventListener("click", () => show("optionsView"));

// B5: "Cooked" -> subtract the recipe's ingredients from the inventory
$("#planMeals").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-cooked]");
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  btn.textContent = "Updating…";
  try {
    const res = await api("/api/cooked", { meal: btn.dataset.cooked });
    if (!res.ok) throw new Error(res.error || "failed");
    btn.textContent = "✓ Cooked";
    btn.classList.remove("primary");
    btn.classList.add("cooked");
    toast(`🧺 Inventory updated after cooking ${btn.dataset.cooked}`);
    if (!$("#drawer").classList.contains("hidden")) loadProfile();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "🍳 Cooked ✓";
    toast(`⚠️ ${err.message}`);
  }
});

// ---------- profile drawer ----------
async function loadProfile() {
  const { profile, history, inventory } = await api("/api/profile");
  const f = $("#profileForm");
  for (const el of f.elements) {
    if (!el.name) continue;
    const v = profile[el.name];
    el.value = Array.isArray(v) ? v.join(", ") : v ?? "";
  }
  $("#updatedAt").textContent = profile.updated_at ? `Last updated ${profile.updated_at}` : "";
  $("#histRequests").innerHTML = history.requests.slice(-6).reverse().map((r) => `<li>${esc(r.text)} <i>(${r.date})</i></li>`).join("") || "<li>nothing yet</li>";
  $("#histChosen").innerHTML = history.chosen.slice(-5).reverse().map((c) => `<li>${esc(c.meals.join(", "))} <i>(${c.date})</i></li>`).join("") || "<li>nothing yet</li>";
  $("#inventory").innerHTML = Object.entries(inventory).map(([k, v]) => `<span>${esc(k)} · ${v.qty} ${esc(v.unit)}</span>`).join("");
}
$("#profileBtn").onclick = () => { loadProfile(); $("#drawer").classList.remove("hidden"); };
$("#closeDrawer").onclick = () => $("#drawer").classList.add("hidden");
$("#profileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = Object.fromEntries(new FormData(e.target));
  const list = (s) => s.split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);
  await api("/api/profile", {
    name: fd.name || null, goal: fd.goal || null, diet: fd.diet || null,
    daily_calorie_target: fd.daily_calorie_target ? Number(fd.daily_calorie_target) : null,
    allergies: list(fd.allergies), dislikes: list(fd.dislikes), likes: list(fd.likes),
  });
  toast("🧠 Profile saved");
  loadProfile();
});
$("#resetAll").onclick = async () => {
  if (!confirm("Erase the profile, history and inventory changes?")) return;
  await api("/api/reset", { scope: "all" });
  loadProfile();
  toast("Memory reset");
};

// ---------- users: welcome screen + log out ----------
async function checkUser() {
  const info = await api("/api/user");
  if (info.current) return startAs(info.current, info.profile);
  $("#welcomeUsers").innerHTML = (info.users || [])
    .map((u) => `<button class="btn" data-user="${esc(u)}">👤 ${esc(u)}</button>`).join("");
  $("#welcome").classList.remove("hidden");
  $("#welcomeName").focus();
}
async function login(name) {
  if (!name.trim()) return toast("Type your name first");
  const res = await api("/api/user", { name: name.trim() });
  if (res.error) return toast(`⚠️ ${res.error}`);
  startAs(res.current || name.trim(), res.profile);
}
async function startAs(name, p = {}) {
  await api("/api/reset", { scope: "chat" }); // always start with a fresh chat
  $("#welcome").classList.add("hidden");
  $("#whoami").textContent = `👤 ${name}`;
  $("#messages").innerHTML = "";
  const known = [p.goal && `goal: ${p.goal}`, p.allergies?.length && `allergies: ${p.allergies.join(", ")}`, p.diet && `diet: ${p.diet}`].filter(Boolean);
  addMsg("bot", known.length ? `Welcome back ${name}! I remember your ${known.join(" · ")} 🧠` : `Hi ${name}! Tell me your goal and what you have at home.`);
  $("#suggestions").classList.remove("hidden");
  show("emptyState");
  loadChats();
}
$("#welcomeUsers").addEventListener("click", (e) => { const b = e.target.closest("[data-user]"); if (b) login(b.dataset.user); });
$("#welcomeForm").addEventListener("submit", (e) => { e.preventDefault(); login($("#welcomeName").value); });
$("#logoutBtn").addEventListener("click", async () => {
  await api("/api/logout", {});
  $("#welcomeName").value = "";
  $("#drawer").classList.add("hidden");
  checkUser();
});

// ---------- saved chats (sidebar) ----------
async function loadChats() {
  const { chats, current } = await api("/api/chats");
  $("#chatList").innerHTML = chats.length
    ? chats.map((c) => `
      <div class="chat-item ${c.id === current ? "active" : ""}" data-chat="${c.id}">
        <span>${esc(c.title)}<small>${esc(c.updated)}</small></span>
        <span class="chat-actions">
          <button data-rename="${c.id}" title="Rename">✏️</button>
          <button data-delete="${c.id}" title="Delete">🗑</button>
        </span>
      </div>`).join("")
    : `<p class="muted small">No saved chats yet</p>`;
}
$("#chatList").addEventListener("click", async (e) => {
  const ren = e.target.closest("[data-rename]");
  if (ren) {
    const title = prompt("New name for this chat:");
    if (title && title.trim()) await api(`/api/chats/${ren.dataset.rename}/rename`, { title });
    return loadChats();
  }
  const del = e.target.closest("[data-delete]");
  if (del) {
    if (!confirm("Delete this chat?")) return;
    const wasOpen = del.closest(".chat-item").classList.contains("active");
    await api(`/api/chats/${del.dataset.delete}/delete`, {});
    if (wasOpen) {
      $("#messages").innerHTML = "";
      addMsg("bot", "Chat deleted. Ask me something new 🙂");
      show("emptyState");
    }
    return loadChats();
  }
  const b = e.target.closest("[data-chat]");
  if (!b) return;
  const chat = await api(`/api/chats/${b.dataset.chat}`);
  if (chat.error) return toast("⚠️ Chat not found");
  $("#messages").innerHTML = "";
  $("#suggestions").classList.add("hidden");
  let last = null;
  for (const m of chat.ui) {
    addMsg(m.role, m.text, m);
    if (m.meals?.length) last = m;
  }
  if (last) showOptions(last.meals, last.pick || 3, last.request || ""); else show("emptyState");
  loadChats();
});

checkUser();

// ---------- model status ----------
api("/api/status").then((s) => {
  const p = $("#modelStatus");
  p.textContent = s.ok ? `● ${s.model}` : `✕ ${s.model} not found`;
  p.className = "pill " + (s.ok ? "ok" : "bad");
});
