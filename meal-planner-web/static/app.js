// ChefBot front-end: chat + meal cards + recipe modal + profile drawer
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const state = { meals: [], favorites: [] };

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
  for (const id of ["emptyState", "optionsView", "progressView"]) $("#" + id).classList.toggle("hidden", id !== view);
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
    if (data.meals?.length) showOptions(data.meals, text);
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
function showOptions(meals, request) {
  state.meals = meals;
  $("#optionsTitle").textContent = `${meals.length} meal idea${meals.length > 1 ? "s" : ""} for you`;
  $("#optionsSub").textContent = `Click a card to see how to cook it · for: “${request}”`;
  renderGrid();
  show("optionsView");
}

function renderGrid() {
  $("#grid").innerHTML = state.meals
    .map((m) => {
      const have = m.ingredients.length - m.missing.length;
      return `
      <div class="card" data-name="${esc(m.name)}">
        <button class="fav-btn" data-fav="${esc(m.name)}" title="Favourite">${state.favorites.includes(m.name) ? "❤️" : "🤍"}</button>      
        ${photo(m)}
        <div class="card-body">
          ${m.meal ? `<div class="meal-label">${esc(m.meal)}</div>` : ""}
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
}

$("#grid").addEventListener("click", (e) => {
  const favBtn = e.target.closest("[data-fav]");
  if (favBtn) return toggleFav(favBtn.dataset.fav);
  const stepsBtn = e.target.closest("[data-steps]");
  if (stepsBtn) return openRecipe(stepsBtn.dataset.steps);
  const card = e.target.closest(".card");
  if (card) openRecipe(card.dataset.name);
});

// ---------- recipe modal ----------
function detailHTML(m) {
  return `
    <div class="detail-body">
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
    </div>`;
}

async function openRecipe(name) {
  const m = state.meals.find((x) => x.name === name) || (await api(`/api/recipe/${encodeURIComponent(name)}`));
  if (!m || m.error) return;
  const fav = state.favorites.includes(m.name);
  $("#modalBody").innerHTML = `
    <div class="detail">${photo(m)}${detailHTML(m)}
      <div class="detail-body" style="padding-top:0">
        <div class="modal-actions"><button class="btn" data-fav="${esc(m.name)}">${fav ? "❤️ In your favourites" : "🤍 Add to favourites"}</button></div>
      </div>
    </div>`;
  $("#modal").classList.remove("hidden");
}
async function toggleFav(name) {
  const res = await api("/api/favorites", { name });
  if (res.error) return toast(`⚠️ ${res.error}`);
  const added = res.favorites.includes(name);
  state.favorites = res.favorites;
  toast(added ? "❤️ Added to favourites" : "Removed from favourites");
  renderGrid();
  const modalBtn = $("#modalBody [data-fav]");
  if (modalBtn) modalBtn.textContent = added ? "❤️ In your favourites" : "🤍 Add to favourites";
  if (!$("#drawer").classList.contains("hidden")) loadProfile();
}
$("#modalBody").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fav]");
  if (b) toggleFav(b.dataset.fav);
});
$("#favList").addEventListener("click", (e) => {
  const a = e.target.closest("[data-open-fav]");
  if (a) { e.preventDefault(); openRecipe(a.dataset.openFav); }
});
function closeModal() { $("#modal").classList.add("hidden"); }
$("#closeModal").onclick = closeModal;
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); $("#drawer").classList.add("hidden"); } });
document.addEventListener("click", (e) => { if (e.target.matches(".steps li")) e.target.classList.toggle("done"); });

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
  state.favorites = (await api("/api/favorites")).favorites;
  $("#favList").innerHTML = state.favorites.map((n) => `<li><a href="#" data-open-fav="${esc(n)}">${esc(n)}</a></li>`).join("") || "<li>No favourites yet. Tap 🤍 on a meal card.</li>";  $("#inventory").innerHTML = Object.entries(inventory).map(([k, v]) => `<span>${esc(k)} · ${v.qty} ${esc(v.unit)}</span>`).join("");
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
  state.favorites = (await api("/api/favorites")).favorites;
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
  if (last) showOptions(last.meals, last.request || ""); else show("emptyState");
  loadChats();
});

checkUser();

// ---------- weight progress (weekly / monthly / yearly) ----------
const progress = { weights: [], range: "week" };
const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function periodKey(dateStr, range) {
  if (range === "year") return dateStr.slice(0, 4);
  if (range === "month") return dateStr.slice(0, 7);
  const d = new Date(dateStr + "T00:00:00");
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); // back to the Monday of that week
  return ymd(d);
}
function periodLabel(key, range) {
  if (range === "year") return key;
  const d = new Date((range === "month" ? key + "-01" : key) + "T00:00:00");
  return range === "month"
    ? d.toLocaleDateString("en-GB", { month: "short", year: "numeric" })
    : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}
function grouped(range) {
  // one point per week/month/year = the average of the weigh-ins in it
  const groups = {};
  for (const w of progress.weights) (groups[periodKey(w.date, range)] ??= []).push(w.kg);
  return Object.keys(groups).sort().map((k) => ({
    label: periodLabel(k, range),
    kg: +(groups[k].reduce((a, b) => a + b, 0) / groups[k].length).toFixed(1),
  }));
}

function drawChart(points) {
  const box = $("#weightChart");
  if (points.length < 2) {
    const unit = { week: "week", month: "month", year: "year" }[progress.range];
    box.innerHTML = `<p class="muted chart-empty">${points.length
      ? `Only 1 ${unit} of data so far. The line appears from 2 ${unit}s.`
      : "No weigh-ins yet. Add your first one above."}</p>`;
    return;
  }
  const W = 720, H = 260, P = { l: 44, r: 16, t: 16, b: 34 };
  const kgs = points.map((p) => p.kg);
  let min = Math.min(...kgs), max = Math.max(...kgs);
  const pad = Math.max(0.5, (max - min) * 0.15);
  min -= pad; max += pad;
  const x = (i) => P.l + (i * (W - P.l - P.r)) / (points.length - 1);
  const y = (kg) => P.t + ((max - kg) * (H - P.t - P.b)) / (max - min);
  const ticks = [0, 1, 2, 3].map((i) => min + ((max - min) * i) / 3);
  const line = points.map((p, i) => `${x(i)},${y(p.kg)}`).join(" ");
  const area = `${x(0)},${H - P.b} ${line} ${x(points.length - 1)},${H - P.b}`;
  const every = Math.ceil(points.length / 8); // don't crowd the date labels
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="chart">
    ${ticks.map((t) => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" class="grid-line"/>
      <text x="${P.l - 8}" y="${y(t) + 4}" class="axis" text-anchor="end">${t.toFixed(1)}</text>`).join("")}
    <polygon points="${area}" class="area"/>
    <polyline points="${line}" class="line"/>
    ${points.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.kg)}" r="4.5" class="dot"><title>${esc(p.label)}: ${p.kg} kg</title></circle>
      ${i % every === 0 || i === points.length - 1 ? `<text x="${x(i)}" y="${H - 10}" class="axis" text-anchor="middle">${esc(p.label)}</text>` : ""}`).join("")}
  </svg>`;
}

function renderProgress() {
  const w = progress.weights;
  for (const b of $("#rangeTabs").children) b.classList.toggle("active", b.dataset.range === progress.range);
  drawChart(grouped(progress.range).slice(progress.range === "year" ? 0 : -12)); // last 12 weeks / 12 months
  if (w.length) {
    const first = w[0], last = w[w.length - 1], diff = +(last.kg - first.kg).toFixed(1);
    $("#progressStats").innerHTML = `
      <div class="sum-box"><span class="muted">Start</span><b>${first.kg} kg</b><span class="small muted">${first.date}</span></div>
      <div class="sum-box"><span class="muted">Now</span><b>${last.kg} kg</b><span class="small muted">${last.date}</span></div>
      <div class="sum-box"><span class="muted">Change</span><b>${diff > 0 ? "+" : ""}${diff} kg</b><span class="small muted">over ${w.length} weigh-ins</span></div>`;
  } else $("#progressStats").innerHTML = "";
  $("#weightList").innerHTML = [...w].reverse()
    .map((e) => `<li><span>${e.date}</span><b>${e.kg} kg</b><button class="close" data-del-weight="${e.date}" title="Delete">✕</button></li>`)
    .join("");
}

async function openProgress() {
  progress.weights = (await api("/api/weights")).weights;
  $("#weightDate").value = ymd(new Date());
  $("#weightDate").max = ymd(new Date());
  renderProgress();
  show("progressView");
}
$("#progressBtn").onclick = openProgress;
$("#rangeTabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-range]");
  if (b) { progress.range = b.dataset.range; renderProgress(); }
});
$("#weightForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await api("/api/weights", { date: $("#weightDate").value, kg: Number($("#weightKg").value) });
  if (res.error) return toast(`⚠️ ${res.error}`);
  progress.weights = res.weights;
  $("#weightKg").value = "";
  renderProgress();
  toast("📈 Weight saved");
});
$("#weightList").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-del-weight]");
  if (!b || !confirm(`Delete the weigh-in of ${b.dataset.delWeight}?`)) return;
  progress.weights = (await api("/api/weights/delete", { date: b.dataset.delWeight })).weights;
  renderProgress();
});

// ---------- model status ----------
api("/api/status").then((s) => {
  const p = $("#modelStatus");
  p.textContent = s.ok ? `● ${s.model}` : `✕ ${s.model} not found`;
  p.className = "pill " + (s.ok ? "ok" : "bad");
});
