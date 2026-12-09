"use strict";
const $ = selector => document.querySelector(selector);
const STAGES = ["Spec", "Ready", "Building", "Checks", "Validation", "Done"];
const MOVES = {Spec:["Ready"], Ready:["Building"], Building:["Checks"], Checks:["Validation","Building"], Validation:["Done","Building"], Done:[]};
let dragCard = null; // {id, stage} of the card currently being dragged; read by column dragover to decide a legal highlight.
const state = {boardView:"kanban", visibleCount:0, deadlineFilter:"", collapsed:{}, calendar:null, directory:{}, selectedCard:null, prereqOpen:false, projects:[], chatProjectId:null, projectEdit:null, deletion:null, cards:[], people:[], peopleReady:false, selected:null, opener:null, detailsVersion:0, loadVersion:0, history:[], chatBusy:false, chatId:crypto.randomUUID(), proposal:null, proposalSelection:{selected:[],edits:{}}, lastCreated:[], threadId:null, threadVersion:0, threadBusy:false, selectedPRD:null, briefEdit:null, briefs:[], briefSource:"Pasted brief", authEpoch:0, user:null, authMode:"login", inviteToken:null, useKnowledge:false, useAgent:false, knowledgeDocs:[], knowledgePending:[], knowledgeBusy:false, knowledgeReview:null, projectSkills:null, teams:[], teamEdit:null, teamDirectory:{view:"people", layout:"grid", teamFilter:null, query:""}, peopleBoard:null, skillsEditor:null, savedTeams:[], workplace:[], notifications:{items:[], total:0}, triage:{}, reviews:[], reviewing:[], boardRole:null, squadEdit:null, inviteBoard:null, inviteSelection:{users:new Set(), teams:new Set()}, meTabs:{}, reg:{step:1, skills:[], avatar:"", username:"", available:null}};

/* Colour theme — a persisted UI preference (auto | light | dark). "auto" follows
   the OS via CSS prefers-color-scheme; light/dark force [data-theme] on <html>.
   Theme choice is a UI setting, not board data, so localStorage is the right home
   (the app still keeps all board data on the server, never in localStorage). */
const THEME_KEY = "zero-magic-theme";
function applyTheme(pref) {
  const root = document.documentElement;
  if (pref === "auto") root.removeAttribute("data-theme"); else root.setAttribute("data-theme", pref);
  root.style.colorScheme = pref === "dark" ? "dark" : pref === "light" ? "light" : "";
  for (const b of document.querySelectorAll(".theme-toggle [data-theme-pref]"))
    b.setAttribute("aria-pressed", String(b.dataset.themePref === pref));
}
function initTheme() {
  applyTheme(localStorage.getItem(THEME_KEY) || "auto");
  for (const b of document.querySelectorAll(".theme-toggle [data-theme-pref]"))
    b.addEventListener("click", () => { const p = b.dataset.themePref; localStorage.setItem(THEME_KEY, p); applyTheme(p); });
}
function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}
function button(text, className = "button-quiet") {
  const el = node("button", className, text); el.type = "button"; return el;
}
// Four states every screen has (design.md / week 5 deck): data, empty, loading, error.
// Callers replace the container with whichever state applies.
function stateView(el, kind, message, retry) {
  el.replaceChildren();
  if (kind === "empty") {
    el.append(node("p","state-empty", message || "Nothing here yet."));
  } else if (kind === "loading") {
    const box = node("div","state-loading");
    box.setAttribute("role","status"); box.setAttribute("aria-live","polite");
    box.append(node("span","skeleton-line"),node("span","skeleton-line short"),node("span","muted small", message || "Loading…"));
    el.append(box);
  } else if (kind === "error") {
    const box = node("div","state-error");
    box.setAttribute("role","alert");
    box.append(node("p","", message || "Something went wrong."));
    if (retry) { const b = button("Try again","button-quiet"); b.addEventListener("click", retry); box.append(b); }
    el.append(box);
  }
  return el;
}
function setDirection(dir) {
  const root = document.documentElement;
  root.dir = dir;
  root.setAttribute("lang", dir === "rtl" ? "fa" : "en");
  for (const b of document.querySelectorAll("[data-dir]")) b.setAttribute("aria-pressed", b.dataset.dir === dir ? "true" : "false");
  try { localStorage.setItem("zm-dir", dir); } catch (e) {}
  // The calendar follows the reading system: Persian shows the Jalali month.
  if (state.calendar) syncCalendarSystem();
  if (state.boardView === "calendar" && $("#board-calendar")) renderCalendar();
}
for (const b of document.querySelectorAll("[data-dir]"))
  b.addEventListener("click", () => setDirection(b.dataset.dir));
try { const saved = localStorage.getItem("zm-dir"); if (saved === "rtl" || saved === "ltr") setDirection(saved); } catch (e) {}
setDirection(document.documentElement.dir || "ltr");
// The star collapses the sidebar to nothing and back; state survives reloads.
function setNavCollapsed(collapsed) {
  $("#workspace").classList.toggle("nav-collapsed", collapsed);
  $("#nav-open").hidden = !collapsed;
  $("#nav-collapse").setAttribute("aria-expanded", collapsed ? "false" : "true");
  try { localStorage.setItem("zm-nav", collapsed ? "1" : ""); } catch (e) {}
}
$("#nav-collapse").addEventListener("click", () => setNavCollapsed(true));
$("#nav-open").addEventListener("click", () => {
  setNavCollapsed(false);
  const first = $(".nav-view"); if (first) first.focus();
});
try { if (localStorage.getItem("zm-nav") === "1") setNavCollapsed(true); } catch (e) {}
// User-provided text is laid out in its own direction without flipping the UI.
function notify(target, text = "", error = false) {
  const el = typeof target === "string" ? $(target) : target;
  el.textContent = text; el.classList.toggle("error", error);
}

// ---- Floating toast stack -------------------------------------------------
// The board's only error surface. Raw "HTTP 409: ..." is never shown verbatim:
// a human title, the server's sentence, and clickable #12 card links. Warnings
// and errors persist until dismissed (actionable); successes fade on their own.
const TOAST_LABEL = {error:"Something went wrong", warning:"Heads up", success:"Saved", info:"Zero Magic"};
function toastTitleFor(message, kind) {
  if (/prerequisite/i.test(message)) return "Prerequisite cards incomplete";
  if (/cannot move card/i.test(message)) return "That move isn't allowed";
  return TOAST_LABEL[kind] || TOAST_LABEL.info;
}
function toast(title, body = "", kind = "info", options = {}) {
  const stack = $("#toasts"); if (!stack) return null;
  const card = node("div", "toast toast-" + kind);
  card.setAttribute("role", kind === "error" || kind === "warning" ? "alert" : "status");
  const copy = node("div", "toast-copy");
  copy.append(node("strong", "toast-title", title));
  if (body) {
    const p = node("p", "toast-body");
    // "#43" becomes a real link that opens the card.
    for (const part of String(body).split(/(#\d+)/g)) {
      if (/^#\d+$/.test(part)) {
        const id = Number(part.slice(1));
        const link = button(part, "toast-link");
        link.title = "Open card #" + id;
        link.addEventListener("click", () => {
          dismiss();
          openCard(id, link).catch(error => toastError(error.message));
        });
        p.append(link);
      } else if (part) p.append(document.createTextNode(part));
    }
    copy.append(p);
  }
  const close = button("×", "toast-close");
  close.setAttribute("aria-label", "Dismiss message");
  let timer = null;
  const dismiss = () => {
    clearTimeout(timer);
    if (card.classList.contains("leaving")) return;
    card.classList.add("leaving");
    setTimeout(() => card.remove(), 180);
  };
  close.addEventListener("click", dismiss);
  card.append(node("span", "toast-stripe"), copy, close);
  stack.append(card);
  const persistent = options.persistent ?? (kind === "error" || kind === "warning");
  if (!persistent) timer = setTimeout(dismiss, options.timeout || 4200);
  return card;
}
function toastError(message, options = {}) {
  const clean = String(message || "").replace(/^HTTP \d+:\s*/, "");
  // A modal dialog paints in the top layer, above the fixed toast stack, so a
  // failure raised while the drawer is open is mirrored inline where it is read.
  const drawer = $("#card-drawer");
  if (drawer?.open) notify("#detail-message", clean, true);
  return toast(toastTitleFor(clean, "error"), clean, "warning", options);
}
function toastSuccess(message, options = {}) {
  const clean = String(message || "").replace(/^HTTP \d+:\s*/, "");
  return toast("Saved", clean, "success", {timeout: 2600, persistent: false, ...options});
}
async function api(path, options = {}) {
  const epoch=state.authEpoch;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), path.endsWith("/knowledge/embed") ? 600000 : (path.includes("/assistant/chat") || path.endsWith("/breakdown")) ? 135000 : 20000);
  try {
    const response = await fetch(path, {cache:"no-store", credentials:"same-origin", ...options, signal:controller.signal});
    const raw = response.status === 204 ? "" : await response.text();
    let data;
    try { data = raw ? JSON.parse(raw) : null; } catch { data = null; }
    if (!response.ok) {
      if (response.status === 401 && !path.startsWith("/api/v1/auth/")) expireSession();
      let detail = data?.detail;
      if (Array.isArray(detail)) detail = detail.map(e => `${e.loc?.slice(1).join(".") || "Input"}: ${e.msg}`).join("; ");
      if (typeof detail !== "string") detail = "The server could not complete the request.";
      throw new Error(`HTTP ${response.status}: ${detail}`);
    }
    if(epoch!==state.authEpoch)throw new Error("Your session changed. Please try again.");
    if (raw && data === null) throw new Error("The server returned an unexpected response. Check your API route.");
    return data;
  } catch(error) {
    if (error.name === "AbortError") throw new Error("The request timed out. Please try again.");
    if (error instanceof TypeError) throw new Error("Cannot reach the server. Check that FastAPI is running.");
    throw error;
  } finally { clearTimeout(timer); }
}
const json = (method, body) => ({method, headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
async function action(control, target, work) {
  control.disabled = true; notify(target);
  try { await work(); } catch(error) { notify(target, error.message, true); }
  finally { control.disabled = false; }
}
function showDialog(dialog, opener) {
  if (opener) dialog._opener = opener;
  if (!dialog.open) dialog.showModal();
}
function closeDialog(dialog) {
  if(dialog.id==="brief-dialog" && state.briefBusy)return;
  if(dialog.id==="project-delete-dialog" && state.deleting)return;
  if(dialog.id==="knowledge-dialog" && state.knowledgeBusy)return;
  if(dialog.id==="brief-dialog" && state.briefDirty && !confirm("Close without saving these brief edits?"))return;
  if (dialog.querySelector(".inline-editor [type=submit]:disabled")) return;
  if (dialog.querySelector(".inline-editor") && !confirm("Discard the unsaved field edit?")) return;
  if (dialog.id === "card-drawer") { clearTimeout(state.runsTimer); state.detailsVersion++; state.selected = null; state.selectedCard = null; state.threadId = null; state.threadVersion++; state.prereqOpen = false; }
  dialog.close();
  const opener = dialog._opener;
  if (opener?.isConnected) opener.focus();
  else $("#new-card").focus();
}
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.querySelectorAll("[data-close]").forEach(el => el.addEventListener("click", () => closeDialog(dialog)));
  dialog.addEventListener("cancel", event => {event.preventDefault(); closeDialog(dialog);});
  dialog.addEventListener("click", event => {
    if (event.target !== dialog) return;
    const r = dialog.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) closeDialog(dialog);
  });
}
function initials(name) { return name.split(/\s+/).slice(0,2).map(s => s[0]).join("").toUpperCase(); }
function kpiNode(n, label, attention, icon) {
  const kpi = node("div","kpi" + (attention ? " kpi-attention" : ""));
  if (icon) kpi.append(node("span","kpi-ico", icon));
  kpi.append(node("b","",String(n)), node("span","",label));
  return kpi;
}
// Generated-avatar policy (design.md): initials + at most one palette tint.
const PALETTE = ["indigo","blue","teal","green","amber","orange","pink","purple"];
function personById(id) { return state.people.find(p => String(p.id) === String(id)) || null; }
function selfPerson() { return personById(state.user?.person_id); }
function avatarClass(person, base) {
  const b = base || "avatar";
  return person && person.avatar_color ? b + " avatar-" + person.avatar_color : b;
}
function avatarNode(person, name) { return node("span", avatarClass(person), initials(name)); }
function assigneeName(card) {
  const a = card.assignee;
  if (!a) return "Unassigned";
  const person = state.people.find(p => String(p.id) === String(a.identifier));
  return person?.name || `Assigned: ${a.identifier}`;
}
function upsert(card) {
  const i = state.cards.findIndex(c => c.id === card.id);
  if (i < 0) state.cards.push(card); else state.cards[i] = {...state.cards[i],...card};
  renderBoard();
}
// Drag-and-drop just calls the same validated stage endpoint the details dialog uses,
// so illegal transitions and the Building prerequisite guard are still enforced by the
// server (409). On success we re-render from the server's response; on failure the board
// stays put and the message explains why.
async function moveCardStage(id, stage) {
  try {
    const updated = await api(`/api/v1/cards/${id}/stage`, json("PATCH", {stage}));
    state.loadVersion++; upsert(updated);
    toastSuccess(`Card #${id} moved to ${updated.stage}.`);
  } catch (error) {
    toastError(error.message);
  }
}
async function loadTriage() {
  // Private to this account; an empty map is correct before any triage rows exist.
  try {
    const data = await api("/api/v1/cards/user-state");
    state.triage = {};
    for (const item of data.items || []) state.triage[String(item.card_id)] = item;
  } catch (error) { state.triage = {}; }
}
async function loadBoard() {
  const version = ++state.loadVersion;
  const [cards] = await Promise.all([api("/api/v1/cards"), loadTriage()]);
  if (version !== state.loadVersion) return;
  state.cards = cards; renderBoard();
}
async function loadPeople() {
  state.people = await api("/api/v1/people"); state.peopleReady = true;
  if(state.user){
    const self=selfPerson();
    if(self){state.user.name=self.name;$("#account-open").replaceChildren(avatarNode(self,self.name),node("span","account-name",self.name));
      $("#account-description").textContent=`${self.name} · @${state.user.username}${state.user.is_admin ? " · Workspace owner" : ""}`;}
  }
  renderPersonFilter(); renderBoard(); renderAccountProfile();
  const selected = state.cards.find(c => c.id === state.selected);
  if (selected) renderAssignee(selected);
}
// Best-effort @handles for other people. The global lookup is owner-only, so a
// member's board simply falls back to names; the owner's board shows @handles.
async function loadDirectory() {
  state.directory = {};
  if (!state.user?.is_admin) return;
  try {
    const result = await api("/api/v1/auth/directory?limit=50");
    for (const entry of result.handles || []) {
      const person = state.people.find(p => p.name === entry.name);
      if (person) state.directory[person.id] = entry.username;
    }
  } catch (e) { /* not fatal: names still render */ }
}
async function loadWorkplaceDirectory() {
  const data = await api("/api/v1/directory");
  state.workplace = data.people || [];
}
async function loadSavedTeams() {
  const data = await api("/api/v1/teams");
  state.savedTeams = data.teams || [];
}
async function loadNotifications() {
  try {
    const data = await api("/api/v1/notifications");
    state.notifications = data;
  } catch (error) {
    state.notifications = {items: [], total: 0};
  }
  updateNotifyBadge();
}
function updateNotifyBadge() {
  const badge = $("#notify-count");
  if (!badge) return;
  const total = state.notifications?.total || 0;
  badge.textContent = String(total);
  badge.hidden = total === 0;
}
function renderAccountProfile() {
  const box = $("#account-profile"); if (!box) return;
  const self = selfPerson();
  if (!self || !state.user) return;
  box.replaceChildren();
  const head = node("div","profile-head");
  const id = node("div","profile-id");
  id.append(node("h3","",self.name),
    node("p","muted small",`@${state.user.username}${state.user.is_admin ? " · Workspace owner" : " · Teammate"}`));
  head.append(node("span",avatarClass(self)+" avatar-lg",initials(self.name)), id);
  box.append(head);
  const mine = state.cards.filter(c => c.assignee && String(c.assignee.identifier) === String(self.id));
  if (mine.length) {
    const counts = {};
    for (const c of mine) counts[c.stage] = (counts[c.stage] || 0) + 1;
    box.append(node("p","muted small","On the board: " + STAGES.filter(s => counts[s]).map(s => `${counts[s]} in ${s}`).join(" · ")));
  } else box.append(node("p","muted small","No cards assigned to you yet."));
  // Fill the editable form without stomping the field the user is typing in.
  const active = document.activeElement;
  if (active !== $("#account-name")) $("#account-name").value = self.name;
  $("#account-username").value = "@" + state.user.username;
  if (active !== $("#account-skills")) $("#account-skills").value = (self.skills || []).join(", ");
  if (active !== $("#account-responsibility")) $("#account-responsibility").value = self.responsibility || "";
  renderAccountSkillChips();
  renderAccountAvatarPicker(self);
}
function renderAccountSkillChips() {
  const box = $("#account-skill-chips"); if (!box) return;
  const skills = $("#account-skills").value.split(",").map(v => v.trim()).filter(Boolean).slice(0, 30);
  box.replaceChildren();
  for (const skill of skills) box.append(node("span","skill-chip",skill));
  if (!skills.length) box.append(node("span","muted small","No skills yet."));
}
function renderAccountAvatarPicker(self) {
  const box = $("#account-avatar-picker"); if (!box) return;
  box.replaceChildren();
  const field = document.createElement("fieldset"); field.className = "avatar-picker";
  const legend = document.createElement("legend"); legend.textContent = "Avatar colour"; field.append(legend);
  const row = node("div","color-row");
  const swatch = (cls, label, active, pick) => {
    const b = button("", "color-swatch " + cls);
    b.title = label; b.setAttribute("aria-label", label);
    b.setAttribute("aria-pressed", active ? "true" : "false");
    b.addEventListener("click", () => saveAvatarColor(pick));
    return b;
  };
  row.append(swatch("swatch-none","Default colour", !self.avatar_color, ""));
  for (const name of PALETTE) row.append(swatch("swatch-"+name, name+" colour", self.avatar_color === name, name));
  field.append(row); box.append(field);
}
function accountPayload(overrides = {}) {
  const self = selfPerson(); if (!self) return null;
  // PersonInput replaces the whole record: always resend every profile field.
  return {name:self.name, skills:self.skills, responsibility:self.responsibility,
          job_title:self.job_title || "", contact:self.contact || "", status:self.status || "",
          away:!!self.away, avatar_color:self.avatar_color || "", ...overrides};
}
async function saveAvatarColor(color) {
  const self = selfPerson(); if (!self) return;
  try {
    const updated = await api(`/api/v1/people/${self.id}`, json("PUT", accountPayload({avatar_color:color})));
    state.people = state.people.map(p => p.id === updated.id ? updated : p);
    renderAccountProfile(); renderBoard();
    notify("#account-message", color ? `Avatar colour set to ${color}.` : "Avatar colour reset to default.");
  } catch (e) { notify("#account-message", e.message, true); }
}
async function saveAccountProfile(event) {
  event.preventDefault();
  const self = selfPerson(); if (!self) return;
  const submit = $("#account-form [type=submit]");
  const name = $("#account-name").value.trim();
  const skills = $("#account-skills").value.split(",").map(v => v.trim()).filter(Boolean).slice(0, 30);
  const responsibility = $("#account-responsibility").value.trim();
  if (!name) { notify("#account-message", "Display name cannot be empty.", true); return; }
  submit.disabled = true;
  try {
    const updated = await api(`/api/v1/people/${self.id}`, json("PUT",
      accountPayload({name, skills, responsibility})));
    state.people = state.people.map(p => p.id === updated.id ? updated : p);
    state.user.name = updated.name;
    $("#account-open").replaceChildren(avatarNode(updated,updated.name),node("span","account-name",updated.name));
    $("#account-description").textContent = `${updated.name} · @${state.user.username}${state.user.is_admin ? " · Workspace owner" : ""}`;
    renderAccountProfile(); renderBoard();
    notify("#account-message","Profile saved. New team and project scopes use these defaults.");
  } catch (e) { notify("#account-message", e.message, true); }
  finally { submit.disabled = false; }
}
function renderPersonFilter() {
  const select = $("#person-filter"); const value = select.value;
  select.replaceChildren(new Option("Everyone", ""), new Option("Unassigned", "unassigned"));
  for (const p of state.people) select.add(new Option(p.name, String(p.id)));
  if ([...select.options].some(o => o.value === value)) select.value = value;
  $("#people-count").textContent = state.people.length;
}
// ---- Deadline helpers ------------------------------------------------------
function dueDate(card) {
  if (!card.due_date) return null;
  const value = String(card.due_date);
  const date = value.length <= 10 ? new Date(value + "T00:00:00") : new Date(value);
  return isNaN(date.getTime()) ? null : date;
}
function startOfDay(date) { return new Date(date.getFullYear(), date.getMonth(), date.getDate()); }
function daysUntil(card) {
  const due = dueDate(card); if (!due) return null;
  return Math.round((startOfDay(due) - startOfDay(new Date())) / 86400000);
}
function monthDay(date) {
  const locale = document.documentElement.lang === "fa" ? "fa-IR" : undefined;
  return date.toLocaleDateString(locale, {month:"short", day:"numeric"});
}
function isoDay(date) {
  const y = date.getFullYear(), m = String(date.getMonth()+1).padStart(2,"0"), d = String(date.getDate()).padStart(2,"0");
  return `${y}-${m}-${d}`;
}
function datePill(card) {
  const due = dueDate(card); if (!due) return null;
  const full = due.toLocaleDateString();
  if (card.stage === "Done") return {cls:"due due-done", label: monthDay(due) + " ✓", title:`Completed · due ${full}`};
  const diff = daysUntil(card);
  if (diff < 0) return {cls:"due due-overdue", label:`Overdue ${Math.abs(diff)}d`, title:full};
  if (diff === 0) return {cls:"due due-today", label:"Today", title:full};
  if (diff === 1) return {cls:"due due-soon", label:"Tomorrow", title:full};
  if (diff <= 7) return {cls:"due due-soon", label: monthDay(due), title:full};
  return {cls:"due", label: monthDay(due), title:full};
}
function matchesDeadline(card, filter) {
  if (!filter) return true;
  const due = dueDate(card);
  if (filter === "none") return !due;
  if (!due) return false;
  const diff = daysUntil(card);
  if (filter === "overdue") return card.stage !== "Done" && diff < 0;
  if (filter === "soon") return diff >= 0 && diff <= 2;
  if (filter === "week") return diff >= 0 && diff <= 7;
  return true;
}
function visibleCards() {
  const filter = $("#person-filter").value;
  const projectFilter = $("#project-filter").value;
  const deadline = state.deadlineFilter;
  return state.cards.filter(c =>
    (!filter || (filter === "unassigned" ? !c.assignee : String(c.assignee?.identifier) === filter)) &&
    (!projectFilter || (projectFilter === "__none__" ? !c.project_id : c.project_id === projectFilter)) &&
    matchesDeadline(c, deadline));
}
function usernameFor(person) {
  if (!person) return "";
  // /people now carries the handle, so profile pages do not depend on the
  // owner-only directory map any more.
  if (person.username) return person.username;
  if (state.user && String(person.id) === String(state.user.person_id)) return state.user.username || "";
  return state.directory[person.id] || "";
}
function personTooltip(person, name) {
  const handle = usernameFor(person);
  return handle ? `${name} · @${handle}` : name;
}

// ---- Filter pills (the native selects stay the source of truth) ------------
function closeFilterMenus() {
  for (const menu of document.querySelectorAll(".filter-menu")) menu.hidden = true;
  for (const btn of document.querySelectorAll(".filter-pill-btn")) btn.setAttribute("aria-expanded","false");
}
function menuOption(label, value, {dotClass=null, person=null, active=false, onPick}={}) {
  const opt = button("", "filter-option" + (active ? " is-on" : ""));
  opt.setAttribute("role","option"); opt.setAttribute("aria-selected", active ? "true" : "false");
  if (person) opt.append(node("span", avatarClass(person) + " filter-option-avatar", initials(person.name)));
  else if (dotClass) { const dot = node("span","filter-option-dot"); dot.classList.add(dotClass); opt.append(dot); }
  opt.append(node("span","filter-option-label", label));
  if (active) opt.append(node("span","filter-option-check","✓"));
  opt.addEventListener("click", () => { onPick(value); closeFilterMenus(); renderBoard(); });
  return opt;
}
function syncFilterPills() {
  const projectValue = $("#project-filter").value;
  const project = state.projects.find(p => p.id === projectValue);
  $("#project-pill-label").textContent = projectValue === "__none__" ? "Ungrouped" : project ? project.name : "All projects";
  $("#project-pill-dot").className = "filter-dot " + (project ? "project-" + project.color : "project-none");
  const projectMenu = $("#project-menu"); projectMenu.replaceChildren();
  projectMenu.append(menuOption("All projects","",{dotClass:"project-none",active:projectValue==="",onPick:v=>{$("#project-filter").value=v;}}));
  projectMenu.append(menuOption("Ungrouped","__none__",{dotClass:"project-none",active:projectValue==="__none__",onPick:v=>{$("#project-filter").value=v;}}));
  for (const p of state.projects)
    projectMenu.append(menuOption(p.name,p.id,{dotClass:"project-"+p.color,active:projectValue===p.id,onPick:v=>{$("#project-filter").value=v;}}));

  const personValue = $("#person-filter").value;
  const person = state.people.find(p => String(p.id) === personValue);
  $("#person-pill-label").textContent = personValue === "unassigned" ? "Unassigned" : person ? person.name : "Everyone";
  const pillAvatar = $("#person-pill-avatar");
  pillAvatar.className = "filter-avatar" + (person ? " " + avatarClass(person).replace("avatar ","") : "");
  pillAvatar.textContent = person ? initials(person.name) : "";
  const personMenu = $("#person-menu"); personMenu.replaceChildren();
  personMenu.append(menuOption("Everyone","",{dotClass:"filter-option-all",active:personValue==="",onPick:v=>{$("#person-filter").value=v;}}));
  personMenu.append(menuOption("Unassigned","unassigned",{dotClass:"filter-option-all",active:personValue==="unassigned",onPick:v=>{$("#person-filter").value=v;}}));
  for (const p of state.people)
    personMenu.append(menuOption(p.name,String(p.id),{person:p,active:personValue===String(p.id),onPick:v=>{$("#person-filter").value=v;}}));

  const deadlineValue = state.deadlineFilter;
  const deadlineLabel = {overdue:"Overdue", soon:"Due in 48h", week:"This week", none:"No deadline"}[deadlineValue] || "All dates";
  $("#deadline-pill-label").textContent = deadlineLabel;
  const deadlineMenu = $("#deadline-menu"); deadlineMenu.replaceChildren();
  for (const [value,label] of [["","All dates"],["overdue","Overdue"],["soon","Due in 48h"],["week","This week"],["none","No deadline"]])
    deadlineMenu.append(menuOption(label,value,{active:deadlineValue===value,onPick:v=>{state.deadlineFilter=v;$("#deadline-filter").value=v;}}));
}
for (const btn of document.querySelectorAll(".filter-pill-btn")) {
  btn.addEventListener("click", event => {
    event.stopPropagation();
    const menu = $("#" + btn.getAttribute("aria-controls"));
    const willOpen = menu.hidden;
    closeFilterMenus();
    menu.hidden = !willOpen;
    btn.setAttribute("aria-expanded", String(willOpen));
  });
}
document.addEventListener("click", event => { if (!event.target.closest(".filter-pill")) closeFilterMenus(); });
document.addEventListener("keydown", event => { if (event.key === "Escape") closeFilterMenus(); });

// ---- Calendar (month grid, Jalali-aware) -----------------------------------
// The board has card deadlines only — the server keeps no project-level dates,
// so the grid is honest about that and plots cards. The reading system picks
// the calendar: English (LTR) shows Gregorian Sunday-first; Persian (RTL) shows
// the Jalali month Saturday-first. All conversion happens client-side against a
// Gregorian anchor, so switching direction never loses the month you were on.
const JALALI_BREAKS = [-61,9,38,199,426,686,756,818,1111,1181,1210,1635,2060,2097,2192,2262,2324,2394,2456,3178];
const JALALI_MONTHS = ["فروردین","اردیبهشت","خرداد","تیر","مرداد","شهریور","مهر","آبان","آذر","دی","بهمن","اسفند"];
const GREGORIAN_MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
// jalaali-js divides with truncation toward zero (`~~(a / b)`), NOT floor:
// `g2d`/`d2g` feed it negative operands (gm < 8), where floor is off by one.
const clockDiv = (a,b) => Math.trunc(a / b);
const clockMod = (a,b) => a - Math.trunc(a / b) * b;
function jalCal(jy, withoutLeap = false) {
  const bl = JALALI_BREAKS.length;
  let gy = jy + 621, leapJ = -14, jp = JALALI_BREAKS[0], jump = 0;
  for (let i = 1; i < bl; i += 1) {
    const jm = JALALI_BREAKS[i];
    jump = jm - jp;
    if (jy < jm) break;
    leapJ = leapJ + clockDiv(jump, 33) * 8 + clockDiv(clockMod(jump, 33), 4);
    jp = jm;
  }
  let n = jy - jp;
  leapJ = leapJ + clockDiv(n, 33) * 8 + clockDiv(clockMod(n, 33) + 3, 4);
  if (clockMod(jump, 33) === 4 && jump - n === 4) leapJ += 1;
  const leapG = clockDiv(gy, 4) - clockDiv((clockDiv(gy, 100) + 1) * 3, 4) - 150;
  const march = 20 + leapJ - leapG;
  let leap = 0;
  if (!withoutLeap) {
    if (jump - n < 6) n = n - jump + clockDiv(jump + 4, 33) * 33;
    leap = clockMod(clockMod(n + 1, 33) - 1, 4);
    if (leap === -1) leap = 4;
  }
  return {leap, gy, march};
}
function g2d(gy, gm, gd) {
  let d = clockDiv((gy + clockDiv(gm - 8, 6) + 100100) * 1461, 4)
    + clockDiv(153 * clockMod(gm + 9, 12) + 2, 5) + gd - 34840408;
  d = d - clockDiv(clockDiv(gy + 100100 + clockDiv(gm - 8, 6), 100) * 3, 4) + 752;
  return d;
}
function d2g(jdn) {
  let j = 4 * jdn + 139361631;
  j = j + clockDiv(clockDiv(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908;
  const i = clockDiv(clockMod(j, 1461), 4) * 5 + 308;
  const gd = clockDiv(clockMod(i, 153), 5) + 1;
  const gm = clockMod(clockDiv(i, 153), 12) + 1;
  const gy = clockDiv(j, 1461) - 100100 + clockDiv(8 - gm, 6);
  return {gy, gm, gd};
}
function j2d(jy, jm, jd) {
  const r = jalCal(jy, true);
  return g2d(r.gy, 3, r.march) + (jm - 1) * 31 - clockDiv(jm, 7) * (jm - 7) + jd - 1;
}
function d2j(jdn) {
  const gy = d2g(jdn).gy;
  let jy = gy - 621;
  const r = jalCal(jy, false);
  const jdn1f = g2d(gy, 3, r.march);
  let k = jdn - jdn1f;
  if (k >= 0) {
    if (k <= 185) return {jy, jm: 1 + clockDiv(k, 31), jd: clockMod(k, 31) + 1};
    k -= 186;
  } else {
    jy -= 1; k += 179;
    if (r.leap === 1) k += 1;
  }
  return {jy, jm: 7 + clockDiv(k, 30), jd: clockMod(k, 30) + 1};
}
function toJalali(date) { return d2j(g2d(date.getFullYear(), date.getMonth() + 1, date.getDate())); }
function toGregorian(jy, jm, jd) { const g = d2g(j2d(jy, jm, jd)); return new Date(g.gy, g.gm - 1, g.gd); }
function jalaliMonthLength(jy, jm) {
  if (jm <= 6) return 31;
  if (jm <= 11) return 30;
  return jalCal(jy, false).leap === 1 ? 30 : 29;
}
function calendarSystem() { return document.documentElement.lang === "fa" ? "jalali" : "greg"; }
function initCalendar() {
  if (!state.calendar) state.calendar = {start: new Date()};
  return state.calendar;
}
// The month on screen, derived from the Gregorian anchor so direction changes
// are stable. `first` is the Gregorian date of day 1 in that calendar.
function displayMonth() {
  initCalendar();
  if (calendarSystem() === "jalali") {
    const j = toJalali(state.calendar.start);
    return {system: "jalali", year: j.jy, month: j.jm, first: toGregorian(j.jy, j.jm, 1)};
  }
  const first = new Date(state.calendar.start.getFullYear(), state.calendar.start.getMonth(), 1);
  return {system: "greg", year: first.getFullYear(), month: first.getMonth() + 1, first};
}
function syncCalendarSystem() {
  if (!state.calendar) return;
  state.calendar.start = displayMonth().first;
}
function shiftCalendar(delta) {
  const view = displayMonth();
  if (view.system === "greg") {
    state.calendar.start = new Date(view.year, view.month - 1 + delta, 1);
  } else {
    let year = view.year, month = view.month + delta;
    while (month > 12) { month -= 12; year += 1; }
    while (month < 1) { month += 12; year -= 1; }
    state.calendar.start = toGregorian(year, month, 1);
  }
  renderCalendar();
}
function jumpToToday() { state.calendar = {start: new Date()}; renderCalendar(); }
function projectColorClass(projectId) {
  const project = state.projects.find(p => p.id === projectId);
  return "project-" + (project ? project.color : "none");
}
function renderCalendar() {
  const grid = $("#calendar-grid"); if (!grid) return;
  const view = displayMonth();
  const jalali = view.system === "jalali";
  const monthNames = jalali ? JALALI_MONTHS : GREGORIAN_MONTHS;

  const monthSelect = $("#cal-month");
  monthSelect.replaceChildren(...monthNames.map((name, i) => new Option(name, String(i + 1))));
  monthSelect.value = String(view.month);

  const yearSelect = $("#cal-year");
  const years = [];
  for (let year = view.year - 6; year <= view.year + 6; year += 1) years.push(year);
  yearSelect.replaceChildren(...years.map(year => new Option(String(year), String(year))));
  yearSelect.value = String(view.year);

  const weekdayHead = $("#calendar-weekdays");
  const weekdayLabels = jalali
    ? ["شنبه","یکشنبه","دوشنبه","سه‌شنبه","چهارشنبه","پنجشنبه","جمعه"]
    : ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
  weekdayHead.replaceChildren(...weekdayLabels.map(label => node("span", "cal-weekday", label)));

  const length = jalali ? jalaliMonthLength(view.year, view.month) : new Date(view.year, view.month, 0).getDate();
  // Saturday is the first column in the Persian week; Sunday otherwise.
  const offset = jalali ? (view.first.getDay() + 1) % 7 : view.first.getDay();
  const cellsNeeded = Math.ceil((offset + length) / 7) * 7;
  const byDay = {};
  for (const card of visibleCards()) {
    const due = dueDate(card);
    if (!due) continue;
    const key = isoDay(due);
    (byDay[key] = byDay[key] || []).push(card);
  }
  const todayKey = isoDay(new Date());

  grid.replaceChildren();
  for (let rowStart = 0; rowStart < cellsNeeded; rowStart += 7) {
    const row = node("div", "cal-row"); row.setAttribute("role", "row");
    for (let i = rowStart; i < rowStart + 7; i += 1) {
      const dayIndex = i - offset;
      if (dayIndex < 0 || dayIndex >= length) {
        const blank = node("div", "cal-cell is-blank"); blank.setAttribute("role", "gridcell");
        row.append(blank); continue;
      }
      const date = new Date(view.first.getFullYear(), view.first.getMonth(), view.first.getDate() + dayIndex);
      const key = isoDay(date);
      const cell = node("div", "cal-cell"); cell.setAttribute("role", "gridcell");
      if (key === todayKey) cell.classList.add("is-today");
      if ((jalali && date.getDay() === 5) || (!jalali && (date.getDay() === 0 || date.getDay() === 6))) cell.classList.add("is-weekend");
      const head = node("div", "cal-date");
      head.append(node("span", "cal-daynum", String(dayIndex + 1)));
      const add = button("+", "cal-add");
      add.setAttribute("aria-label", `Create a card due ${date.toLocaleDateString()}`);
      add.title = "Create a card on this date";
      add.addEventListener("click", () => openCreate(add, key));
      head.append(add);
      cell.append(head);
      const pills = node("div", "cal-pills");
      for (const card of (byDay[key] || [])) {
        const overdue = card.stage !== "Done" && daysUntil(card) < 0;
        const pill = button(`#${card.id} ${card.title}`, "cal-pill " + projectColorClass(card.project_id) + (overdue ? " is-overdue" : ""));
        pill.title = `${card.title} · ${card.stage}${overdue ? " · overdue" : ""}`;
        if (overdue) pill.append(node("span", "cal-pill-dot"));
        pill.addEventListener("click", () => openCard(card.id, pill).catch(e => toastError(e.message)));
        pills.append(pill);
      }
      cell.append(pills);
      row.append(cell);
    }
    grid.append(row);
  }
}
function setBoardView(view) {
  state.boardView = view === "calendar" ? "calendar" : "kanban";
  for (const b of document.querySelectorAll("[data-board-view]"))
    b.setAttribute("aria-pressed", b.dataset.boardView === state.boardView ? "true" : "false");
  const kanban = $("#board-kanban"), calendar = $("#board-calendar");
  if (kanban) kanban.hidden = state.boardView !== "kanban";
  if (calendar) calendar.hidden = state.boardView !== "calendar";
  if (state.boardView === "calendar") renderCalendar();
  else renderBoard();
}
for (const b of document.querySelectorAll("[data-board-view]"))
  b.addEventListener("click", () => setBoardView(b.dataset.boardView));
$("#cal-prev").addEventListener("click", () => shiftCalendar(-1));
$("#cal-next").addEventListener("click", () => shiftCalendar(1));
$("#cal-today").addEventListener("click", jumpToToday);
$("#cal-month").addEventListener("change", event => {
  const view = displayMonth(), month = Number(event.currentTarget.value);
  state.calendar.start = view.system === "greg" ? new Date(view.year, month - 1, 1) : toGregorian(view.year, month, 1);
  renderCalendar();
});
$("#cal-year").addEventListener("change", event => {
  const view = displayMonth(), year = Number(event.currentTarget.value);
  state.calendar.start = view.system === "greg" ? new Date(year, view.month - 1, 1) : toGregorian(year, view.month, 1);
  renderCalendar();
});

// ---- Prompt 4B: zero-button inline title editing ---------------------------
function editCardTitle(titleEl, card) {
  if (titleEl.dataset.editing === "1") return;
  titleEl.dataset.editing = "1";
  const article = titleEl.closest(".board-card");
  const wasDraggable = article ? article.draggable : null;
  if (article) article.draggable = false;   // drag-select text, never drag the card
  const original = card.title;
  const editor = document.createElement("textarea");
  editor.rows = 1;
  editor.value = original;
  editor.className = "title-editor";
  editor.setAttribute("aria-label","Card title");
  editor.style.resize = "none";
  editor.style.overflow = "hidden";
  titleEl.hidden = true;
  titleEl.after(editor);
  let committing = false;
  let done = false;
  const grow = () => { editor.style.height = "auto"; editor.style.height = editor.scrollHeight + "px"; };
  // Removing a focused textarea fires blur; the editor can be torn down twice
  // (Enter then the deferred blur), so cleanup must be idempotent.
  const cleanup = () => {
    if (done) return;
    done = true;
    editor.remove();
    titleEl.hidden = false;
    delete titleEl.dataset.editing;
    if (article) article.draggable = wasDraggable ?? true;
  };
  const revert = () => { if (!committing && !done) cleanup(); };
  const commit = async () => {
    if (committing) return;
    const next = editor.value.trim();
    if (!next || next === original) { cleanup(); return; }
    committing = true;
    try {
      const saved = await api(`/api/v1/cards/${card.id}`, json("PATCH", {title:next}));
      Object.assign(card, saved);
      const inState = state.cards.find(c => c.id === card.id); if (inState) Object.assign(inState, saved);
      titleEl.textContent = saved.title;
      if (state.selectedCard && state.selectedCard.id === card.id) state.selectedCard.title = saved.title;
      if (state.selected === card.id) $("#detail-heading").textContent = saved.title;
      state.loadVersion++;
      cleanup();
      renderBoard();
      toastSuccess("Title updated.");
    } catch (error) {
      cleanup();
      toastError(error.message);
    } finally { committing = false; }
  };
  editor.addEventListener("input", grow);
  editor.addEventListener("mousedown", event => event.stopPropagation());
  editor.addEventListener("click", event => event.stopPropagation());
  editor.addEventListener("keydown", event => {
    event.stopPropagation();
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); commit(); }
    else if (event.key === "Escape") { event.preventDefault(); revert(); }
  });
  editor.addEventListener("blur", () => { if (!committing) revert(); });
  editor.focus();
  editor.select();
  grow();
  requestAnimationFrame(grow);
}

// ---- Kanban ---------------------------------------------------------------
function columnCollapsed(stage, count) {
  if (stage in state.collapsed) return state.collapsed[stage];
  // An empty stage starts slim — but never when a filter simply matched nothing.
  return count === 0 && state.visibleCount > 0;
}
function toggleColumn(stage, count) {
  state.collapsed[stage] = !columnCollapsed(stage, count);
  renderBoard();
}
function renderBoard() {
  const board = $("#board"); board.replaceChildren();
  const visible = visibleCards();
  state.visibleCount = visible.length;
  const filtered = $("#person-filter").value || $("#project-filter").value || state.deadlineFilter;
  $("#board-total").textContent = `${visible.length}${filtered ? ` of ${state.cards.length}` : ""} ${state.cards.length === 1 ? "card" : "cards"}`;
  const counts = {};
  for (const stage of STAGES) counts[stage] = visible.filter(c => c.stage === stage).length;
  const collapsedStages = STAGES.filter(stage => columnCollapsed(stage, counts[stage]));
  board.style.gridTemplateColumns = STAGES.map(stage => collapsedStages.includes(stage) ? "48px" : "minmax(220px, 1fr)").join(" ");
  // Track widths mirror the CSS metrics (220px open, 48px strip); the min width
  // keeps the last column reachable instead of squeezing all six into the pane.
  const expanded = STAGES.length - collapsedStages.length;
  board.style.minWidth = `calc(${expanded * 220 + collapsedStages.length * 48}px + 5 * var(--space-3))`;

  for (const stage of STAGES) {
    const matches = visible.filter(c => c.stage === stage);
    const collapsed = columnCollapsed(stage, matches.length);
    const column = node("section", "board-column" + (collapsed ? " is-collapsed" : "")); column.dataset.stage = stage;

    column.addEventListener("dragover", event => {
      if (!dragCard) return;
      event.preventDefault();
      const legal = dragCard.stage !== stage && (MOVES[dragCard.stage] || []).includes(stage);
      event.dataTransfer.dropEffect = legal ? "move" : "none";
      column.classList.toggle("drop-target", legal);
      column.classList.toggle("drop-invalid", !legal && dragCard.stage !== stage);
    });
    column.addEventListener("dragleave", event => { if (!column.contains(event.relatedTarget)) column.classList.remove("drop-target","drop-invalid"); });
    column.addEventListener("drop", event => {
      event.preventDefault();
      column.classList.remove("drop-target","drop-invalid");
      const id = Number(event.dataTransfer.getData("text/plain"));
      if (!id || !dragCard || dragCard.stage === stage) return;
      const legal = (MOVES[dragCard.stage] || []).includes(stage);
      if (!legal) {
        const el = document.querySelector(`.board-card[data-card-id="${id}"]`);
        if (el) { el.classList.add("shake"); setTimeout(() => el.classList.remove("shake"), 520); }
        toast("That move isn't allowed", `A card can't jump from ${dragCard.stage} to ${stage}. Move it one stage at a time.`, "warning");
        return;
      }
      moveCardStage(id, stage);
    });

    if (collapsed) {
      const strip = button("", "collapsed-strip");
      strip.setAttribute("aria-label", `Expand ${stage}, ${matches.length} ${matches.length === 1 ? "card" : "cards"}`);
      strip.append(node("span","stage-dot"), node("span","collapsed-title", stage), node("span","collapsed-count", String(matches.length)));
      strip.addEventListener("click", () => toggleColumn(stage, matches.length));
      column.append(strip);
      board.append(column);
      continue;
    }

    const heading = node("div", "column-header");
    const dot = node("span", "stage-dot"); dot.setAttribute("aria-hidden","true");
    heading.append(dot, node("h3", "", stage), node("span", "column-count", String(matches.length)));
    const collapse = button("◂", "column-collapse");
    collapse.setAttribute("aria-label", `Collapse ${stage}`);
    collapse.title = `Collapse ${stage}`;
    collapse.addEventListener("click", () => toggleColumn(stage, matches.length));
    const add = button("+", "column-add");
    add.setAttribute("aria-label", `Add a card`); add.title = "Add a card (new cards start in Spec)";
    add.addEventListener("click", () => openCreate(add));
    if (stage === "Validation") {
      const review = button("✓", "column-add column-review");
      review.setAttribute("aria-label", "Open the review queue");
      review.title = "Review queue: Checks → Validation → Done";
      review.addEventListener("click", () => openValidationScreen(review).catch(e => toastError(e.message)));
      heading.append(review);
    }
    heading.append(collapse, add);
    column.append(heading);
    if (!matches.length) column.append(node("p", "column-empty", "No cards"));

    for (const card of matches) {
      const article = node("article", "board-card"); article.dataset.cardId = card.id;
      article.tabIndex = 0; article.setAttribute("aria-label", `Open card ${card.id}: ${card.title}. Drag to move it through the funnel.`);
      const open = () => openCard(card.id, article).catch(e => toastError(e.message));
      article.addEventListener("click", event => {if (!event.target.closest("button,input,textarea,form,select,a")) open();});
      article.addEventListener("keydown", event => {if (event.target === article && ["Enter"," "].includes(event.key)) {event.preventDefault(); open();}});
      article.draggable = true;
      article.addEventListener("dragstart", event => { dragCard = {id:card.id, stage:card.stage}; event.dataTransfer.setData("text/plain", String(card.id)); event.dataTransfer.effectAllowed = "move"; article.classList.add("dragging"); });
      article.addEventListener("dragend", () => { dragCard = null; article.classList.remove("dragging"); document.querySelectorAll(".board-column.drop-target,.board-column.drop-invalid").forEach(c => c.classList.remove("drop-target","drop-invalid")); });

      const top = node("div","task-top");
      const label = projectBadge(card.project_id, true);
      label.addEventListener("click", async event => { event.stopPropagation(); try { await openCard(card.id, label); $("#card-project").focus(); } catch (e) { toastError(e.message); } });
      const triage = triageOf(card);
      const priority = triagePriorityChip(triage.priority);
      top.append(label);
      if (priority) top.append(priority);
      if (triage.focus) top.append(triageFocusMark());
      top.append(node("span","task-spacer"));
      const blockers = (card.depends_on || []).filter(dep => (state.cards.find(c => c.id === dep)?.stage) !== "Done");
      if (blockers.length) {
        const lock = button("🔒 " + blockers.length + (blockers.length === 1 ? " blocker" : " blockers"), "lock-pill");
        lock.title = "Waiting on " + blockers.map(dep => "#" + dep).join(", ");
        lock.setAttribute("aria-label", lock.title);
        lock.addEventListener("click", event => { event.stopPropagation(); openCard(card.id, lock).catch(e => toastError(e.message)); });
        top.append(lock);
      }
      top.append(node("span","mono-num","#" + card.id));
      article.append(top);

      const title = button(card.title, "editable card-title");
      title.setAttribute("aria-label", `Edit title: ${card.title}`);
      title.title = card.title;
      title.addEventListener("click", event => { event.stopPropagation(); editCardTitle(title, card); });
      article.append(title);

      const foot = node("div","task-foot");
      const due = datePill(card);
      if (due) { const pill = node("span", due.cls, due.label); pill.title = due.title; foot.append(pill); }
      const footEnd = node("div","task-foot-end");
      const assign = button("", "member-chip"); const name = assigneeName(card);
      const aPerson = card.assignee ? personById(card.assignee.identifier) : null;
      assign.setAttribute("aria-label", `Assign ${card.title}. Current: ${name}`);
      assign.title = personTooltip(aPerson, name) + " · click to change";
      assign.append(node("span", aPerson ? avatarClass(aPerson) : (card.assignee ? "avatar" : "avatar avatar-none"), card.assignee ? initials(name) : ""));
      assign.addEventListener("click", async event => { event.stopPropagation(); try { await openCard(card.id, assign); $("#assignee-select").focus(); } catch (e) { toastError(e.message); } });
      const discussion = button("", "comment-trigger");
      discussion.dataset.commentCount = card.id;
      setCommentLabel(discussion, card);
      discussion.addEventListener("click", event => { event.stopPropagation(); openThread(card.id, discussion).catch(e => toastError(e.message)); });
      footEnd.append(assign, discussion);
      foot.append(footEnd);
      article.append(foot);
      column.append(article);
    }
    board.append(column);
  }
  syncFilterPills();
  if (state.boardView === "calendar") renderCalendar();
}

function editField(display, card, field, multiline) {
  const scope = display.closest("dialog") || $("#board");
  const active = scope.querySelector(".inline-editor");
  if (active) { active.querySelector("input,textarea").focus(); return; }
  const boardControls = display.closest("#board")
    ? [$("#new-card"), $("#team-open"), $("#person-filter"), $("#project-filter"), $("#projects-open"), $("#refresh")]
    : [];
  boardControls.forEach(el => { el.disabled = true; });
  const form = node("form", "inline-editor");
  const input = document.createElement(multiline ? "textarea" : "input");
  input.value = field === "acceptance_criteria" ? (card[field] || []).join("\n") : card[field] || "";
  input.setAttribute("aria-label",`Edit ${field.replaceAll("_"," ")}`);
  if (multiline) input.rows = field === "acceptance_criteria" ? 5 : 3;
  if (["title","goal"].includes(field)) input.required = true;
  const save = button("Save","button-primary"); save.type = "submit";
  const cancel = button("Cancel");
  const actions = node("div","editor-actions"); actions.append(save,cancel);
  const error = node("p","editor-error"); error.setAttribute("role","alert");
  form.append(input,actions,error); display.hidden = true; display.after(form); input.focus();
  const discard = () => {form.remove(); display.hidden = false; boardControls.forEach(el => { el.disabled = false; }); if (display.isConnected) display.focus();};
  cancel.addEventListener("click",discard);
  input.addEventListener("keydown",event => {
    if (event.key === "Escape") {event.preventDefault(); event.stopPropagation(); discard();}
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {event.preventDefault(); form.requestSubmit();}
  });
  form.addEventListener("submit",async event => {
    event.preventDefault();
    let value = input.value.trim();
    if (["title","goal"].includes(field) && !value) {error.textContent = "This field cannot be blank."; return;}
    if (field === "acceptance_criteria") value = value.split("\n").map(s => s.trim()).filter(Boolean);
    save.disabled = cancel.disabled = input.disabled = true;
    try {
      const updated = await api(`/api/v1/cards/${card.id}`,json("PATCH",{[field]:value}));
      state.loadVersion++; upsert(updated);
      if (state.selected === card.id && $("#card-drawer").open) renderFields(updated);
      if (state.selected === card.id) metaSaved();
      else notify("#message","Saved.");
    } catch(e) {error.textContent = e.message;}
    finally {
      save.disabled = cancel.disabled = input.disabled = false;
      if (!error.textContent) discard();
    }
  });
}
function renderFields(card) {
  const fields = $("#card-fields"); fields.replaceChildren();
  for (const [field,label,multiline,placeholder] of [
    ["goal","Goal",true,"Add a goal"],
    ["acceptance_criteria","Acceptance criteria · one per line",true,"Click to add acceptance criteria"],
    ["out_of_scope","Out of scope",true,"Click to add scope notes"],
  ]) {
    const block = node("div","field-block"); block.dataset.field = field;
    const raw = field === "acceptance_criteria" ? (card[field] || []).map(s => `• ${s}`).join("\n") : card[field];
    const display = button(raw || placeholder,"editable" + (!raw ? " placeholder-text" : ""));
    display.setAttribute("aria-label",`Edit ${label.split(" ·")[0].toLowerCase()}`);
    display.addEventListener("click",() => editField(display,card,field,multiline));
    block.append(node("span","field-label",label),display); fields.append(block);
  }
}
function renderPassages(card) {
  const section = $("#detail-passages-section"), list = $("#detail-passages");
  list.replaceChildren();
  const passages = card.source_passages || [];
  section.hidden = !passages.length;
  for (const passage of passages) {
    const wrap = node("article","passage-card");
    const head = node("div","passage-head");
    head.append(node("span","passage-id", passage.id), node("span","passage-source","From project brief"));
    const quote = node("blockquote","passage-text", `“${passage.quote}”`);
    const link = button("Open in Documents ↗","passage-link");
    link.addEventListener("click", () => {
      closeDialog($("#card-drawer"));
      const opener = $("#knowledge-open"); if (opener) opener.click();
    });
    wrap.append(head, quote, link);
    list.append(wrap);
  }
}
function depNode(card, kind, {clickable=false, onRemove=null}={}) {
  const el = node("div", "dep-node dep-" + kind);
  const head = node("div","dep-node-head");
  const mark = kind === "blocking" ? "🔒" : kind === "cleared" ? "✓" : "";
  head.append(node("span","dep-id","#" + card.id), node("span","dep-stage", card.stage));
  if (mark) head.append(node("span","dep-mark", mark));
  if (onRemove) {
    const x = button("×","dep-remove");
    x.setAttribute("aria-label", `Remove #${card.id} as a prerequisite`);
    x.addEventListener("click", event => { event.stopPropagation(); onRemove(); });
    head.append(x);
  }
  el.append(head, node("span","dep-title", card.title));
  if (clickable) {
    el.classList.add("is-clickable");
    el.tabIndex = 0; el.setAttribute("role","button");
    el.setAttribute("aria-label", `Open card #${card.id}: ${card.title}`);
    const open = event => { if (event && event.target.closest && event.target.closest("button")) return; openCard(card.id, el).catch(e => toastError(e.message)); };
    el.addEventListener("click", open);
    el.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(event); } });
  }
  return el;
}
function renderDependencies(card) {
  const box = $("#detail-prereqs"); box.replaceChildren();
  const prereqs = (card.depends_on || []).map(id => state.cards.find(c => c.id === id)).filter(Boolean);
  const dependents = state.cards.filter(c => (c.depends_on || []).includes(card.id));
  const due = dueDate(card);
  const late = due ? prereqs.filter(p => { const pd = dueDate(p); return pd && pd > due && p.stage !== "Done"; }) : [];
  if (late.length) {
    const warn = node("div","dep-warning");
    warn.append(node("strong","","Deadline conflict"), node("p","", `Prerequisite ${late.map(p => "#" + p.id).join(", ")} ${late.length === 1 ? "is" : "are"} due after this card.`));
    box.append(warn);
  }
  const map = node("div","dep-map-inner");
  map.append(depNode(card, "current"));
  if (prereqs.length) {
    const branch = node("div","dep-branch");
    branch.append(node("p","dep-label","Blocked by"));
    for (const p of prereqs)
      branch.append(depNode(p, p.stage === "Done" ? "cleared" : "blocking", {
        clickable:true,
        onRemove: () => setDependencies(card, (card.depends_on || []).filter(id => id !== p.id)),
      }));
    map.append(branch);
  } else {
    const branch = node("div","dep-branch dep-empty");
    branch.append(node("p","dep-label","Blocked by"), node("p","muted small","Nothing — this card can move freely."));
    map.append(branch);
  }
  if (dependents.length) {
    const branch = node("div","dep-branch dep-downstream");
    branch.append(node("p","dep-label","Unlocks"));
    for (const p of dependents) branch.append(depNode(p, "downstream", {clickable:true}));
    map.append(branch);
  }
  box.append(map);
}
async function setDependencies(card, ids) {
  try {
    const saved = await api(`/api/v1/cards/${card.id}/dependencies`, json("PATCH", {depends_on: ids}));
    Object.assign(card, saved);
    const inState = state.cards.find(c => c.id === card.id); if (inState) Object.assign(inState, saved);
    if (state.selectedCard && state.selectedCard.id === card.id) Object.assign(state.selectedCard, saved);
    state.loadVersion++;
    renderDependencies(state.selectedCard || card);
    renderStage(state.selectedCard || card);
    renderBoard();
    metaSaved();
  } catch (e) { toastError(e.message); }
}
function openPrereqPicker(card, show=true) {
  const box = $("#prereq-picker"), input = $("#prereq-search"), results = $("#prereq-results");
  state.prereqOpen = show;
  box.hidden = !show;
  $("#add-prereq").textContent = show ? "× Close" : "+ Add prerequisite";
  if (!show) return;
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    const existing = new Set(card.depends_on || []);
    results.replaceChildren();
    const candidates = state.cards
      .filter(c => c.id !== card.id && !existing.has(c.id))
      .filter(c => !q || String(c.id) === q.replace("#","") || c.title.toLowerCase().includes(q))
      .slice(0, 8);
    if (!candidates.length) { results.append(node("p","muted small","No matching cards.")); return; }
    for (const c of candidates) {
      const opt = button("", "prereq-option");
      opt.append(node("span","dep-id","#" + c.id), node("span","prereq-option-title", c.title), node("span","dep-stage", c.stage));
      opt.addEventListener("click", async () => {
        await setDependencies(card, [...(card.depends_on || []), c.id]);
        draw();
        input.focus();
      });
      results.append(opt);
    }
  };
  input.value = "";
  input.oninput = draw;
  draw();
  setTimeout(() => input.focus(), 0);
}
function renderStage(card) {
  const select = $("#stage-select"); select.replaceChildren(new Option(card.stage,card.stage));
  for (const stage of MOVES[card.stage] || []) select.add(new Option(`Move to ${stage}`,stage));
  select.value = card.stage; select.disabled = !(MOVES[card.stage] || []).length;
  const blockers = (card.depends_on || []).filter(dep => (state.cards.find(c => c.id === dep)?.stage) !== "Done");
  const building = [...select.options].find(o => o.value === "Building");
  if (building && blockers.length) {
    building.textContent = `Move to Building 🔒 (${blockers.map(dep => "#" + dep).join(", ")} first)`;
    $("#stage-hint").textContent = `Building is locked — finish prerequisite ${blockers.map(dep => "#" + dep).join(", ")} first.`;
    return;
  }
  $("#stage-hint").textContent = select.disabled ? "Done is final in this workflow." : "Stage and assignment changes save immediately. Only allowed next stages are shown.";
}
// Mirrors app/cards.py::can_destroy_card: delete and reassign are owner-gated
// (creator, board leader, workspace owner). The backend is the source of truth;
// this only hides controls that would 403.
function canManageCard(card) {
  const user = state.user;
  if (!user) return false;
  if (user.is_admin || ["owner","leader"].includes(state.boardRole)) return true;
  return card.created_by != null && String(card.created_by) === String(user.id);
}
function renderAssignee(card) {
  const select = $("#assignee-select"); select.replaceChildren(new Option("Unassigned",""));
  for (const p of state.people) select.add(new Option(p.name,String(p.id)));
  if (card.assignee) {
    const value = String(card.assignee.identifier);
    if (![...select.options].some(o => o.value === value)) select.add(new Option(assigneeName(card),value));
    select.value = value;
  }
  const allowed = canManageCard(card);
  select.disabled = !state.peopleReady || !allowed;
  select.title = allowed ? "" : "Only the card's creator, a board leader or a workspace owner can reassign it.";
  if (!state.peopleReady) select.title = "Install the team API to enable assignment.";
  renderAssigneePreview(card);
}
function renderAssigneePreview(card) {
  const el = $("#assignee-preview"); if (!el) return;
  if (!card.assignee) { el.textContent = "Unassigned — pick a teammate."; return; }
  const person = personById(card.assignee.identifier);
  if (!person) { el.textContent = "Assigned"; return; }
  const handle = usernameFor(person);
  const skills = (person.skills || []).slice(0, 4).join(" · ");
  el.textContent = `${handle ? "@" + handle + " · " : ""}${skills || person.responsibility || "No skills listed"}`;
}
function renderDeadline(card) {
  $("#card-deadline").value = card.due_date ? String(card.due_date).slice(0,10) : "";
}
const WORK_TYPES = ["UI", "Backend", "Testing", "Docs", "Research", "Ops"];
function renderWorkType(card) {
  const box = $("#work-type-pills");
  if (!box) return;
  const current = (card.work_type || "").trim();
  box.replaceChildren();
  for (const label of WORK_TYPES) {
    const pill = button(label, "work-type-pill");
    pill.setAttribute("aria-pressed", current.toLowerCase() === label.toLowerCase() ? "true" : "false");
    pill.addEventListener("click", () => saveWorkType(current.toLowerCase() === label.toLowerCase() ? "" : label));
    box.append(pill);
  }
  if (current && !WORK_TYPES.some(label => label.toLowerCase() === current.toLowerCase())) {
    const custom = button(`${current} ×`, "work-type-pill");
    custom.setAttribute("aria-pressed", "true");
    custom.title = "Clear this custom work type";
    custom.addEventListener("click", () => saveWorkType(""));
    box.append(custom);
  }
  $("#work-type-custom").value = current;
}
async function saveWorkType(value) {
  const card = state.selectedCard;
  if (!card) return;
  try {
    const saved = await api(`/api/v1/cards/${card.id}`, json("PATCH", {work_type: value || null}));
    Object.assign(card, saved);
    const inState = state.cards.find(item => item.id === card.id);
    if (inState) Object.assign(inState, saved);
    state.loadVersion++;
    renderWorkType(card);
    renderBoard();
    metaSaved();
  } catch (error) { toastError(error.message); }
}
function renderProjectDot(card) {
  const project = state.projects.find(p => p.id === card.project_id);
  $("#project-dot").className = "project-dot " + (project ? "project-" + project.color : "project-none");
}
let savedTimer = null;
function metaSaved() {
  const el = $("#meta-saved"); if (!el) return;
  el.textContent = "Saved ✓"; el.classList.add("show");
  clearTimeout(savedTimer);
  savedTimer = setTimeout(() => el.classList.remove("show"), 1800);
}
// P2 (Day 40): live agent-run status on the card drawer.
function _runRow(run) {
  const row = document.createElement("div"); row.className = "run-row";
  const status = document.createElement("span"); status.className = `run-status run-${run.status}`;
  status.textContent = run.status;
  const when = document.createElement("span"); when.className = "muted small";
  const ts = run.finished_at || run.created_at;
  when.textContent = ts ? new Date(ts * 1000).toLocaleString() : "";
  const cost = document.createElement("span"); cost.className = "muted small";
  cost.textContent = run.cost ? `$${Number(run.cost).toFixed(4)}` : "";
  row.append(status, when, cost);
  if (run.pr_url) {
    const a = document.createElement("a"); a.href = run.pr_url; a.target = "_blank"; a.rel = "noopener";
    a.textContent = run.pr_number ? `PR #${run.pr_number}` : "PR"; row.append(a);
  }
  if (run.reason) { const r = document.createElement("span"); r.className = "muted small"; r.textContent = run.reason; row.append(r); }
  return row;
}
async function renderRuns(card) {
  const section = $("#card-runs-section"), list = $("#card-runs-list"), live = $("#runs-live"), btn = $("#run-agent-btn");
  if (!section || !list) return;
  const isAdmin = !!state.user?.is_admin;
  try {
    const data = await api(`/api/v1/runner/runs?card_id=${card.id}`);
    const runs = data.runs || [];
    const active = runs.some(r => r.status === "running" || r.status === "pending");
    const canRun = isAdmin && card.stage === "Ready" && !active;
    section.hidden = runs.length === 0 && !(isAdmin && card.stage === "Ready");
    list.replaceChildren(...runs.map(_runRow));
    if (btn) {
      btn.hidden = !isAdmin;
      btn.disabled = !canRun;
      btn.textContent = active ? "Running…" : "▶ Run agent";
      btn.title = active ? "The agent is working on this card now."
        : card.stage === "Ready" ? "Build this card into a pull request on GitHub."
        : "Move the card to Ready to run the agent.";
    }
    if (live) live.textContent = active ? "working…" : "";
    if (state.runsWasActive && !active && runs.length) {
      // The run just finished: the card moved (Checks on success, Building on failure).
      state.runsWasActive = false;
      const fresh = await api(`/api/v1/cards/${card.id}`);
      card.stage = fresh.stage; state.selectedCard = fresh;
      const stageSelect = $("#stage-select");
      if (stageSelect && [...stageSelect.options].some(o => o.value === fresh.stage)) stageSelect.value = fresh.stage;
      await loadBoard();
    } else state.runsWasActive = active;
  } catch (e) { section.hidden = true; }
}
async function launchAgentRun(card) {
  const btn = $("#run-agent-btn");
  if (btn) btn.disabled = true;
  try {
    await api("/api/v1/runner/launch", json("POST", {card_id: card.id}));
    notify("#detail-message", "Agent started — it works in a branch and opens a PR here when done.");
    if (btn) btn.textContent = "Running…";   // optimistic: the first poll may beat the run row
    state.runsWasActive = true;
    await renderRuns(card);
    scheduleRunsRefresh(card);
  } catch (e) {
    notify("#detail-message", e.message, true);
    if (btn) btn.disabled = false;
  }
}
function scheduleRunsRefresh(card) {
  clearTimeout(state.runsTimer);
  state.runsTimer = setTimeout(async function tick() {
    if (!$("#card-drawer").open || state.selected !== card.id) return;
    await renderRuns(card);
    state.runsTimer = setTimeout(tick, 5000);
  }, 5000);
}

async function openCard(id, opener, options = {}) {
  if ($("#board .inline-editor")) throw new Error("Save or cancel the field edit before opening a card.");
  const version = ++state.detailsVersion;
  const card = await api(`/api/v1/cards/${id}`);
  if (version !== state.detailsVersion) return;
  state.selected = id; state.selectedCard = card; state.prereqOpen = false;
  notify("#detail-message");
  $("#card-reference").textContent = `#${id}`;
  const lineage = $("#card-lineage");
  if (card.source_prd_id) { lineage.hidden = false; lineage.textContent = `From project brief · revision ${card.source_prd_revision}`; }
  else lineage.hidden = true;
  const heading = $("#detail-heading");
  heading.textContent = card.title;
  heading.setAttribute("aria-label", `Card title: ${card.title}. Click to edit.`);
  heading.onclick = event => { event.stopPropagation(); editCardTitle(heading, card); };
  heading.onkeydown = event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); editCardTitle(heading, card); } };
  renderFields(card); renderPassages(card); renderDependencies(card);
  renderStage(card); renderAssignee(card); renderDeadline(card); renderProjectDot(card); renderWorkType(card);
  $("#card-project").value = card.project_id || "";
  $("#prereq-picker").hidden = true; $("#add-prereq").textContent = "+ Add prerequisite";
  $("#delete-confirm-row").hidden = true; $("#delete-card").hidden = !canManageCard(card);
  showDialog($("#card-drawer"), opener);
  await startThread(card, options.focusComposer);
  renderRuns(card); scheduleRunsRefresh(card);
  const runBtn = $("#run-agent-btn");
  if (runBtn) runBtn.onclick = () => launchAgentRun(card);
  if (options.focusComment !== undefined && options.focusComment !== null) focusThreadComment(options.focusComment);
}
$("#stage-select").addEventListener("change",async event => {
  const select = event.target; const id = state.selected; const stage = select.value;
  await action(select,"#detail-message",async () => {
    const updated = await api(`/api/v1/cards/${id}/stage`,json("PATCH",{stage}));
    if (updated.stage !== stage) throw new Error("The server did not confirm this stage change.");
    state.loadVersion++; upsert(updated);
    if (state.selectedCard && state.selectedCard.id === id) Object.assign(state.selectedCard, updated);
    if (state.selected === id) metaSaved();
  });
  if (state.selected === id) {
    const card = state.cards.find(c => c.id === id);
    renderStage(card); renderDependencies(state.selectedCard || card);
  }
});
$("#assignee-select").addEventListener("change",async event => {
  const select = event.target; const id = state.selected; const personId = select.value ? Number(select.value) : null;
  await action(select,"#detail-message",async () => {
    const updated = await api(`/api/v1/cards/${id}/assignee`,json("PATCH",{person_id:personId}));
    state.loadVersion++; upsert(updated);
    if (state.selectedCard && state.selectedCard.id === id) Object.assign(state.selectedCard, updated);
    if (state.selected === id) metaSaved();
  });
  if (state.selected === id) renderAssignee(state.cards.find(c => c.id === id));
});
function openCreate(opener, presetDue=null) {
  $("#create-project").value=state.projects.some(p=>p.id===$("#project-filter").value) ? $("#project-filter").value : "";
  $("#create-due").value = presetDue || "";
  notify($("#card-form .feedback"));
  showDialog($("#create-dialog"),opener);
}
$("#new-card").addEventListener("click",event => openCreate(event.currentTarget));

// Near-duplicate hint before a card is created (feature 5). Advisory: it lists
// similar cards, never blocks the create. The threshold comes from
// docs/card-similarity.md.
async function checkSimilarCards(target) {
  const title = $("#card-title").value.trim();
  if (!title) { target.hidden = true; return; }
  target.hidden = false; target.replaceChildren(node("p","muted small","Looking for similar cards…"));
  try {
    const data = await api("/api/v1/cards/similar", json("POST", {title, goal: $("#card-goal").value.trim()}));
    target.replaceChildren();
    if (!data.results.length) { target.append(node("p","muted small","No similar cards on this board.")); return; }
    target.append(node("p","muted small",`Similar cards (over ${Math.round(data.threshold*100)}%):`));
    for (const hit of data.results) {
      const row = button("", "similar-hit");
      row.setAttribute("aria-label", `Open similar card #${hit.card_id}: ${hit.title}`);
      row.append(node("span", "badge badge-" + stageFamily(hit.stage), hit.stage),
        node("span","similar-hit-title", hit.title),
        node("span","mono-num", `#${hit.card_id} · ${Math.round(hit.similarity*100)}%`));
      row.addEventListener("click", () => { closeDialog($("#create-dialog")); openCard(hit.card_id, $("#new-card")).catch(e => toastError(e.message)); });
      target.append(row);
    }
  } catch (error) {
    target.replaceChildren(node("p","muted small","Could not check for similar cards: " + error.message));
  }
}
$("#similar-check").addEventListener("click", () => checkSimilarCards($("#similar-hits")));

$("#card-form").addEventListener("submit",event => {
  event.preventDefault(); const form = event.currentTarget;
  action(form.querySelector("[type=submit]"),form.querySelector(".feedback"),async () => {
    const fields = new FormData(form);
    const created = await api("/api/v1/cards",json("POST",{title:fields.get("title"),goal:fields.get("goal"),project_id:fields.get("project_id") || null,due_date:fields.get("due_date") || null}));
    state.loadVersion++; upsert(created); form.reset(); $("#person-filter").value=""; renderBoard();
    closeDialog($("#create-dialog")); await openCard(created.id,$("#new-card"));
  });
});
$("#person-filter").addEventListener("change",renderBoard);
$("#deadline-filter").addEventListener("change",event => { state.deadlineFilter = event.currentTarget.value; renderBoard(); });
$("#refresh").addEventListener("click",async event => {
  const btn = event.currentTarget; btn.disabled = true;
  try {
    if ($("#board .inline-editor")) throw new Error("Save or cancel the field edit before refreshing.");
    await loadBoard();
    toastSuccess("Board refreshed.");
  } catch (e) { toastError(e.message); }
  finally { btn.disabled = false; }
});
// ---- Team helpers ----------------------------------------------------------
// One plural helper keeps "1 person" from becoming "1 people" everywhere.
function plural(n, one, many) {
  return `${n} ${n === 1 ? one : (many || one + "s")}`;
}
const ROLE_LABEL = {owner:"Owner", leader:"Leader", member:"Member"};
function roleClass(role) { return role === "owner" ? "is-owner" : role === "leader" ? "is-leader" : "is-member"; }
function rolePill(role, label) {
  return node("span", "role-pill " + roleClass(role), label || ROLE_LABEL[role] || role);
}
function accountStatusPill(status) {
  const map = {
    active:  ["is-active", "Active"],
    invited: ["is-invited", "Invited"],
    pending: ["is-invited", "Pending"],
    profile: ["is-profile", "Profile only"],
  };
  const [cls, label] = map[status] || map.profile;
  return node("span", "account-pill " + cls, label);
}
function skillChips(skills, limit) {
  const wrap = node("div", "skill-chips");
  const list = limit ? skills.slice(0, limit) : skills;
  for (const skill of list) wrap.append(node("span", "skill-chip", skill));
  if (limit && skills.length > limit) wrap.append(node("span", "skill-chip is-more", `+${skills.length - limit}`));
  return wrap;
}
function memberAvatarStack(preview) {
  const stack = node("div", "avatar-stack");
  for (const member of preview) {
    const avatar = avatarNode(member, member.name);
    avatar.title = `${member.name} · @${member.username}`;
    avatar.setAttribute("aria-label", avatar.title);
    stack.append(avatar);
  }
  return stack;
}
function activeCardCount(personId, boardId) {
  return state.cards.filter(card => card.stage !== "Done" && card.assignee &&
    String(card.assignee.identifier) === String(personId) &&
    (boardId === undefined || boardId === null || String(card.board_id) === String(boardId))).length;
}
function memberStats(personId, boardId, privileged) {
  const mine = state.cards.filter(card => card.assignee &&
    String(card.assignee.identifier) === String(personId) &&
    (boardId === undefined || boardId === null || String(card.board_id) === String(boardId)));
  const done = mine.filter(card => card.stage === "Done").length;
  if (!privileged) return {open: mine.length - done, done};
  return {
    ready: mine.filter(card => card.stage === "Spec" || card.stage === "Ready").length,
    building: mine.filter(card => ["Building", "Checks", "Validation"].includes(card.stage)).length,
    done,
  };
}
function boardById(id) { return state.teams.find(team => String(team.id) === String(id)) || null; }
function manageableTeams() {
  return state.teams.filter(team => team.status === "active" &&
    (state.user?.is_admin || team.is_owner || team.role === "owner" || team.role === "leader"));
}

// ---- People dialog: account lookup, join code, legacy invites --------------
// The dialog rebuilds itself after every action (renderPeopleDialog), so a
// global people refresh must not re-enter it: that loop called loadPeople ->
// renderPeople -> renderPeopleDialog forever while the dialog was open.
function openPeopleDialog() {
  showDialog($("#team-dialog"), $("#team-open"));
  renderPeopleDialog().catch(error => notify("#team-message", error.message, true));
}
$("#team-open").addEventListener("click", openPeopleDialog);

async function renderPeopleDialog() {
  const host = $("#people-manager");
  if (!host) return;
  stateView(host, "loading", "Loading people…");
  await Promise.all([loadPeople(), loadTeams()]);
  const teams = manageableTeams();
  if (state.peopleBoard && !teams.some(team => team.id === state.peopleBoard)) state.peopleBoard = null;
  if (!state.peopleBoard && teams.length) state.peopleBoard = teams[0].id;
  const board = teams.find(team => team.id === state.peopleBoard) || null;
  host.replaceChildren();

  const toolbar = node("div", "people-toolbar");
  const scope = document.createElement("label");
  scope.className = "people-scope";
  scope.append(node("span", "field-label", "Board"));
  const select = document.createElement("select");
  select.id = "people-board-select";
  if (!teams.length) select.append(new Option("No board you can manage", ""));
  for (const team of teams) select.add(new Option(team.name, String(team.id)));
  select.value = board ? String(board.id) : "";
  select.addEventListener("change", () => {
    state.peopleBoard = select.value ? Number(select.value) : null;
    renderPeopleDialog().catch(error => notify("#team-message", error.message, true));
  });
  scope.append(select);
  toolbar.append(scope);
  if (board && board.is_owner) {
    const code = button("New join code", "button-quiet");
    code.addEventListener("click", () => showJoinCode(board));
    toolbar.append(code);
  }
  host.append(toolbar);

  if (!board) {
    host.append(queueBanner("◷", "No board to add to",
      state.user?.is_admin ? "Create a team board first, then add accounts to it."
        : "Ask a board owner or leader to add you to a team board.",
      "Open team boards", openTeamChoose));
  } else {
    host.append(peopleSearchPanel(board, () => renderPeopleDialog(), "#team-message"));
    host.append(joinCodeHint(board));
  }

  const legacy = state.people.filter(person => person.account_status === "profile");
  if (legacy.length) {
    const section = node("section", "people-legacy");
    const head = node("div", "section-head");
    head.append(node("h3", "", "Profiles without an account"));
    head.append(node("span", "muted small", plural(legacy.length, "profile")));
    section.append(head, node("p", "muted small",
      "These records predate self-serve accounts. Invite one to create a login; new teammates should sign up themselves."));
    const list = node("div", "people-legacy-list");
    for (const person of legacy) list.append(legacyPersonRow(person));
    section.append(list);
    host.append(section);
  }
}

function peopleSearchPanel(board, onChanged, messageTarget = "#team-message") {
  const section = node("section", "people-search-panel");
  const head = node("div", "section-head");
  head.append(node("h3", "", `Add to ${board.name}`));
  head.append(node("span", "muted small", "Search by @username, name or skill"));
  section.append(head);
  const field = node("div", "people-search-field");
  const input = document.createElement("input");
  input.type = "search";
  input.id = "people-search";
  input.placeholder = "@username, name, or skill";
  input.autocomplete = "off";
  input.setAttribute("aria-label", "Search accounts to add");
  field.append(input);
  section.append(field);
  const results = node("div", "people-results");
  results.setAttribute("aria-live", "polite");
  results.append(node("p", "muted small", "Type a name, @username, or skill to find an account."));
  section.append(results);

  let timer = null;
  let version = 0;
  const run = async () => {
    const query = input.value.trim();
    const mine = ++version;
    if (!query) {
      results.replaceChildren(node("p", "muted small", "Type a name, @username, or skill to find an account."));
      return;
    }
    results.replaceChildren(node("p", "muted small", "Searching…"));
    try {
      const data = await api(`/api/v1/users/search?q=${encodeURIComponent(query)}&board_id=${board.id}`);
      if (mine !== version) return;
      results.replaceChildren();
      if (!data.users.length) {
        results.append(node("p", "muted small",
          "No matching account. Teammates can create their own account from the sign-in screen."));
        return;
      }
      for (const user of data.users) results.append(userResultRow(user, board, onChanged, messageTarget));
    } catch (error) {
      if (mine !== version) return;
      results.replaceChildren();
      notify(messageTarget, error.message, true);
      results.append(node("p", "muted small", error.message));
    }
  };
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 260); });
  return section;
}

function userResultRow(user, board, onChanged, messageTarget) {
  const row = node("div", "people-result");
  const who = node("div", "people-result-who");
  who.append(avatarNode({avatar_color: user.avatar_color}, user.name));
  const copy = node("div", "people-result-copy");
  const title = node("div", "people-result-title");
  title.append(node("strong", "", user.name));
  if (user.is_owner) title.append(node("span", "account-pill is-owner", "Owner"));
  copy.append(title, node("span", "people-handle", "@" + user.username));
  if (user.skills.length) copy.append(skillChips(user.skills, 3));
  who.append(copy);
  row.append(who);

  const actions = node("div", "people-result-actions");
  if (user.in_board && user.board_status === "active") {
    actions.append(node("span", "account-pill is-active", "Member"));
  } else if (user.in_board && user.board_status === "pending") {
    actions.append(node("span", "account-pill is-invited", "Pending"));
  } else {
    const add = button("Add", "button-primary");
    add.addEventListener("click", () => action(add, messageTarget, async () => {
      const result = await api(`/api/v1/team-boards/${board.id}/members`,
        json("POST", {user_id: user.user_id, role: "member"}));
      notify(messageTarget, result.message || "Added.");
      await loadTeams();
      onChanged();
    }));
    actions.append(add);
  }
  row.append(actions);
  return row;
}

function joinCodeHint(board) {
  const box = node("div", "join-code-hint");
  const copy = node("div", "join-code-hint-copy");
  copy.append(node("strong", "", "Invite with a join code"),
    node("p", "muted small", "Share the code once, then rotate it if it leaks. A new code voids the old one."));
  box.append(copy);
  if (board.is_owner) {
    const open = button("Generate code", "button-quiet");
    open.addEventListener("click", () => showJoinCode(board));
    box.append(open);
  } else {
    box.append(node("span", "muted small", "Ask the board owner for the join code."));
  }
  return box;
}

function legacyPersonRow(person) {
  const row = node("div", "people-result");
  const who = node("div", "people-result-who");
  who.append(avatarNode(person, person.name));
  const copy = node("div", "people-result-copy");
  copy.append(node("strong", "", person.name));
  if (person.username) copy.append(node("span", "people-handle", "@" + person.username));
  if (person.skills.length) copy.append(skillChips(person.skills, 3));
  who.append(copy);
  row.append(who);
  const actions = node("div", "people-result-actions");
  if (state.user?.is_admin) {
    const invite = button("Invite", "button-quiet");
    invite.addEventListener("click", () => action(invite, "#team-message", async () => {
      const result = await api("/api/v1/auth/invitations", json("POST", {person_id: person.id}));
      const url = new URL(location.href); url.search = ""; url.hash = "invite=" + result.token;
      $("#invite-url").value = url.href; notify("#invite-message"); showDialog($("#invite-dialog"), invite);
    }));
    actions.append(invite);
  }
  row.append(actions);
  return row;
}

// ---- Shared board roster (Members manager + directory) --------------------
async function loadBoardRoster(boardId) {
  return api(`/api/v1/team-boards/${boardId}/members`);
}

function memberRosterSection(board, roster, onChanged) {
  const section = node("section", "member-roster");
  const head = node("div", "section-head");
  head.append(node("h3", "", `${board.name} members`));
  head.append(node("span", "muted small", plural(roster.members.length, "person", "people")));
  section.append(head);
  const pending = roster.members.filter(member => member.status === "pending");
  if (pending.length) {
    const box = node("div", "pending-box");
    box.append(node("strong", "", "Waiting for approval"));
    for (const member of pending) box.append(pendingMemberRow(board, member, roster, onChanged));
    section.append(box);
  }
  const list = node("div", "member-list");
  for (const member of roster.members.filter(item => item.status === "active"))
    list.append(boardMemberRow(member, board, roster, onChanged));
  if (!list.children.length) list.append(node("p", "muted small", "No active members yet."));
  section.append(list);
  return section;
}

function pendingMemberRow(board, member, roster, onChanged) {
  const row = node("div", "member-row member-pending");
  row.append(avatarNode({avatar_color: member.avatar_color}, member.name));
  const copy = node("div", "member-row-copy");
  copy.append(node("strong", "", member.name), node("span", "people-handle", "@" + member.username));
  row.append(copy);
  const actions = node("div", "member-row-actions");
  if (roster.is_owner) {
    const yes = button("Approve", "mini-action primary-action");
    const no = button("Reject", "mini-action");
    yes.addEventListener("click", () => decideJoin(board, member, true, yes));
    no.addEventListener("click", () => decideJoin(board, member, false, no));
    actions.append(yes, no);
  } else actions.append(node("span", "account-pill is-invited", "Pending"));
  row.append(actions);
  return row;
}

function boardMemberRow(member, board, roster, onChanged) {
  const row = node("div", "member-row");
  row.append(avatarNode({avatar_color: member.avatar_color}, member.name));
  const copy = node("div", "member-row-copy");
  const top = node("div", "member-row-top");
  top.append(node("strong", "", member.name), node("span", "people-handle", "@" + member.username));
  copy.append(top);
  const meta = node("div", "member-row-meta");
  if (member.overridden) {
    const pill = node("span", "override-badge", "Custom for board");
    pill.title = "This board carries its own skill list for " + member.name;
    meta.append(pill);
  }
  meta.append(node("span", "muted small", plural(activeCardCount(member.person_id, board.id), "active card")));
  if (member.skills.length) meta.append(skillChips(member.skills, 3));
  copy.append(meta);
  row.append(copy);

  const actions = node("div", "member-row-actions");
  if (member.role === "owner" || member.is_owner) actions.append(rolePill("owner"));
  else if (roster.can_manage && member.status === "active") actions.append(roleSwitch(member, board, onChanged));
  else actions.append(rolePill(member.role));

  if (roster.can_manage || member.user_id === state.user?.id) {
    const edit = button("Edit skills", "mini-action");
    edit.addEventListener("click", () => openSkillEditor(
      {kind:"board", id:board.id, name:board.name}, member, onChanged));
    actions.append(edit);
  }
  if (roster.is_owner && member.role !== "owner" && !member.is_owner) {
    const remove = button("Remove", "mini-action danger-action");
    remove.addEventListener("click", () => {
      if (!confirm(`Remove ${member.name} from “${board.name}”? Their cards on this board become unassigned.`)) return;
      action(remove, "#teams-message", async () => {
        await api(`/api/v1/team-boards/${board.id}/members/${member.user_id}`, {method:"DELETE"});
        notify("#teams-message", `${member.name} removed.`);
        await loadTeams();
        onChanged();
      });
    });
    actions.append(remove);
  }
  row.append(actions);
  return row;
}

function roleSwitch(member, board, onChanged, messageTarget = "#teams-message") {
  const select = document.createElement("select");
  select.className = "role-select";
  select.setAttribute("aria-label", `Role for ${member.name}`);
  select.append(new Option("Member", "member"), new Option("Leader", "leader"));
  select.value = member.role === "leader" ? "leader" : "member";
  select.addEventListener("change", () => {
    const next = select.value;
    select.disabled = true;
    api(`/api/v1/team-boards/${board.id}/members/${member.user_id}`, json("PATCH", {role: next}))
      .then(() => {
        notify(messageTarget, `${member.name} is now a ${ROLE_LABEL[next].toLowerCase()}.`);
        onChanged();
      })
      .catch(error => {
        select.disabled = false;
        select.value = member.role;
        notify(messageTarget, error.message, true);
      });
  });
  return select;
}

// ---- Skill editor: global fallback vs scoped override ---------------------
function openSkillEditor(scope, member, onChanged) {
  // Saving the global profile is a full-record PUT, so keep the canonical
  // person (job title, contact, status, avatar) and send it back untouched
  // instead of letting the skill form reset those fields to their defaults.
  const canonical = scope.kind === "global" ? (personById(member.person_id) || member) : member;
  state.skillsEditor = {
    scope, member: canonical, onChanged,
    global: {skills: canonical.global_skills || canonical.skills || [],
             responsibility: canonical.global_responsibility ?? canonical.responsibility ?? ""},
    scoped: {skills: member.skills || [], responsibility: member.responsibility ?? ""},
    overridden: !!member.overridden,
  };
  const isGlobal = scope.kind === "global";
  $("#skills-scope-word").textContent = scope.kind === "board" ? "team" : "project";
  $("#skills-eyebrow").textContent = isGlobal ? "Global profile" : `Custom for ${scope.name}`;
  $("#skills-heading").textContent = `Skills for ${member.name}.`;
  $("#skills-context").textContent = isGlobal
    ? "This is the profile every board falls back to. Save to update the global skills and responsibility."
    : `A custom list here replaces the global profile only inside “${scope.name}”. Other boards keep the global profile.`;
  $(".skill-scope-toggle").hidden = isGlobal;
  $("#skills-global-view").hidden = isGlobal;
  $("#skills-form").hidden = true;
  $("#skills-reset").hidden = true;
  $("#skills-form [type=submit]").textContent = isGlobal ? "Save global profile" : "Save custom skills";
  if (isGlobal) {
    $("#skills-form").hidden = false;
    $("#skills-responsibility").value = state.skillsEditor.global.responsibility;
    $("#skills-input").value = state.skillsEditor.global.skills.join(", ");
    renderSkillChips();
  } else {
    setSkillMode(state.skillsEditor.overridden ? "custom" : "global", true);
  }
  notify("#skills-message");
  showDialog($("#skills-dialog"), null);
  requestAnimationFrame(() => {
    if (isGlobal || state.skillsEditor?.overridden) $("#skills-responsibility").focus();
    else $("#skills-custom").focus();
  });
}

function setSkillMode(mode, initial = false) {
  const editor = state.skillsEditor;
  if (!editor || editor.scope.kind === "global") return;
  const custom = mode === "custom";
  $("#skills-global").setAttribute("aria-pressed", custom ? "false" : "true");
  $("#skills-custom").setAttribute("aria-pressed", custom ? "true" : "false");
  $("#skills-global-view").hidden = custom;
  $("#skills-form").hidden = !custom;
  if (!custom) {
    const view = $("#skills-global-view");
    view.replaceChildren();
    view.append(node("p", "muted small", "The global profile applies here."));
    if (editor.global.responsibility) view.append(node("p", "identity-resp", editor.global.responsibility));
    view.append(editor.global.skills.length ? skillChips(editor.global.skills)
      : node("p", "bento-empty", "No global skills listed."));
    if (!initial) notify("#skills-message");
  } else {
    const source = editor.overridden ? editor.scoped : editor.global;
    $("#skills-responsibility").value = source.responsibility || "";
    $("#skills-input").value = (source.skills || []).join(", ");
    renderSkillChips();
    $("#skills-reset").hidden = !editor.overridden;
    if (!initial) notify("#skills-message");
  }
}

function renderSkillChips() {
  const box = $("#skills-chips");
  if (!box) return;
  const skills = $("#skills-input").value.split(",").map(value => value.trim()).filter(Boolean).slice(0, 30);
  box.replaceChildren();
  for (const skill of skills) box.append(node("span", "skill-chip", skill));
  if (!skills.length) box.append(node("span", "muted small", "No skills yet."));
}

$("#skills-global").addEventListener("click", () => setSkillMode("global"));
$("#skills-custom").addEventListener("click", () => setSkillMode("custom"));
$("#skills-input").addEventListener("input", renderSkillChips);
$("#skills-form").addEventListener("submit", event => {
  event.preventDefault();
  const editor = state.skillsEditor;
  if (!editor) return;
  const skills = $("#skills-input").value.split(",").map(value => value.trim()).filter(Boolean).slice(0, 30);
  const responsibility = $("#skills-responsibility").value.trim();
  const submit = event.target.querySelector("[type=submit]");
  submit.disabled = true;
  const work = async () => {
    if (editor.scope.kind === "global") {
      const person = editor.member;
      // PersonInput is a full record: resend every profile field so editing
      // skills never clears the job title, contact, status or avatar colour.
      await api(`/api/v1/people/${person.id}`,
        json("PUT", {
          name: person.name, skills, responsibility,
          job_title: person.job_title || "", contact: person.contact || "",
          status: person.status || "", away: !!person.away,
          avatar_color: person.avatar_color || "",
        }));
    } else {
      const base = editor.scope.kind === "board"
        ? `/api/v1/team-boards/${editor.scope.id}` : `/api/v1/projects/${editor.scope.id}`;
      await api(`${base}/members/${editor.member.user_id}/skills`, json("PUT", {skills, responsibility}));
    }
    notify("#skills-message", "Skills saved.");
    await loadPeople();
    editor.onChanged?.();
    setTimeout(() => { if ($("#skills-dialog").open) closeDialog($("#skills-dialog")); }, 400);
  };
  work().catch(error => notify("#skills-message", error.message, true))
    .finally(() => { submit.disabled = false; });
});
$("#skills-reset").addEventListener("click", () => {
  const editor = state.skillsEditor;
  if (!editor || editor.scope.kind === "global") return;
  if (!confirm("Reset to the global profile skills? The custom list for this scope is removed.")) return;
  const base = editor.scope.kind === "board"
    ? `/api/v1/team-boards/${editor.scope.id}` : `/api/v1/projects/${editor.scope.id}`;
  const control = $("#skills-reset");
  control.disabled = true;
  api(`${base}/members/${editor.member.user_id}/skills`, {method:"DELETE"})
    .then(async () => {
      notify("#skills-message", "Reset to global skills.");
      editor.overridden = false;
      await loadPeople();
      editor.onChanged?.();
      setSkillMode("global");
    })
    .catch(error => notify("#skills-message", error.message, true))
    .finally(() => { control.disabled = false; });
});


// Compact card badges open a conversation; there are no board-sized composers.
function setCommentLabel(control, card) {
  control.replaceChildren();
  const icon=node("span","comment-icon");icon.setAttribute("aria-hidden","true");
  control.append(icon,node("span","",String(card.comment_count || 0)));
  control.title="Open comments";
  control.setAttribute("aria-label",`Open discussion for ${card.title}: ${card.comment_count || 0} comments`);
}
function updateCommentCount(id, count) {
  const card = state.cards.find(c=>c.id===id);
  if (card) card.comment_count=count;
  for (const control of document.querySelectorAll(`[data-comment-count="${id}"]`)) {
    if (card) setCommentLabel(control,card);
  }
}
async function postReply(id,text) {
  if (!state.user) throw new Error("Sign in to comment.");
  if (!text.trim()) throw new Error("A comment cannot be blank.");
  await api(`/api/v1/cards/${id}/comments`,json("POST",{text:text.trim()}));
}
function renderThread(items,scrollToEnd=false) {
  const container=$("#thread-messages");
  const atEnd=container.scrollHeight-container.scrollTop-container.clientHeight<48;
  // Avoid announcing/replacing the same messages on every poll.
  const signature=JSON.stringify(items);
  if (container.dataset.signature===signature) return;
  container.dataset.signature=signature;container.replaceChildren();
  if (!items.length) container.append(node("p","muted","No replies yet. Start the discussion."));
  for (const item of items) {
    const row=node("article","thread-message");
    row.dataset.commentId=String(item.id);
    const person=personById(item.author_id);
    const avatar=node("span",avatarClass(person),initials(item.author));
    const copy=node("div","thread-copy");
    const header=node("div","thread-message-header");header.append(node("strong","",item.author));
    const handle=usernameFor(person);
    if (handle) header.append(node("span","thread-handle","@" + handle));
    if(!item.user_id)header.append(node("span","legacy-label","Legacy comment"));
    if (item.created_at) {
      const time=node("time","",new Date(item.created_at).toLocaleString([], {dateStyle:"medium",timeStyle:"short"}));
      time.dateTime=item.created_at;header.append(time);
    }
    copy.append(header,node("p","",item.text));row.append(avatar,copy);container.append(row);
  }
  if (atEnd || scrollToEnd) container.scrollTop=container.scrollHeight;
}
async function refreshThread(scrollToEnd=false) {
  const id=state.threadId,version=state.threadVersion;if (id===null)return;
  const items=await api(`/api/v1/cards/${id}/comments`);
  if (state.threadId!==id || version!==state.threadVersion)return;
  renderThread(items,scrollToEnd);updateCommentCount(id,items.length);
}
function autoGrowTextarea(el) {
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 180) + "px";
}
async function startThread(card, focusComposer=false) {
  state.threadId=card.id; ++state.threadVersion;
  $("#thread-reference").textContent=`Card #${card.id} · refreshes every 8 seconds`;
  $("#thread-text").value="";
  autoGrowTextarea($("#thread-text"));
  const me=selfPerson();
  $("#composer-avatar").textContent=initials(state.user.name);
  if(me)$("#composer-avatar").className=avatarClass(me);
  $("#composer-name").textContent=state.user.name + (state.user.username ? " · @" + state.user.username : "");
  $("#thread-messages").dataset.signature="";$("#thread-messages").textContent="Loading replies…";
  notify("#thread-status");
  try {await refreshThread(true);} catch(e){notify("#thread-status",e.message,true);}
  if (focusComposer) { $("#thread-text").focus(); $("#thread-text").scrollIntoView({block:"center"}); }
}
async function openThread(id,opener) {
  await openCard(id, opener, {focusComposer:true});
}
async function openCardComment(cardId, commentId, opener) {
  await openCard(cardId, opener, {focusComment:commentId});
}
function focusThreadComment(commentId) {
  const rows = [...document.querySelectorAll("#thread-messages .thread-message")];
  const target = rows.find(row => row.dataset.commentId === String(commentId));
  if (!target) return;
  target.classList.add("is-focused");
  target.scrollIntoView({block:"center", behavior:"smooth"});
  setTimeout(() => target.classList.remove("is-focused"), 2000);
}
$("#thread-form").addEventListener("submit",event=>{
  event.preventDefault();const id=state.threadId;const version=state.threadVersion;
  action(event.currentTarget.querySelector("[type=submit]"),"#thread-status",async()=>{
    await postReply(id,$("#thread-text").value);
    if(state.threadId!==id || version!==state.threadVersion)return;
    $("#thread-text").value="";autoGrowTextarea($("#thread-text"));await refreshThread(true);notify("#thread-status","Reply posted.");
  });
});
$("#thread-text").addEventListener("input", event => autoGrowTextarea(event.currentTarget));
setInterval(async()=>{
  if (!$("#card-drawer").open || state.threadId===null || state.threadBusy)return;
  state.threadBusy=true;
  try {await refreshThread();} catch(e) {notify("#thread-status",`Could not refresh replies: ${e.message}`,true);}
  finally{state.threadBusy=false;}
},8000);




// The assistant renders readable, sanitized Markdown, never executable model HTML.
$("#assistant-open").addEventListener("click",event=>{
  if(!state.selectedPRD && !state.history.length && state.projects.some(p=>p.id===$("#project-filter").value))state.chatProjectId=$("#project-filter").value;
  renderBriefSelection();showDialog($("#assistant-dialog"),event.currentTarget);
});
function markdown(target,text) {
  if (!window.marked || !window.DOMPurify) {target.textContent=text;return;}
  const html=marked.parse(text,{breaks:true,gfm:true});
  target.innerHTML=DOMPurify.sanitize(html,{
    ALLOWED_TAGS:["p","br","strong","em","ul","ol","li","h1","h2","h3","h4","h5","h6","blockquote","pre","code","hr","a","table","thead","tbody","tr","th","td","del","s"],
    ALLOWED_ATTR:["href","title"],
    SANITIZE_NAMED_PROPS:true,
  });
  target.querySelectorAll("a").forEach(a=>{a.target="_blank";a.rel="noopener noreferrer";});
}
function drawChat() {
  const history=$("#chat-history");history.replaceChildren();
  history.classList.toggle("is-empty",!state.history.length);
  if (!state.history.length) {
    const welcome=node("div","chat-welcome");welcome.append(node("span","sparkle","✧"),node("h3","","What are you thinking of building?"),node("p","","Describe an idea, a change, or something that feels too big. We’ll break it down together — nothing reaches the board until you approve it."));history.append(welcome);
  }
  for (const m of state.history) {
    const bubble=node("div",`chat-bubble ${m.role}`);bubble.append(node("strong","chat-speaker",m.role==="user" ? "You" : "Planning partner"));
    const body=node("div",m.role==="assistant" ? "markdown" : "user-message");
    if(m.role==="assistant")markdown(body,m.display || m.content);else body.textContent=m.display || m.content;
    bubble.append(body);
    if(m.role==="assistant" && m.citations && m.citations.length){
      const row=node("div","citation-row");
      for(const citation of m.citations){
        const chip=document.createElement("details");chip.className="citation";
        const summary=document.createElement("summary");
        summary.textContent=`${citation.id} · ${citation.source}${citation.page?` · p.${citation.page}`:""}${citation.heading?` · ${citation.heading}`:""}`;
        chip.append(summary,node("p","",citation.excerpt));
        row.append(chip);
      }
      bubble.append(row);
    }
    history.append(bubble);
  }
  history.scrollTop=history.scrollHeight;
  requestAnimationFrame(()=>{history.scrollTop=history.scrollHeight;});
}
function setChatBusy(busy) {
  state.chatBusy=busy;
  for(const selector of ["#chat-form [type=submit]","#clear-chat","#preview-plan","#suggest-assignments","#use-knowledge","#use-agent","#chat-input","#brief-open","#brief-detach","#chat-project"])$(selector).disabled=busy;
  if(!busy)$("#use-knowledge").disabled=state.useAgent;  // keep it off while the agent owns document reads
  $("#proposal-panel").querySelectorAll("button, input, textarea").forEach(b=>{b.disabled=busy;});
}
async function chatAction(work) {
  if(state.chatBusy)return;
  setChatBusy(true);notify("#chat-message");
  try {await work();}catch(e){notify("#chat-message",e.message,true);}
  finally{setChatBusy(false);renderBriefSelection();}
}
function cardName(id){return state.cards.find(c=>c.id===id)?.title || `Card #${id}`;}
function proposalQueue(p) {
  if (state.proposalSelection.id !== p.id) {
    const total = p.kind === "cards" ? (p.data.cards || []).length
      : p.kind === "assignments" ? (p.data.assignments || []).length : 0;
    state.proposalSelection = {id:p.id, selected:Array.from({length:total},(_,i)=>i), edits:{}};
  }
  return state.proposalSelection;
}
function draftSkills(person, projectId) {
  const scoped = projectId ? person.scoped_skills?.[`project:${projectId}`] : null;
  return scoped && scoped.skills && scoped.skills.length ? scoped.skills : (person.skills || []);
}
// Display-only fit hint: match draft words against project-scoped skills first,
// then the global profile. Never written to the board — the assignee stays a
// suggestion until the separate assignment preview is approved.
function suggestAssignee(draft, projectId) {
  const hay = `${draft.title || ""} ${draft.goal || ""} ${(draft.acceptance_criteria || []).join(" ")}`.toLocaleLowerCase();
  let best = null, bestScore = 0;
  for (const person of state.people) {
    let score = 0;
    for (const skill of draftSkills(person, projectId)) {
      const value = String(skill).trim().toLocaleLowerCase();
      if (value && hay.includes(value)) score++;
    }
    if (score > bestScore) { best = person; bestScore = score; }
  }
  return best;
}
function queueStore(selection, index, field, value) {
  selection.edits[index] = {...(selection.edits[index] || {}), [field]:value};
}
function renderProposal() {
  const panel=$("#proposal-panel"), grid=$("#planner-grid");
  panel.replaceChildren();
  const open=!!state.proposal;
  panel.hidden=!open;
  if (grid) grid.classList.toggle("has-queue",open);
  if(!open)return;
  const p=state.proposal;
  const selection=proposalQueue(p);
  const eyebrow = p.kind==="cards" ? "Review drafts before creating"
                 : p.kind==="actions" ? "Review these changes before applying"
                 : "Review assignments before applying";
  const head=node("div","queue-head");
  head.append(node("p","eyebrow",eyebrow));
  if(p.data.prd)head.append(node("p","proposal-source",`From ${p.data.prd.title} · revision ${p.data.prd.revision}`));
  if(p.kind==="cards")head.append(projectBadge(p.data.project_id));
  panel.append(head);
  const list=node("div","proposal-items");
  if(p.kind==="actions") {
    for(const op of p.data.operations) {
      const row=node("article","proposed-assignment");
      const pv=op.preview||{};
      if(op.tool==="create_card"){const w=pv.will_create||{};row.append(node("strong","","Create card"),node("p","",w.title||""),node("p","muted small",(w.acceptance_criteria||[]).length+" acceptance criteria · starts in Spec"));}
      else if(op.tool==="move_card"){const w=pv.will_move||{};row.append(node("strong","",`Move: ${w.title||("card #"+w.card_id)}`),node("span","assignment-choice",`${w.from} → ${w.to}`));}
      else if(op.tool==="add_comment"){const w=pv.will_comment||{};row.append(node("strong","",`Comment on ${w.title||("card #"+w.card_id)}`),node("p","muted small",w.text||""));}
      list.append(row);
    }
  } else if(p.kind==="cards") {
    const projectId=p.data.project_id;
    p.data.cards.forEach((card,index)=>{
      const edit=selection.edits[index] || {};
      const item=node("article","queue-card");
      const top=node("div","queue-card-top");
      const check=node("label","queue-check");
      const box=document.createElement("input");box.type="checkbox";box.checked=selection.selected.includes(index);
      box.setAttribute("aria-label",`Approve draft ${index+1}: ${card.title}`);
      box.addEventListener("change",()=>{
        const at=selection.selected.indexOf(index);
        if(box.checked && at<0)selection.selected.push(index);
        if(!box.checked && at>=0)selection.selected.splice(at,1);
        renderProposal();
      });
      check.append(box,node("span","","Draft "+(index+1)));
      top.append(check,node("span","queue-stage","Spec"));
      item.append(top);
      const titleLabel=node("label","queue-field");titleLabel.append(node("span","","Title"));
      const title=document.createElement("input");title.className="queue-title";title.maxLength=200;title.value=edit.title ?? card.title;
      title.addEventListener("input",()=>queueStore(selection,index,"title",title.value));
      titleLabel.append(title);item.append(titleLabel);
      const goalLabel=node("label","queue-field");goalLabel.append(node("span","","Goal"));
      const goal=document.createElement("textarea");goal.className="queue-goal";goal.rows=2;goal.value=edit.goal ?? card.goal;
      goal.addEventListener("input",()=>queueStore(selection,index,"goal",goal.value));
      goalLabel.append(goal);item.append(goalLabel);
      const meta=node("div","queue-meta");
      const dueLabel=node("label","queue-field queue-due-field");dueLabel.append(node("span","","Deadline"));
      const due=document.createElement("input");due.type="date";due.value=(edit.due_date ?? card.due_date ?? "").slice(0,10);
      due.addEventListener("input",()=>queueStore(selection,index,"due_date",due.value));
      dueLabel.append(due);meta.append(dueLabel);
      const fit=node("div","queue-fit");
      const person=suggestAssignee(card,projectId);
      fit.append(node("span","queue-fit-label","Suggested assignee"));
      if(person){
        const chip=node("span","queue-person");
        chip.append(node("span",avatarClass(person),initials(person.name)),node("span","",person.name));
        fit.append(chip);
      } else fit.append(node("strong","muted small","No skill match — leave unassigned"));
      meta.append(fit);item.append(meta);
      if(card.key){
        const names=(card.depends_on || []).map(key=>p.data.cards.find(c=>c.key===key)?.title || key);
        item.append(node("p","queue-prereq",names.length ? "After: "+names.join(" · ") : "No prerequisites in this plan"));
        if(card.source_passages?.length)item.append(node("p","queue-prereq","From brief passages: "+card.source_passages.join(" · ")));
      }
      list.append(item);
    });
  } else {
    p.data.assignments.forEach((assignment,index)=>{
      const row=node("article","proposed-assignment queue-assignment");
      const check=node("label","queue-check");
      const box=document.createElement("input");box.type="checkbox";box.checked=selection.selected.includes(index);
      box.setAttribute("aria-label",`Approve assignment ${index+1}`);
      box.addEventListener("change",()=>{
        const at=selection.selected.indexOf(index);
        if(box.checked && at<0)selection.selected.push(index);
        if(!box.checked && at>=0)selection.selected.splice(at,1);
        renderProposal();
      });
      check.append(box);
      const person=state.people.find(p=>p.id===assignment.person_id);
      row.append(check,node("strong","",cardName(assignment.card_id)),node("span","assignment-choice",person ? `→ ${person.name}` : "→ Leave unassigned"),node("p","muted small",assignment.reason));
      list.append(row);
    });
  }
  panel.append(list);
  const total = p.kind==="cards" ? p.data.cards.length : p.kind==="assignments" ? p.data.assignments.length : 0;
  const controls=node("div","proposal-actions");
  if(p.kind==="cards" || p.kind==="assignments"){
    panel.append(node("p","muted small",`${selection.selected.length} of ${total} selected. Nothing is ${p.kind==="cards"?"created":"applied"} until you approve. Preview expires after 30 minutes.`));
    const confirm=button(p.kind==="cards" ? `Approve ${selection.selected.length} selected to Board` : `Apply ${selection.selected.length} selected`,"button-primary");
    confirm.id="confirm-proposal";confirm.disabled=!selection.selected.length;
    confirm.addEventListener("click",()=>chatAction(confirmProposal));
    controls.append(confirm);
  } else {
    panel.append(node("p","muted small","Nothing is applied until you approve. Preview expires after 30 minutes."));
    const confirm=button("Apply these changes","button-primary");confirm.id="confirm-proposal";
    confirm.addEventListener("click",()=>chatAction(confirmProposal));
    controls.append(confirm);
  }
  const revise=button("Change this");revise.addEventListener("click",()=>chatAction(async()=>{
    await cancelProposal();$("#chat-input").placeholder="Tell me what should change…";$("#chat-input").focus();
  }));
  const dismiss=button("Dismiss");dismiss.addEventListener("click",()=>chatAction(cancelProposal));
  controls.append(revise,dismiss);panel.append(controls);
}
async function cancelProposal() {
  if(!state.proposal)return;
  try {
    await api(`/api/v1/assistant/proposals/${state.proposal.id}/cancel`,json("POST",{conversation_id:state.chatId}));
    state.proposal=null;state.proposalSelection={selected:[],edits:{}};renderProposal();notify("#chat-message","Preview dismissed. No changes were applied.");
  } catch(error) {
    if (/^HTTP (404|409|410):/.test(error.message)) {
      state.proposal=null;state.proposalSelection={selected:[],edits:{}};renderProposal();
      await loadBoard();
      notify("#chat-message","Preview cleared from this tab. Any previously saved changes remain on the board.");
      return;
    }
    throw error;
  }
}
async function requestAssistant(content,mode="discuss",targets=[]) {
  const previous=state.history.slice();
  if(previous.length>=38 || previous.reduce((n,m)=>n+m.content.length,0)+content.length>43000)throw new Error("This conversation is full. Start a new conversation before continuing.");
  state.history.push({role:"user",content});state.proposal=null;renderProposal();drawChat();
  notify("#chat-message",mode==="plan" ? "Drafting cards for your review…" : mode==="assign" ? "Matching tasks to your team…" : "Thinking…");
  try {
    const messages=state.history.map(({role,content})=>({role,content}));
    let result;
    if(state.useAgent && mode==="discuss"){
      result=await api("/api/v1/assistant/agent",json("POST",{
        conversation_id:state.chatId,messages,project_id:state.chatProjectId,
      }));
    }else if(mode==="plan" && state.selectedPRD){
      if(messages.length>30 || messages.reduce((n,m)=>n+m.content.length,0)>18000)throw new Error("Start a new conversation for this brief; the breakdown discussion is too long.");
      result=await api(`/api/v1/prds/${state.selectedPRD.id}/breakdown`,json("POST",{
        conversation_id:state.chatId,expected_revision:state.selectedPRD.revision,messages,
      }));
    }else{
      result=await api("/api/v1/assistant/chat",json("POST",{
        conversation_id:state.chatId,mode,target_card_ids:targets,messages,project_id:state.chatProjectId,
        use_knowledge:state.useKnowledge && mode==="discuss",
        ...(state.selectedPRD && mode!=="assign" ? {prd_id:state.selectedPRD.id,prd_revision:state.selectedPRD.revision} : {}),
      }));
    }
    result.citations = result.citations || [];
    const context=result.proposal ? `\nDraft proposal data (not applied): ${JSON.stringify(result.proposal.data)}` : "";
    state.history.push({role:"assistant",content:result.message+context,display:result.message,citations:result.citations});
    state.proposal=result.proposal || null;
    state.proposalSelection={selected:[],edits:{}};
    drawChat();renderProposal();
    notify("#chat-message",`${result.model === "application" ? "Workspace" : "Answered by "+result.model}. No changes applied by this message.`);
  }catch(error){state.history=previous;drawChat();throw error;}
}
function assignmentTargets() {
  const ids=state.lastCreated.length ? state.lastCreated : state.cards.filter(c=>!c.assignee && c.stage!=="Done" && (!state.chatProjectId || c.project_id===state.chatProjectId)).map(c=>c.id);
  if(!ids.length)throw new Error("There are no target cards. Create cards first, or unassign a card you want to allocate.");
  if(ids.length>12)throw new Error("This preview supports up to 12 cards. Start with a smaller plan.");
  return ids;
}
async function confirmProposal() {
  const proposal=state.proposal;if(!proposal)return;
  const selection=proposalQueue(proposal);
  const body={conversation_id:state.chatId,approve:true};
  if(proposal.kind==="cards" || proposal.kind==="assignments"){
    const indexes=[...selection.selected].sort((a,b)=>a-b);
    if(!indexes.length)throw new Error("Select at least one draft to approve.");
    body.selected_indexes=indexes;
    if(proposal.kind==="cards"){
      body.edits=[];
      for(const index of indexes){
        const edit=selection.edits[index];if(!edit)continue;
        const merged={index};
        if(edit.title!==undefined){
          if(!edit.title.trim())throw new Error(`Draft ${index+1} needs a title before it can be approved.`);
          merged.title=edit.title.trim();
        }
        if(edit.goal!==undefined){
          if(!edit.goal.trim())throw new Error(`Draft ${index+1} needs a goal before it can be approved.`);
          merged.goal=edit.goal.trim();
        }
        if(edit.due_date!==undefined)merged.due_date=edit.due_date || null;
        if(Object.keys(merged).length>1)body.edits.push(merged);
      }
    }
  }
  let receipt;
  try{
    receipt=await api(`/api/v1/assistant/proposals/${proposal.id}/confirm`,json("POST",body));
  }catch(error){
    if(error.message.startsWith("HTTP 404") || error.message.startsWith("HTTP 409") || error.message.startsWith("HTTP 410")){state.proposal=null;state.proposalSelection={selected:[],edits:{}};renderProposal();}
    throw error;
  }
  state.proposal=null;state.proposalSelection={selected:[],edits:{}};renderProposal();state.loadVersion++;
  receipt.cards.forEach(upsert);
  state.history.push({role:"assistant",content:`Application receipt: ${receipt.message} Card IDs: ${receipt.cards.map(c=>c.id).join(", ")}.`,display:receipt.message});drawChat();
  if(receipt.kind==="cards") {
    state.lastCreated=receipt.cards.map(c=>c.id);$("#suggest-assignments").hidden=false;
    // Card creation is already committed. Failure to draft assignments must not
    // hide that success or create the cards a second time.
    try {
      await requestAssistant("The application created these cards: "+receipt.cards.map(c=>`#${c.id} ${c.title}`).join("; ")+". Suggest who should own each one and ask for my approval before assigning.","assign",state.lastCreated);
    } catch(error) {notify("#chat-message",`${receipt.message} Assignment suggestions failed: ${error.message} Use Suggest assignments to retry.`,true);}
  }else notify("#chat-message",receipt.message);
}
$("#preview-plan").addEventListener("click",()=>chatAction(async()=>{
  const input=$("#chat-input");const draft=input.value.trim();
  await requestAssistant(draft ? `${draft}\nPrepare a card preview for the agreed plan.` : "Prepare a card preview for the plan we have discussed.","plan");input.value="";
}));
$("#suggest-assignments").addEventListener("click",()=>chatAction(()=>requestAssistant("Suggest assignments for these cards using our team's skills. Ask before applying them.","assign",assignmentTargets())));
$("#clear-chat").addEventListener("click",()=>chatAction(async()=>{
  if(state.history.length && !confirm("Start a new conversation? This clears the conversation in this tab, not your cards."))return;
  if(state.proposal)await cancelProposal();
  state.history=[];state.chatId=crypto.randomUUID();state.proposal=null;state.proposalSelection={selected:[],edits:{}};state.lastCreated=[];
  $("#suggest-assignments").hidden=true;drawChat();renderProposal();notify("#chat-message");
}));
$("#chat-form").addEventListener("submit",event=>{
  event.preventDefault();const input=$("#chat-input");const content=input.value.trim();if(!content)return;
  chatAction(async()=>{
    const deleteMatch=content.trim().match(/^delete project\s+(.+?)\s*[.!]?$/i);
    if(deleteMatch || /^delete this project[.!]?$/i.test(content.trim())){
      await loadProjects();
      const requested=deleteMatch?.[1].replace(/^["']|["']$/g,"").trim();
      const project=requested ? state.projects.find(p=>p.name.toLocaleLowerCase()===requested.toLocaleLowerCase()) : state.projects.find(p=>p.id===state.chatProjectId);
      if(!project)throw new Error("Use: delete project Exact project name. Or select a Planning project and type: delete this project. Nothing was deleted.");
      if(state.proposal)await cancelProposal();
      state.history.push({role:"user",content},{role:"assistant",content:"Review the deletion preview and type the exact project name before confirming. Nothing has been deleted."});drawChat();
      await reviewProjectDeletion(project.id,$("#assistant-dialog"));input.value="";return;
    }
    const normalized=content.toLowerCase().replace(/[.!?]+$/g,"").trim();
    if(state.proposal && ["yes","confirm","approve","go ahead","yes do it","yes assign them"].includes(normalized)) {
      await confirmProposal();input.value="";return;
    }
    const wantsPlan=/^(deploy|create|apply|put) (?:(?:the|this|my|our|these) )?(plan|cards|tasks)(?: (?:please|now|on the board))?$/.test(normalized);
    const wantsAssignment=/^(suggest assignments|assign them|assign the cards|assign these cards)$/.test(normalized);
    await requestAssistant(content,wantsPlan ? "plan" : wantsAssignment ? "assign" : "discuss",wantsAssignment ? assignmentTargets() : []);
    input.value="";
  });
});
async function loadBoardSwitcher() {
  /* The board you work in, not just the boards you manage: switching POSTs the
     selection and reloads so every view re-derives from the new board. */
  const select = $("#board-switcher");
  if (!select) return;
  try {
    const [boards, selection] = await Promise.all([
      api("/api/v1/team-boards"), api("/api/v1/team-boards/selection")]);
    const mine = boards.boards || [];
    select.replaceChildren(...mine.map(b => {
      const option = document.createElement("option");
      option.value = String(b.id); option.textContent = b.name;
      return option;
    }));
    if (selection.board_id != null) select.value = String(selection.board_id);
    // The caller's role on the board they are working in (owner|leader|member),
    // so destructive card actions can be hidden when the backend would 403.
    state.boardRole = mine.find(b => String(b.id) === select.value)?.role || null;
    select.disabled = mine.length <= 1;
    select.onchange = async () => {
      select.disabled = true;
      try {
        await api(`/api/v1/team-boards/${select.value}/select`, json("POST", {}));
        location.reload();
      } catch (error) { toastError(error.message); select.disabled = false; }
    };
  } catch (error) { /* optional chrome: the board itself still works without it */ }
}

async function enterWorkspace(user) {
  state.user=user;$("#auth-screen").hidden=true;$("#workspace").hidden=false;
  const selfNow=personById(user.person_id);
  $("#account-open").replaceChildren(selfNow?avatarNode(selfNow,user.name):node("span","avatar",initials(user.name)),node("span","account-name",user.name));
  $("#account-description").textContent=`${user.name} · @${user.username}${user.is_admin ? " · Workspace owner" : ""}`;
  setView("board", null); // a previous session's view never survives logout
  setBoardView("kanban");
  // One failing panel must never bounce a signed-in user back to the login
  // screen (a 500 used to look exactly like a lost session). Load each panel
  // independently, keep the workspace visible, and report what failed.
  const failed = [];
  const settle = async (label, work) => {
    try { await work(); } catch (error) { failed.push(`${label}: ${error.message}`); }
  };
  await settle("board switcher", loadBoardSwitcher);
  await settle("projects", loadProjects);
  await Promise.all([settle("board", loadBoard), settle("people", loadPeople)]);
  await Promise.all([settle("directory", loadDirectory), settle("teams", loadSavedTeams),
    settle("people directory", loadWorkplaceDirectory), settle("notifications", loadNotifications)]);
  renderBoard();
  if (failed.length) notify("#message", failed[0], true);
}
function expireSession() {
  state.selectedPRD=null;state.briefs=[];state.projects=[];state.chatProjectId=null;renderProjectOptions();renderBriefSelection();
  state.teams=[];state.teamEdit=null;state.savedTeams=[];state.workplace=[];
  state.notifications={items:[],total:0};state.squadEdit=null;state.inviteBoard=null;
  state.inviteSelection={users:new Set(),teams:new Set()};
  state.teamDirectory={view:"people",layout:"grid",teamFilter:null,query:""};state.peopleBoard=null;state.skillsEditor=null;
  state.knowledgeDocs=[];state.knowledgePending=[];renderKnowledgePending();
  state.authEpoch++;state.user=null;state.cards=[];state.people=[];state.history=[];state.proposal=null;
  state.threadId=null;state.threadVersion++;state.loadVersion++;state.chatId=crypto.randomUUID();
  state.boardView="kanban";state.calendar=null;state.collapsed={};state.deadlineFilter="";state.directory={};state.meTabs={};
  state.selectedCard=null;state.prereqOpen=false;
  state.lastCreated=[];$("#suggest-assignments").hidden=true;drawChat();renderProposal();
  for (const dialog of document.querySelectorAll("dialog[open]"))dialog.close();
  $("#board").replaceChildren();$("#workspace").hidden=true;$("#auth-screen").hidden=false;
  configureAuth("login");
}
function configureAuth(mode, name="") {
  state.authMode=mode;const setup=mode==="setup",invite=mode==="invite";
  if(!setup)$("#auth-profile-field").hidden=true;
  $("#auth-screen").hidden=false;$("#auth-name-field").hidden=!setup;$("#auth-name").required=setup;
  $("#auth-heading").textContent=setup ? "Create your workspace." : invite ? `Welcome, ${name}.` : "Sign in.";
  $("#auth-eyebrow").textContent=setup ? "A fresh start" : invite ? "You’re invited" : "Welcome back";
  $("#auth-description").textContent=setup ? "Choose your owner account. You can invite your team next." : invite ? "Choose your own login to join the shared board." : "Your cards and conversations are waiting.";
  $("#auth-submit").textContent=setup ? "Create workspace" : invite ? "Join workspace" : "Sign in";
  $("#auth-password").autocomplete=setup || invite ? "new-password" : "current-password";
  $("#password-hint").textContent=setup || invite ? "Use at least 12 characters. A unique passphrase works well." : "Use the password you chose for this workspace.";
  $("#auth-help").textContent=setup ? "Saved on this computer in a local SQLite database." : invite ? "This invitation is personal and can only be used once." : "New to Zero Magic? Choose Create account to register your own login.";
  $("#auth-seg").hidden = mode !== "login";
  setAuthPane("signin");
}

// ---- Sign-in / Create-account panes + the 2-step registration controller ----
function setAuthPane(name) {
  $("#auth-signin").hidden = name !== "signin";
  $("#auth-register").hidden = name !== "register";
  $("#seg-login").setAttribute("aria-pressed", name === "signin" ? "true" : "false");
  $("#seg-register").setAttribute("aria-pressed", name === "register" ? "true" : "false");
  if (name === "register") { initRegister(); } else { notify("#auth-error"); }
}
const REG_SUGGEST = ["Python", "FastAPI", "SQLite", "Testing", "UI Design", "Documentation"];
function regInitials(name) { const parts = (name || "").trim().split(/\s+/).filter(Boolean).slice(0, 2); return parts.length ? parts.map(s => s[0].toUpperCase()).join("") : "?"; }
function syncRegAvatar() { const av = $("#reg-avatar"); av.textContent = regInitials($("#reg-name").value); av.className = "reg-avatar" + (state.reg.avatar ? (" avatar-" + state.reg.avatar) : ""); }
function showRegStep(n) {
  state.reg.step = n;
  for (const pane of $("#auth-register").querySelectorAll(".reg-pane")) pane.hidden = Number(pane.dataset.pane) !== n;
  $("#reg-progress").textContent = n === 1 ? "Step 1 of 2 · Account" : "Step 2 of 2 · Profile & Skills";
  for (const dot of $("#auth-register").querySelectorAll(".reg-step")) { const s = Number(dot.dataset.step); dot.classList.toggle("is-active", s === n); dot.classList.toggle("is-done", s < n); }
  $("#reg-rail").classList.toggle("is-2", n === 2);
  notify("#reg-error");
}
function initRegister() { renderRegColors(); renderRegSuggest(); syncRegAvatar(); showRegStep(1); }
function renderRegColors() {
  const row = $("#reg-colors");
  const mk = (cls, label, color) => { const b = button("", "color-swatch " + cls); b.title = label; b.setAttribute("aria-label", label + " avatar"); b.dataset.color = color; b.setAttribute("aria-pressed", state.reg.avatar === color ? "true" : "false"); b.addEventListener("click", () => { state.reg.avatar = color; for (const s of row.children) s.setAttribute("aria-pressed", s.dataset.color === color ? "true" : "false"); syncRegAvatar(); }); return b; };
  if (!row.dataset.built) { row.replaceChildren(mk("swatch-none", "No tint", "")); for (const name of PALETTE) row.append(mk("swatch-" + name, name.charAt(0).toUpperCase() + name.slice(1), name)); row.dataset.built = "1"; }
}
function renderRegSuggest() {
  const box = $("#reg-suggest"); if (box.dataset.built) return; box.replaceChildren();
  for (const s of REG_SUGGEST) { const c = button("+ " + s, "suggest-chip"); c.addEventListener("click", () => addRegSkill(s)); box.append(c); }
  box.dataset.built = "1";
}
function renderRegTags() {
  const input = $("#reg-skill-input"), wrap = $("#reg-tag-input");
  wrap.querySelectorAll(".tag").forEach(t => t.remove());
  state.reg.skills.forEach((s, i) => {
    const chip = node("span", "tag", s); const x = button("×", "tag-remove"); x.setAttribute("aria-label", "Remove " + s);
    x.addEventListener("click", () => { state.reg.skills.splice(i, 1); renderRegTags(); });
    chip.append(x); wrap.insertBefore(chip, input);
  });
}
function addRegSkill(raw) {
  const value = (raw || "").trim().replace(/,+$/, "");
  if (!value || state.reg.skills.length >= 30) return;
  if (!state.reg.skills.some(s => s.toLowerCase() === value.toLowerCase())) state.reg.skills.push(value);
  renderRegTags();
}
function slugify(value) { return value.toLowerCase().replace(/[^a-z0-9_.-]/g, "").slice(0, 40); }
function passwordStrength(pw) {
  if (!pw) return { w: 0, label: "", cls: "" };
  let score = 0;
  if (pw.length >= 12) score++; if (pw.length >= 16) score++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
  if (/[0-9]/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  if (score <= 1) return { w: 20, label: "Weak", cls: "" };
  if (score <= 2) return { w: 45, label: "Fair", cls: "" };
  if (score <= 3) return { w: 72, label: "Good", cls: "mid" };
  return { w: 100, label: "Strong", cls: "strong" };
}
function showRegError(message) { notify("#reg-error", message, true); }
function resetRegistrationForm() {
  state.reg = { step: 1, skills: [], avatar: "", username: "", available: null };
  $("#register-form").reset(); renderRegTags(); syncRegAvatar();
  for (const s of $("#reg-colors").children) s.setAttribute("aria-pressed", "false");
  $("#reg-strength-bar").style.width = "0"; $("#reg-strength-label").textContent = "";
  const st = $("#reg-username-status"); st.className = "field-status"; st.textContent = "";
  showRegStep(1);
}
let regUserTimer = null;
$("#reg-name").addEventListener("input", syncRegAvatar);
$("#reg-username").addEventListener("input", event => {
  const slugged = slugify(event.target.value);
  if (slugged !== event.target.value) event.target.value = slugged;
  state.reg.username = slugged; state.reg.available = null;
  const status = $("#reg-username-status"); status.className = "field-status"; status.textContent = "";
  clearTimeout(regUserTimer);
  if (slugged.length < 3) return;
  regUserTimer = setTimeout(async () => {
    try {
      const r = await api("/api/v1/auth/check-username?username=" + encodeURIComponent(slugged));
      if (state.reg.username !== slugged) return; // a newer keystroke won
      state.reg.available = r.available ? true : false;
      status.textContent = r.available ? "✓ Available" : "That username is already taken.";
      status.classList.add(r.available ? "available" : "taken");
    } catch (e) { /* stay neutral if the probe fails */ }
  }, 300);
});
for (const toggle of document.querySelectorAll(".pwd-toggle")) {
  toggle.addEventListener("click", () => {
    const input = $("#" + toggle.dataset.target);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    toggle.textContent = show ? "Hide" : "Show";
    toggle.setAttribute("aria-pressed", show ? "true" : "false");
    toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
}
$("#reg-password").addEventListener("input", event => {
  const s = passwordStrength(event.target.value);
  const bar = $("#reg-strength-bar"); bar.style.width = s.w + "%";
  bar.classList.toggle("mid", s.cls === "mid"); bar.classList.toggle("strong", s.cls === "strong");
  $("#reg-strength-label").textContent = s.label;
});
$("#reg-skill-input").addEventListener("keydown", event => {
  if (event.key === "," || event.key === "Enter") { event.preventDefault(); addRegSkill(event.target.value); event.target.value = ""; }
  else if (event.key === "Backspace" && !event.target.value && state.reg.skills.length) { state.reg.skills.pop(); renderRegTags(); }
});
$("#reg-skill-input").addEventListener("blur", event => { if (event.target.value.trim()) { addRegSkill(event.target.value); event.target.value = ""; } });
$("#reg-tag-input").addEventListener("click", event => { if (event.target === event.currentTarget) $("#reg-skill-input").focus(); });
$("#reg-next").addEventListener("click", () => {
  const name = $("#reg-name").value.trim(), username = $("#reg-username").value.trim();
  const password = $("#reg-password").value, confirm = $("#reg-confirm").value;
  if (!name) return showRegError("Enter your full name.");
  if (username.length < 3) return showRegError("Pick a username of at least 3 characters.");
  if (state.reg.available === false) return showRegError("That username is taken — try another.");
  if (state.reg.available === null) return showRegError("Still checking that username — wait a moment or choose another.");
  if (password.length < 12) return showRegError("Use at least 12 characters for your password.");
  if (password !== confirm) return showRegError("The two passwords do not match.");
  showRegStep(2);
});
$("#reg-back").addEventListener("click", () => showRegStep(1));
$("#reg-back-to-login").addEventListener("click", () => setAuthPane("signin"));
$("#seg-login").addEventListener("click", () => setAuthPane("signin"));
$("#seg-register").addEventListener("click", () => setAuthPane("register"));
$("#register-form").addEventListener("submit", event => {
  event.preventDefault();
  const body = { name: $("#reg-name").value.trim(), username: $("#reg-username").value.trim().toLowerCase(),
    password: $("#reg-password").value, avatar_color: state.reg.avatar, skills: state.reg.skills,
    responsibility: $("#reg-responsibility").value.trim() };
  const code = $("#reg-joincode").value.trim(); if (code) body.join_code = code;
  action($("#reg-submit"), "#reg-error", async () => {
    const user = await api("/api/v1/auth/register", json("POST", body));
    resetRegistrationForm();
    await enterWorkspace(user);
  });
});
$("#auth-profile").addEventListener("change",()=>{const select=$("#auth-profile");if(select.value)$("#auth-name").value=select.selectedOptions[0].textContent;});
$("#auth-form").addEventListener("submit",event=>{
  event.preventDefault();const form=event.currentTarget;
  action($("#auth-submit"),"#auth-error",async()=>{
    const body={username:$("#auth-username").value.trim(),password:$("#auth-password").value};
    if(state.authMode==="setup"){body.name=$("#auth-name").value.trim();if($("#auth-profile").value)body.person_id=Number($("#auth-profile").value);}
    if(state.authMode==="invite")body.token=state.inviteToken;
    const route=state.authMode==="invite" ? "accept-invite" : state.authMode;
    const user=await api(`/api/v1/auth/${route}`,json("POST",body));
    form.reset();state.inviteToken=null;await enterWorkspace(user);
  });
});
$("#account-open").addEventListener("click",event=>{renderAccountProfile();showDialog($("#account-dialog"),event.currentTarget);});
$("#account-form").addEventListener("submit",saveAccountProfile);
$("#account-skills").addEventListener("input",renderAccountSkillChips);
$("#account-copy-username").addEventListener("click",async()=>{
  const value=$("#account-username").value;
  try{await navigator.clipboard.writeText(value);notify("#account-message",`${value} copied to the clipboard.`);}
  catch{ $("#account-username").select();notify("#account-message","Select the handle and press Ctrl+C to copy it."); }
});
$("#sign-out").addEventListener("click",event=>action(event.currentTarget,"#account-message",async()=>{
  if(state.chatBusy)throw new Error("Wait for the current assistant action to finish before signing out.");
  await api("/api/v1/auth/logout",json("POST",{}));expireSession();$("#auth-form").reset();notify("#auth-error");
}));
$("#copy-invite").addEventListener("click",event=>action(event.currentTarget,"#invite-message",async()=>{
  try{await navigator.clipboard.writeText($("#invite-url").value);notify("#invite-message","Link copied. Share it privately.");}
  catch{ $("#invite-url").select();notify("#invite-message","Select the link and press Ctrl+C to copy it.");}
}));
// Saved project briefs: text files only, explicit save/use, never automatic writes.
function renderBriefSelection(){
  $("#selected-brief").textContent=state.selectedPRD ? `${state.selectedPRD.title} · revision ${state.selectedPRD.revision}` : "No brief selected";
  $("#brief-open").textContent=state.selectedPRD ? "Change" : "+ Add";
  $("#brief-detach").hidden=!state.selectedPRD;
  $("#chat-project").value=state.selectedPRD?.project_id || state.chatProjectId || "";
  $("#chat-project").disabled=!!state.selectedPRD || state.chatBusy;
  const project=state.projects.find(p=>p.id===$("#chat-project").value);
  const dot=$("#chat-project-dot");
  if(dot)dot.className=`context-dot project-${project?.color || "none"}`;
}
function briefCount(){
  $("#brief-counter").textContent=`${$("#brief-content").value.length.toLocaleString()} / 18,000 characters · minimum 80`;
}
function fillBrief(document=null){
  state.briefLoadVersion=(state.briefLoadVersion || 0)+1;
  state.briefEdit=document;state.briefSource=document?.source_name || "Pasted brief";state.briefDirty=false;
  $("#brief-project").value=document?.project_id || (document ? "" : state.chatProjectId || "");
  $("#brief-title").value=document?.title || "";$("#brief-content").value=document?.content || "";$("#brief-file").value="";
  const editable=!document || document.owner_id===state.user.id || state.user.is_admin;
  $("#brief-project").disabled=!editable;$("#brief-title").readOnly=$("#brief-content").readOnly=!editable;$("#brief-file").disabled=!editable;$(".file-button").hidden=!editable;
  $("#brief-save").textContent=editable ? "Save and use brief" : "Use this brief";briefCount();notify("#brief-message");
}
async function openBrief(opener){
  const dialog=$("#brief-dialog"), assistant=$("#assistant-dialog");
  if(dialog.open)return;
  const version=state.briefOpenVersion=(state.briefOpenVersion || 0)+1;
  const epoch=state.authEpoch;
  const select=$("#brief-library");
  select.replaceChildren(new Option("New brief",""));
  fillBrief();
  // Use one modal at a time, and show the form before waiting for the API.
  dialog._returnToAssistant=assistant.open;
  if(assistant.open)assistant.close();
  showDialog(dialog,opener);
  const controls=[...dialog.querySelectorAll("input,textarea,select,button:not([data-close])")];
  controls.forEach(el=>el.disabled=true);
  notify("#brief-message","Loading saved briefs…");
  try{
    const briefs=await api("/api/v1/prds");
    if(!dialog.open || version!==state.briefOpenVersion || epoch!==state.authEpoch)return;
    if(!Array.isArray(briefs))throw new Error("The saved brief list is invalid. Please restart the updated server.");
    state.briefs=briefs;
    for(const doc of briefs)select.add(new Option(`${doc.title} · r${doc.revision}`,doc.id));
    if(state.selectedPRD){
      const doc=await api(`/api/v1/prds/${state.selectedPRD.id}`);
      if(!dialog.open || version!==state.briefOpenVersion || epoch!==state.authEpoch)return;
      select.value=doc.id;fillBrief(doc);
    }
    notify("#brief-message");
  }catch(error){
    if(dialog.open && version===state.briefOpenVersion && epoch===state.authEpoch)
      notify("#brief-message",`Could not load saved briefs. You can still draft a new brief here. ${error.message}`,true);
  }finally{
    if(version===state.briefOpenVersion){
      controls.forEach(el=>el.disabled=false);
      $("#brief-file").disabled=$("#brief-title").readOnly;$("#brief-project").disabled=$("#brief-title").readOnly;
    }
  }
}
$("#brief-dialog").addEventListener("close",()=>{
  state.briefOpenVersion=(state.briefOpenVersion || 0)+1;
  const dialog=$("#brief-dialog");
  if(dialog._returnToAssistant && state.user && !$("#workspace").hidden){
    dialog._returnToAssistant=false;
    showDialog($("#assistant-dialog"),$("#assistant-open"));
    $("#brief-open").focus();
  }
});
async function resetBriefConversation(document){
  if(state.proposal)await cancelProposal();
  state.history=[];state.chatId=crypto.randomUUID();state.proposal=null;state.proposalSelection={selected:[],edits:{}};state.lastCreated=[];$("#suggest-assignments").hidden=true;$("#chat-input").value="";
  state.selectedPRD=document ? {id:document.id,title:document.title,revision:document.revision,project_id:document.project_id || null} : null;
  if(document)state.chatProjectId=document.project_id || null;
  drawChat();renderProposal();renderBriefSelection();notify("#chat-message",document ? "Brief attached. Discuss it here, or choose Preview cards. No cards have been created." : "Brief removed. Your saved briefs and board are unchanged.");
}
$("#brief-open").addEventListener("click",event=>{
  const opener=event.currentTarget;
  action(opener,"#chat-message",()=>openBrief(opener));
});
$("#brief-library").addEventListener("change",event=>{
  const select=event.currentTarget, previous=state.briefEdit?.id || "";
  if(state.briefDirty && !confirm("Discard unsaved brief edits?")){select.value=previous;return;}
  if(!select.value){fillBrief();return;}
  const version=++state.briefLoadVersion;
  action(select,"#brief-message",async()=>{const doc=await api(`/api/v1/prds/${select.value}`);if(version===state.briefLoadVersion)fillBrief(doc);});
});
$("#brief-new").addEventListener("click",()=>{
  if(state.briefDirty && !confirm("Discard unsaved brief edits?"))return;
  $("#brief-library").value="";fillBrief();$("#brief-title").focus();
});
for(const id of ["#brief-title","#brief-content","#brief-project"])$(id).addEventListener("input",()=>{state.briefDirty=true;briefCount();});
$("#brief-file").addEventListener("change",async event=>{
  const input=event.currentTarget, file=input.files[0];
  if(!file || state.briefBusy)return;
  const version=state.briefLoadVersion, epoch=state.authEpoch;
  const controls=[...$("#brief-dialog").querySelectorAll("input,textarea,select,button")];
  try{
    if(!/\.(txt|md|pdf|docx)$/i.test(file.name))throw new Error("Use .txt, .md, .pdf, or .docx. Old .doc files are not supported.");
    const binary=/\.(pdf|docx)$/i.test(file.name);
    if(file.size>(binary ? 2*1024*1024 : 65536))throw new Error(binary ? "Choose a PDF or Word document no larger than 2 MB." : "Use a text file smaller than 64 KB.");
    if(!file.size)throw new Error("This file is empty. Choose another document.");
    if(file.name.length>150)throw new Error("Shorten the filename to 150 characters or fewer.");
    if(state.briefDirty && !confirm("Replace the current requirements with this file?"))return;
    state.briefBusy=true;controls.forEach(el=>el.disabled=true);
    notify("#brief-message",binary ? "Extracting text on your Python server… Review it before saving. This can take a few seconds." : "Reading text…");
    const bytes=new Uint8Array(await file.arrayBuffer());
    let text, warnings=[];
    if(binary){
      let encoded="";
      for(let i=0;i<bytes.length;i+=32768)encoded+=String.fromCharCode(...bytes.subarray(i,i+32768));
      const result=await api("/api/v1/documents/extract",json("POST",{filename:file.name,content_base64:btoa(encoded)}));
      text=result.text;warnings=result.warnings || [];
    }else{
      try{text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);}catch{throw new Error("This text file is not UTF-8. Save it with UTF-8 encoding and try again.");}
    }
    if(epoch!==state.authEpoch || version!==state.briefLoadVersion || !$("#brief-dialog").open)return;
    if(typeof text!=="string" || !text.trim() || text.includes("\0"))throw new Error("No readable text was found. Your current draft has not been replaced.");
    if(text.length>18000)throw new Error("The extracted text exceeds 18,000 characters. Import a smaller document; nothing was truncated.");
    $("#brief-content").value=text;
    if(!$("#brief-title").value)$("#brief-title").value=file.name.replace(/\.(txt|md|pdf|docx)$/i,"").slice(0,150);
    state.briefSource=file.name;state.briefDirty=true;briefCount();
    const notes=[binary ? "Text extracted. Review and edit it, then Save and use brief. Nothing has been saved or sent to AI yet." : "Text loaded locally. Review it, then Save and use brief.",...warnings];
    if(text.trim().length<80)notes.push("Add more requirements before saving (minimum 80 characters).");
    notify("#brief-message",notes.join("\n\n"));
  }catch(error){
    if(epoch===state.authEpoch && version===state.briefLoadVersion)notify("#brief-message",error.message,true);
  }finally{
    state.briefBusy=false;
    controls.forEach(el=>el.disabled=false);
    $("#brief-file").disabled=$("#brief-title").readOnly;$("#brief-project").disabled=$("#brief-title").readOnly;
    input.value="";
  }
});
$("#brief-form").addEventListener("submit",event=>{
  event.preventDefault();if(state.briefBusy)return;
  action($("#brief-save"),"#brief-message",async()=>{
    if(state.history.length && !confirm("Use this brief in a fresh conversation? Your current chat will clear; saved cards stay unchanged."))return;
    state.briefBusy=true;
    const controls=[...$("#brief-dialog").querySelectorAll("input,textarea,select,button")];controls.forEach(el=>el.disabled=true);
    try{
      const previous=state.briefEdit;
      const editable=!previous || previous.owner_id===state.user.id || state.user.is_admin;
      let document;
      if(!editable)document=await api(`/api/v1/prds/${previous.id}`);
      else if(previous && !state.briefDirty)document=await api(`/api/v1/prds/${previous.id}`);
      else{
        const body={title:$("#brief-title").value.trim(),content:$("#brief-content").value.trim(),source_name:state.briefSource,project_id:$("#brief-project").value || null};
        if(previous)body.expected_revision=previous.revision;
        document=await api(previous ? `/api/v1/prds/${previous.id}` : "/api/v1/prds",json(previous ? "PUT" : "POST",body));
        // Keep the saved identity even if clearing an old preview later fails.
        state.briefEdit=document;state.briefDirty=false;
      }
      await resetBriefConversation(document);state.briefDirty=false;state.briefBusy=false;closeDialog($("#brief-dialog"));
    }finally{state.briefBusy=false;controls.forEach(el=>el.disabled=false);}
  });
});
$("#brief-detach").addEventListener("click",()=>chatAction(async()=>{
  if(state.history.length && !confirm("Remove this brief and start a fresh conversation? Saved work stays unchanged."))return;
  await resetBriefConversation(null);
}));
// Knowledge library: review extracted passages before saving; chat quotes them.
function knowledgeCanDelete(doc){return state.user && (state.user.is_admin || doc.ingested_by===state.user.id);}
function docFormat(doc){
  const name=String(doc.source_name||"").toLowerCase();
  if(name.endsWith(".pdf")||doc.format==="pdf")return "PDF";
  if(name.endsWith(".docx")||doc.format==="docx")return "DOCX";
  return "DOC";
}
function isRtlText(text){return /[\u0590-\u08FF]/.test(String(text||""));}
function applyPassageDirection(el,text){
  if(isRtlText(text)){el.dir="rtl";el.lang="fa";el.classList.add("is-rtl");}
  else{el.dir="ltr";el.lang="en";}
}
function updateEmbedStatus(){
  const chip=$("#knowledge-embed-status");if(!chip)return;
  const total=state.knowledgeDocs.reduce((n,d)=>n+(Number(d.chunk_count)||0),0);
  const embedded=state.knowledgeDocs.reduce((n,d)=>n+(Number(d.embedded_chunks)||0),0);
  if(!total){chip.textContent="No passages yet";chip.className="doc-status doc-needs";}
  else if(embedded>=total){chip.textContent="Indexed";chip.className="doc-status doc-ready";}
  else{chip.textContent=`${embedded} / ${total} embedded`;chip.className="doc-status doc-needs";}
}
function renderKnowledge(){
  const list=$("#knowledge-list");list.replaceChildren();
  const count=$("#knowledge-count");
  if(count)count.textContent=state.knowledgeDocs.length?`${state.knowledgeDocs.length} saved`:"";
  updateEmbedStatus();
  if(!state.knowledgeDocs.length){list.append(node("p","state-empty","No saved documents yet. Drop a PDF or Word file above and review its passages."));return;}
  for(const doc of state.knowledgeDocs){
    const status=doc.status||"ready";
    const tile=node("article",`doc-tile doc-${status}`);
    const head=node("div","doc-tile-head");
    head.append(node("span",`doc-badge doc-badge-${docFormat(doc).toLowerCase()}`,docFormat(doc)));
    const statusChip=node("span",`doc-status doc-${status}`,status==="ready"?"Indexed":status);
    if(doc.error)statusChip.title=doc.error;
    head.append(statusChip);
    tile.append(head,node("h4","doc-title",doc.source_name));
    if(doc.project_id)tile.append(projectBadge(doc.project_id,false));
    else tile.append(node("span","muted small","Workspace-wide"));
    if(status==="failed")tile.append(node("p","small","Ingest failed: "+(doc.error||"see details")+" · re-upload the same file name to retry."));
    else if(status==="processing"||status==="pending")tile.append(node("p","muted small","Ingesting… open this drawer again shortly to see the result."));
    else tile.append(node("p","muted small",`${doc.chunk_count} passages${doc.page_count?` · ${doc.page_count} pages`:""} · ${doc.embedded_chunks}/${doc.chunk_count} embedded`));
    const actions=node("div","doc-tile-actions");
    const review=button("Review passages");review.disabled=!doc.chunk_count;
    review.addEventListener("click",()=>openKnowledgeReview(doc));
    actions.append(review);
    if(knowledgeCanDelete(doc)){
      const remove=button("Delete","button-danger");remove.setAttribute("aria-label",`Remove ${doc.source_name}`);
      remove.addEventListener("click",()=>action(remove,"#knowledge-message",async()=>{
        if(!confirm(`Remove ${doc.source_name} and its passages from the library? Cards and briefs are not affected.`))return;
        await api(`/api/v1/knowledge/${encodeURIComponent(doc.source_name)}`,{method:"DELETE"});
        await loadKnowledge();notify("#knowledge-message","Document removed. Its vectors were cleaned with it.");
      }));
      actions.append(remove);
    }
    tile.append(actions);list.append(tile);
  }
}
async function openKnowledgeReview(doc){
  const box=$("#knowledge-review");if(!box)return;
  box.hidden=false;box.replaceChildren(node("p","muted","Loading passages…"));
  try{
    const data=await api(`/api/v1/knowledge/${encodeURIComponent(doc.source_name)}`);
    box.replaceChildren();
    const head=node("div","review-head");
    head.append(node("h3","",`Passages · ${doc.source_name}`));
    const close=button("Close");close.addEventListener("click",()=>{box.hidden=true;box.replaceChildren();});
    head.append(close);box.append(head);
    for(const passage of data.chunks||[]){
      const card=node("article","passage-result review-passage");
      const meta=node("p","passage-meta",`${passage.source}${passage.page?` · p.${passage.page}`:""}${passage.heading?` · ${passage.heading}`:""}`);
      const text=node("p","passage-text",passage.text);
      applyPassageDirection(text,passage.text);
      card.append(meta,text);box.append(card);
    }
    box.scrollIntoView({block:"nearest"});
  }catch(e){box.replaceChildren();notify("#knowledge-message",e.message,true);}
}
function escapeRegExp(value){return value.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");}
function highlightInto(target,text,query){
  const terms=[...new Set(String(query||"").split(/\s+/).map(v=>v.trim()).filter(v=>v.length>1))]
    .sort((a,b)=>b.length-a.length);
  if(!terms.length){target.textContent=text;return;}
  const pattern=new RegExp("("+terms.map(escapeRegExp).join("|")+")","gi");
  let last=0,match;
  while((match=pattern.exec(text))){
    if(match.index>last)target.append(document.createTextNode(text.slice(last,match.index)));
    const mark=document.createElement("mark");mark.textContent=match[0];target.append(mark);
    last=match.index+match[0].length;
    if(!match[0].length)pattern.lastIndex++;
  }
  if(last<text.length)target.append(document.createTextNode(text.slice(last)));
}
async function copyCitation(hit){
  const citation=`${hit.source}${hit.page?`, p.${hit.page}`:""}${hit.heading?`, ${hit.heading}`:""}\n"${hit.text}"`;
  try{await navigator.clipboard.writeText(citation);toastSuccess("Citation copied to the clipboard.");}
  catch(e){toastError("Clipboard unavailable. Select the passage text and copy it manually.");}
}
function sendPassageToPlan(hit){
  const quote=`Use this passage as context:\n"${hit.text}"\n(${hit.source}${hit.page?`, page ${hit.page}`:""}${hit.heading?`, ${hit.heading}`:""})`;
  closeDialog($("#knowledge-dialog"));
  showDialog($("#assistant-dialog"),$("#assistant-open"));
  const input=$("#chat-input");input.value=quote;input.focus();
  notify("#chat-message","Passage added to the planner composer. Review it, then send when ready.");
}
function renderKnowledgePending(){
  const box=$("#knowledge-pending");box.replaceChildren();
  $("#knowledge-savebar").hidden=!state.knowledgePending.length || state.knowledgeBusy;
  for(const [index,doc] of state.knowledgePending.entries()){
    const group=node("article","knowledge-group");
    group.append(node("strong","",`${doc.source_name} · ${doc.chunks.length} passages`));
    for(const warning of doc.warnings || [])group.append(node("p","muted small","",warning));
    for(const chunk of doc.chunks){
      const line=node("div","knowledge-chunk");
      line.append(node("span","knowledge-chunk-ref",`${chunk.page?`page ${chunk.page}`:"no page"}${chunk.heading?` · ${chunk.heading}`:""}`),node("span","knowledge-chunk-text",chunk.text));
      group.append(line);
    }
    const drop=button("Skip this file");drop.addEventListener("click",()=>{state.knowledgePending.splice(index,1);renderKnowledgePending();});
    group.append(drop);box.append(group);
  }
  box.hidden=!state.knowledgePending.length;
  if(state.knowledgePending.length)$("#knowledge-save").textContent=`Add ${state.knowledgePending.length} document(s) to library`;
}
async function loadKnowledge(){
  const info=await api("/api/v1/knowledge");
  state.knowledgeDocs=info.documents;renderKnowledge();
}
function setKnowledgeBusy(busy){
  state.knowledgeBusy=busy;
  for(const id of ["#knowledge-files","#knowledge-embed","#knowledge-save","#knowledge-replace","#knowledge-search-button"])$(id).disabled=busy;
  renderKnowledgePending();
}
$("#knowledge-open").addEventListener("click",event=>{
  showDialog($("#knowledge-dialog"),event.currentTarget);
  renderKnowledgePending();
  loadKnowledge().catch(e=>notify("#knowledge-message",e.message,true));
});
async function extractKnowledgeFiles(files){
  files=[...files];
  if(!files.length || state.knowledgeBusy)return;
  setKnowledgeBusy(true);
  try{
    for(const file of files){
      if(!/\.(pdf|docx)$/i.test(file.name))throw new Error("The library imports .pdf or .docx files. Use Add brief for .txt/.md.");
      if(!file.size)throw new Error(`${file.name} is empty.`);
      if(file.size>2*1024*1024)throw new Error(`${file.name} is larger than 2 MB.`);
      if(file.name.length>150)throw new Error("Shorten the filename to 150 characters or fewer.");
      notify("#knowledge-message",`Extracting ${file.name} on your Python server… ${state.knowledgePending.length+1} of ${files.length}`);
      const bytes=new Uint8Array(await file.arrayBuffer());
      let encoded="";for(let i=0;i<bytes.length;i+=32768)encoded+=String.fromCharCode(...bytes.subarray(i,i+32768));
      const doc=await api("/api/v1/documents/structure",json("POST",{filename:file.name,content_base64:btoa(encoded)}));
      if(!Array.isArray(doc.chunks) || !doc.chunks.length)throw new Error(`${file.name} produced no passages to review.`);
      state.knowledgePending.push(doc);
    }
    notify("#knowledge-message","Review the passages above. Nothing is saved until you press Add to library.");
  }catch(error){notify("#knowledge-message",`${error.message} Files parsed before the failure stay ready for review.`,true);}
  finally{setKnowledgeBusy(false);}
}
$("#knowledge-files").addEventListener("change",event=>{
  const files=[...event.currentTarget.files];event.currentTarget.value="";
  extractKnowledgeFiles(files);
});
const knowledgeDrop=$("#knowledge-drop");
if(knowledgeDrop){
  for(const name of ["dragenter","dragover"])
    knowledgeDrop.addEventListener(name,event=>{event.preventDefault();knowledgeDrop.classList.add("is-dragging");});
  for(const name of ["dragleave","drop"])
    knowledgeDrop.addEventListener(name,event=>{event.preventDefault();knowledgeDrop.classList.remove("is-dragging");});
  knowledgeDrop.addEventListener("drop",event=>extractKnowledgeFiles(event.dataTransfer.files));
}
$("#knowledge-save").addEventListener("click",event=>action(event.currentTarget,"#knowledge-message",async()=>{
  if(!state.knowledgePending.length)return;
  const attachProject=$("#knowledge-project").value || null;
  const result=await api("/api/v1/knowledge",json("POST",{
    replace:$("#knowledge-replace").checked,
    documents:state.knowledgePending.map(doc=>({
      source_name:doc.source_name,format:doc.format,page_count:doc.page_count,project_id:attachProject,
      chunks:doc.chunks.map(chunk=>({page:chunk.page,heading:chunk.heading,text:chunk.text})),
    })),
  }));
  state.knowledgePending=[];renderKnowledgePending();await loadKnowledge();
  notify("#knowledge-message",`${result.message} Turn on 📚 Library in Plan with AI to quote them.`);
}));
$("#knowledge-embed").addEventListener("click",event=>action(event.currentTarget,"#knowledge-message",async()=>{
  notify("#knowledge-message","Embedding passages locally… the first run may download the multilingual model (about 80 MB).");
  const result=await api("/api/v1/knowledge/embed",json("POST",{}));
  await loadKnowledge();notify("#knowledge-message",result.message);
}));
$("#knowledge-search-form").addEventListener("submit",event=>{
  event.preventDefault();
  action(event.currentTarget.querySelector("[type=submit]"),"#knowledge-message",async()=>{
    const query=$("#knowledge-query").value.trim();if(!query)return;
    notify("#knowledge-message");
    const results=await api("/api/v1/knowledge/search",json("POST",{query,limit:8}));
    const box=$("#knowledge-results");box.replaceChildren();
    if(!results.results.length)box.append(node("p","state-empty","No passages matched. Keyword search compares word forms; try Embed for semantic matching."));
    for(const hit of results.results){
      const card=node("article","passage-result");
      const meta=node("div","passage-meta");
      meta.append(node("span","passage-source",hit.source));
      if(hit.page)meta.append(node("span","passage-page",`p.${hit.page}`));
      if(hit.heading)meta.append(node("span","passage-heading",hit.heading));
      if(hit.similarity!==undefined)meta.append(node("span","passage-score",`${Math.round(hit.similarity*100)}% similar`));
      else if(hit.matches!==undefined)meta.append(node("span","passage-score",`${hit.matches} words`));
      const text=node("p","passage-text");highlightInto(text,hit.text,query);applyPassageDirection(text,hit.text);
      const actions=node("div","passage-actions");
      const copy=button("Copy citation");copy.addEventListener("click",()=>copyCitation(hit));
      const send=button("Send to Plan with AI","button-primary");send.addEventListener("click",()=>sendPassageToPlan(hit));
      actions.append(copy,send);
      card.append(meta,text,actions);box.append(card);
    }
  });
});
$("#use-knowledge").addEventListener("click",event=>{
  state.useKnowledge=!state.useKnowledge;
  event.currentTarget.setAttribute("aria-pressed",String(state.useKnowledge));
  event.currentTarget.classList.toggle("toggle-active",state.useKnowledge);
  notify("#chat-message",state.useKnowledge ? "Answers may quote saved passages with [K1]-style citations when they match your question. Passages are untrusted text; approvals stay separate." : "Knowledge passages off. Plain conversation.");
});
$("#use-agent").addEventListener("click",event=>{
  state.useAgent=!state.useAgent;
  event.currentTarget.setAttribute("aria-pressed",String(state.useAgent));
  event.currentTarget.classList.toggle("toggle-active",state.useAgent);
  $("#use-knowledge").disabled=state.useAgent;  // agent reads documents through its own tool
  if(state.useAgent)$("#use-knowledge").classList.remove("toggle-active");
  notify("#chat-message",state.useAgent ? "Agent mode: normal messages go through tools. It can search cards, read, and ask documents immediately; creating, moving, or commenting only ever stage a preview for your approval — never an automatic change." : "Agent mode off. Back to planning chat.");
});
async function start() {
  initTheme();
  const token=new URLSearchParams(location.hash.slice(1)).get("invite");
  if(token){
    history.replaceState(null,"",location.pathname);state.inviteToken=token;
    const invitation=await api("/api/v1/auth/invitation",json("POST",{token}));
    configureAuth("invite",invitation.name);return;
  }
  const status=await api("/api/v1/auth/status");
  if(status.setup_required){
    const people=status.existing_people || [];$("#auth-profile-field").hidden=!people.length;
    for(const p of people)$("#auth-profile").add(new Option(p.name,String(p.id)));
    configureAuth("setup");return;
  }
  let user;
  try{user=await api("/api/v1/auth/me");}
  catch(error){configureAuth("login");if(!error.message.startsWith("HTTP 401"))notify("#auth-error",error.message,true);return;}
  await enterWorkspace(user);
}
function projectBadge(id,interactive=false){
  const p=state.projects.find(p=>p.id===id);
  const name=p?.name || "Ungrouped";
  const el=interactive ? button(name,`project-label project-${p?.color || "none"}`) : node("span",`project-label project-${p?.color || "none"}`,name);
  el.title=name;
  return el;
}
function renderProjectOptions(){
  for(const id of ["#project-filter","#create-project","#card-project","#chat-project","#brief-project","#knowledge-project"]){
    const select=$(id),previous=select.value;
    select.replaceChildren(new Option(id==="#project-filter" ? "All projects" : "Ungrouped",""));
    if(id==="#project-filter")select.add(new Option("Ungrouped","__none__"));
    for(const project of state.projects)select.add(new Option(project.name,project.id));
    select.value=[...select.options].some(o=>o.value===previous) ? previous : "";
  }
  if(state.chatProjectId && !state.projects.some(p=>p.id===state.chatProjectId))state.chatProjectId=null;
  $("#chat-project").value=state.selectedPRD?.project_id || state.chatProjectId || "";
  const planningProject=state.projects.find(p=>p.id===$("#chat-project").value);
  const dot=$("#chat-project-dot");
  if(dot)dot.className=`context-dot project-${planningProject?.color || "none"}`;
}
async function loadProjects(){
  state.projects=await api("/api/v1/projects");renderProjectOptions();renderProjects();
}
function setProjectColor(color){
  const input=$("#project-color");if(!input)return;
  input.value=color;
  for(const tile of document.querySelectorAll("#project-color-grid [data-color]"))
    tile.setAttribute("aria-pressed",String(tile.dataset.color===color));
}
function renderProjectColorGrid(){
  const grid=$("#project-color-grid");if(!grid)return;
  grid.replaceChildren();
  for(const color of PALETTE){
    const tile=button("",`color-tile project-${color}`);
    tile.dataset.color=color;tile.title=color;
    tile.setAttribute("aria-label",`${color} project colour`);
    tile.setAttribute("aria-pressed",String($("#project-color").value===color));
    tile.append(node("span","color-tile-dot"),node("span","color-tile-name",color));
    tile.addEventListener("click",()=>setProjectColor(color));
    grid.append(tile);
  }
}
function setProjectPriority(value){
  $("#project-priority").value=value;
  for(const pill of document.querySelectorAll(".priority-pill"))
    pill.setAttribute("aria-pressed",String(pill.dataset.priority===value));
}
function resetProjectForm(){
  state.projectEdit=null;$("#project-form").reset();$("#project-form-heading").textContent="Add a project";$("#cancel-project-edit").hidden=true;
  setProjectColor("indigo");setProjectPriority("medium");
}
function fillProjectForm(project){
  state.projectEdit=project.id;
  $("#project-name").value=project.name;
  $("#project-start").value=(project.start_date||"").slice(0,10);
  $("#project-due").value=(project.due_date||"").slice(0,10);
  $("#project-description").value=project.description||"";
  setProjectColor(project.color||"indigo");setProjectPriority(project.priority||"medium");
  $("#project-form-heading").textContent="Edit project";$("#cancel-project-edit").hidden=false;
  $("#project-name").focus();
}
function projectDuePill(project){
  if(!project.due_date)return null;
  const date=dueDate({due_date:project.due_date});if(!date)return null;
  const diff=Math.round((startOfDay(date)-startOfDay(new Date()))/86400000);
  const cls=diff<0?"due due-overdue":diff<=7?"due due-soon":"due";
  const label=(diff<0?`Overdue ${Math.abs(diff)}d`:shortDate(project.due_date))||shortDate(project.due_date);
  const pill=node("span",cls,label);pill.title=`Project deadline · ${date.toLocaleDateString()}`;
  return pill;
}
function renderProjects(){
  const list=$("#projects-list");list.replaceChildren();
  if(!state.projects.length)list.append(node("p","muted","No projects yet. Existing cards stay Ungrouped until you label them."));
  for(const project of state.projects){
    const card=node("article","project-bento-card");
    const top=node("div","project-bento-top");
    const swatch=node("span",`project-swatch project-${project.color||"indigo"}`,"◆");
    swatch.setAttribute("aria-hidden","true");
    const copy=node("div","project-bento-copy");
    copy.append(node("h3","",project.name));
    if(project.description)copy.append(node("p","muted small project-description",project.description));
    const priority=node("span",`priority-chip priority-${project.priority||"medium"}`,project.priority||"medium");
    copy.append(priority);
    top.append(swatch,copy);
    const due=projectDuePill(project);if(due)top.append(due);
    card.append(top);
    const total=Number(project.card_count)||0, done=Number(project.done_count)||0;
    const progress=node("div","project-progress");
    const bar=node("div","progress-track");
    const fill=node("span","progress-fill");fill.style.width=`${total?Math.round(done/total*100):0}%`;
    bar.append(fill);bar.setAttribute("role","img");bar.setAttribute("aria-label",`${done} of ${total} cards done`);
    progress.append(bar,node("span","progress-label",`${done} / ${total} cards done`));
    card.append(progress);
    const meta=node("div","project-bento-meta");
    meta.append(node("span","meta-pill",`${project.brief_count||0} ${project.brief_count===1?"brief":"briefs"}`));
    const people=project.member_preview||[];
    if(people.length){
      const stack=node("div","avatar-stack project-avatars");
      for(const person of people)stack.append(node("span",avatarClass(person),initials(person.name)));
      meta.append(stack);
    } else meta.append(node("span","muted small","No assignees yet"));
    card.append(meta);
    const actions=node("div","project-bento-actions");
    const view=button("View on Board","button-primary");view.addEventListener("click",()=>{$("#project-filter").value=project.id;renderBoard();closeDialog($("#projects-dialog"));});
    const skills=button("Skills");skills.addEventListener("click",()=>openProjectSkills(project));
    const log=button("Log");log.setAttribute("aria-label",`Show activity log for ${project.name}`);
    log.addEventListener("click",()=>openProjectLog(project));
    actions.append(view,skills,log);
    if(state.user && (state.user.is_admin || project.owner_id===state.user.id)){
      const edit=button("Edit");edit.addEventListener("click",()=>fillProjectForm(project));
      const remove=button("Delete","button-danger");remove.setAttribute("aria-label",`Delete project ${project.name}`);remove.addEventListener("click",()=>action(remove,"#projects-message",()=>reviewProjectDeletion(project.id,$("#projects-dialog"))));
      actions.append(edit,remove);
    }
    card.append(actions);list.append(card);
  }
}
function openProjectSkills(project){
  state.projectSkills=project;
  closeDialog($("#projects-dialog"));
  $("#project-skills-heading").textContent=`Skills in ${project.name}`;
  $("#project-skills-context").textContent="A custom list here replaces a teammate's global profile only inside this project. Suggestions in Plan with AI use these project skills first.";
  notify("#project-skills-message");
  renderProjectSkills();
  const dialog=$("#project-skills-dialog");dialog._returnDialog="projects-dialog";
  showDialog(dialog,$("#projects-open"));
}
function renderProjectSkills(){
  const project=state.projectSkills;const list=$("#project-skills-list");if(!project||!list)return;
  list.replaceChildren();
  const people=state.people.filter(person=>person.user_id);
  if(!people.length)list.append(node("p","muted","No teammates with accounts yet. Invite someone from the Team view first."));
  for(const person of people){
    const scoped=person.scoped_skills?.[`project:${project.id}`];
    const row=node("div","roster-row");
    const who=node("div","roster-who");
    who.append(node("span",avatarClass(person),initials(person.name)),node("strong","",person.name));
    const skills=(scoped?.skills?.length?scoped.skills:person.skills)||[];
    who.append(node("p","muted small",skills.length?skills.join(" · "):"No skills listed"));
    if(scoped)who.append(node("span","role-pill","Project override"));
    const edit=button(scoped?"Edit custom skills":"Customize");
    edit.addEventListener("click",()=>openSkillEditor(
      {kind:"project",id:project.id,name:project.name},
      {...person,skills:scoped?.skills||[],responsibility:scoped?.responsibility??"",overridden:!!scoped,
       global_skills:person.skills,global_responsibility:person.responsibility},
      ()=>{renderProjectSkills();renderProjects();}));
    row.append(who,edit);list.append(row);
  }
}
$("#project-skills-dialog").addEventListener("close",()=>{
  const dialog=$("#project-skills-dialog"),target=dialog._returnDialog;dialog._returnDialog=null;
  if(state.user && !$("#workspace").hidden && target && !$("#"+target).open)showDialog($("#"+target),$("#projects-open"));
});
$("#projects-open").addEventListener("click",event=>action(event.currentTarget,"#message",async()=>{await loadProjects();resetProjectForm();renderProjectColorGrid();notify("#projects-message");showDialog($("#projects-dialog"),$("#projects-open"));}));
$("#cancel-project-edit").addEventListener("click",resetProjectForm);
for(const pill of document.querySelectorAll(".priority-pill"))
  pill.addEventListener("click",()=>setProjectPriority(pill.dataset.priority));
renderProjectColorGrid();
$("#project-form").addEventListener("submit",event=>{
  event.preventDefault();action($("#project-form [type=submit]"),"#projects-message",async()=>{
    const body={name:$("#project-name").value.trim(),color:$("#project-color").value,
      start_date:$("#project-start").value||null,due_date:$("#project-due").value||null,
      priority:$("#project-priority").value,description:$("#project-description").value.trim()};
    const saved=await api(state.projectEdit ? `/api/v1/projects/${state.projectEdit}` : "/api/v1/projects",json(state.projectEdit ? "PUT" : "POST",body));
    resetProjectForm();await loadProjects();$("#project-filter").value=saved.id;renderBoard();notify("#projects-message","Project saved. Label existing cards in their details, or select it when creating new cards and briefs.");
  });
});
$("#project-filter").addEventListener("change",renderBoard);
const LOG_LABELS = {created:"created", moved:"stage move", commented:"comment", assigned:"assignment", unassigned:"unassignment"};

// ---- Review queue: Checks -> Validation -> Done ---------------------------
// Advisory reviewer findings plus the human decision. The review never moves
// a card; Pass/Send back are the existing stage endpoint, and any note is an
// ordinary comment. See docs/specs/reviewer-agent.md.
const REVIEW_VERDICT = {
  pass: {label:"Review passed", family:"mint"},
  changes: {label:"Changes requested", family:"coral"},
  unknown: {label:"Review inconclusive", family:"slate"},
};
const REVIEW_FINDING = {
  pass: {label:"pass", family:"mint"},
  fail: {label:"fail", family:"coral"},
  unclear: {label:"unclear", family:"butter"},
};
const CI_BADGE = {
  success: {label:"CI passed", family:"mint"},
  failure: {label:"CI failed", family:"coral"},
  pending: {label:"CI running", family:"butter"},
  unknown: {label:"CI unknown", family:"slate"},
};
function latestReview(cardId) {
  return (state.reviews || []).find(r => String(r.card_id) === String(cardId)) || null;
}
async function loadReviews() {
  const data = await api("/api/v1/runner/reviews");
  state.reviews = data.reviews || [];
  state.reviewing = data.reviewing || [];
}
async function openValidationScreen(opener) {
  showDialog($("#validation-dialog"), opener);
  await refreshValidationScreen();
}
async function refreshValidationScreen() {
  const body = $("#validation-body");
  stateView(body, "loading", "Loading the review queue…");
  try {
    await Promise.all([loadBoard(), loadReviews()]);
    renderValidationScreen();
  } catch (error) {
    stateView(body, "error", "Could not load the review queue: " + error.message,
      () => refreshValidationScreen().catch(e => toastError(e.message)));
  }
}
function reviewBlock(card) {
  const review = latestReview(card.id);
  const block = node("div","review-block");
  const running = (state.reviewing || []).includes(card.id);
  if (running) {
    block.append(node("p","review-running","Reviewing… the findings appear here when it finishes."));
  } else if (!review) {
    block.append(node("p","review-empty",
      "No review yet. A review compares the pull request with this card's acceptance criteria."));
  } else {
    const verdict = REVIEW_VERDICT[review.verdict] || REVIEW_VERDICT.unknown;
    const head = node("div","review-verdict-row");
    head.append(node("span",`badge badge-${verdict.family}`, verdict.label));
    const ci = CI_BADGE[review.ci_status] || CI_BADGE.unknown;
    head.append(node("span",`badge badge-${ci.family}`, ci.label));
    if (review.model) head.append(node("span","mono-num review-model", review.model));
    block.append(head);
    if (review.summary) block.append(node("p","review-summary", review.summary));
    if ((review.criteria || []).length) {
      const list = node("ul","review-criteria");
      for (const item of review.criteria) {
        const finding = REVIEW_FINDING[item.verdict] || REVIEW_FINDING.unclear;
        const row = node("li","review-criterion");
        row.append(node("span",`badge badge-${finding.family}`, finding.label),
          node("span","review-criterion-text", item.criterion));
        const evidence = (item.evidence || []).filter(e => e.path || e.note);
        if (evidence.length) {
          const refs = node("span","review-evidence");
          refs.textContent = evidence.map(e => `${e.path || "?"}${e.line ? ":" + e.line : ""}${e.note ? " – " + e.note : ""}`).join(" · ");
          row.append(refs);
        }
        list.append(row);
      }
      block.append(list);
    }
  }
  if (state.user?.is_admin) {
    const run = button(running ? "Reviewing…" : review ? "Review again" : "Run review", "mini-action");
    run.disabled = running || !["Checks","Validation"].includes(card.stage);
    run.title = run.disabled && !running ? "A review runs on a card in Checks or Validation." : "Compare the pull request with the acceptance criteria.";
    run.addEventListener("click", () => startReview(card, run));
    block.append(run);
  }
  return block;
}
async function startReview(card, control) {
  control.disabled = true;
  try {
    await api("/api/v1/runner/review", json("POST", {card_id: card.id}));
    toastSuccess("Review started.");
    await pollReview(card.id, 0);
  } catch (error) {
    control.disabled = false;
    toastError(error.message);
  }
}
async function pollReview(cardId, attempt) {
  if (attempt >= 40) return; // ~2 minutes, then the row keeps the last honest state
  await new Promise(resolve => setTimeout(resolve, 3000));
  try { await loadReviews(); renderValidationScreen(); } catch (error) { return; }
  if ((state.reviewing || []).includes(cardId)) await pollReview(cardId, attempt + 1);
}
async function decideValidation(card, stage, control) {
  const row = control.closest("[data-review-card]");
  const noteInput = row?.querySelector(".review-note");
  const note = noteInput?.value.trim();
  control.disabled = true;
  try {
    await api(`/api/v1/cards/${card.id}/stage`, json("PATCH", {stage}));
  } catch (error) {
    control.disabled = false;
    toastError(error.message);
    return;
  }
  if (note) {
    try { await api(`/api/v1/cards/${card.id}/comments`, json("POST", {text: note})); }
    catch (error) { toastError("The card moved, but the note was not saved: " + error.message); }
  }
  toastSuccess(stage === "Done" ? "Card passed to Done." : "Card sent back to Building.");
  await refreshValidationScreen();
}
function validationGroup(title, cards, kind) {
  const section = node("section","review-group");
  section.append(node("h3","review-group-title", `${title} (${cards.length})`));
  if (!cards.length) {
    section.append(node("p","muted small", kind === "checks"
      ? "Nothing is waiting in Checks." : "Nothing is waiting for a human decision."));
    return section;
  }
  for (const card of cards) {
    const row = node("article","review-row" + ((state.reviewing || []).includes(card.id) ? " is-reviewing" : ""));
    row.dataset.reviewCard = String(card.id);
    const head = node("div","review-head");
    const title = button(card.title, "review-title");
    title.setAttribute("aria-label", `Open card #${card.id}: ${card.title}`);
    title.addEventListener("click", () => openCard(card.id, title).catch(e => toastError(e.message)));
    head.append(stageBadge(card.stage), title, node("span","mono-num","#" + card.id));
    if (card.project_id) head.append(projectBadge(card.project_id));
    row.append(head, reviewBlock(card));
    if (kind === "validation") {
      const note = document.createElement("textarea");
      note.className = "review-note";
      note.rows = 2;
      note.maxLength = 2000;
      note.placeholder = "Optional note for the team (posted as a comment)";
      note.setAttribute("aria-label", `Note for card #${card.id}`);
      const actions = node("div","review-actions");
      const back = button("Send back to Building", "mini-action");
      back.setAttribute("aria-label", `Send ${card.title} back to Building`);
      back.addEventListener("click", () => decideValidation(card, "Building", back));
      const pass = button("Pass to Done", "mini-action primary-action");
      pass.setAttribute("aria-label", `Pass ${card.title} to Done`);
      pass.addEventListener("click", () => decideValidation(card, "Done", pass));
      actions.append(back, pass);
      row.append(note, actions);
    }
    section.append(row);
  }
  return section;
}
function renderValidationScreen() {
  const body = $("#validation-body");
  body.replaceChildren();
  const checks = state.cards.filter(c => c.stage === "Checks");
  const waiting = state.cards.filter(c => c.stage === "Validation");
  if (!checks.length && !waiting.length) {
    stateView(body, "empty", "The review queue is clear. Cards appear here when they reach Checks or Validation.");
    return;
  }
  body.append(validationGroup("In checks", checks, "checks"),
    validationGroup("Awaiting your decision", waiting, "validation"));
}

async function openProjectLog(project) {
  const list = $("#project-log-list");
  closeDialog($("#projects-dialog")); // one modal at a time — no stacked dialogs
  list.replaceChildren(node("p","muted","Loading activity…"));
  notify("#project-log-message");
  $("#project-log-heading").textContent = `${project.name} — log`;
  showDialog($("#project-log-dialog"), $("#projects-open"));
  try {
    const data = await api(`/api/v1/projects/${project.id}/activity?limit=100`);
    list.replaceChildren();
    if (!data.events.length) { list.append(node("p","muted","Nothing logged yet — the stream fills as cards move through this project.")); return; }
    for (const e of data.events) {
      const row = node("div","log-row");
      row.append(node("span","role-pill", LOG_LABELS[e.kind] || e.kind),
        node("span","log-who", e.actor_name || "the board"),
        node("span","log-text", e.text),
        node("time","log-time", new Date(e.created_at * 1000).toLocaleString([], {dateStyle:"medium", timeStyle:"short"})));
      list.append(row);
    }
  } catch (e) { list.replaceChildren(); notify("#project-log-message", e.message, true); }
}
$("#chat-project").addEventListener("change",event=>chatAction(async()=>{
  if(state.proposal)await cancelProposal();
  state.chatProjectId=event.target.value || null;state.lastCreated=[];
  state.history=[];state.chatId=crypto.randomUUID();drawChat();notify("#chat-message","Planning project selected. New previews use this project; existing cards are unchanged.");
}));
$("#card-project").addEventListener("change",async event=>{
  const select=event.currentTarget,id=state.selected,value=select.value || null;
  await action(select,"#detail-message",async()=>{
    try{
      const updated=await api(`/api/v1/cards/${id}`,json("PATCH",{project_id:value}));
      upsert(updated);
      if(state.selectedCard && state.selectedCard.id===id)Object.assign(state.selectedCard,updated);
      if(state.selected===id){renderProjectDot(updated);metaSaved();}
    }
    finally{if(state.selected===id)select.value=state.cards.find(c=>c.id===id)?.project_id || "";}
  });
});
async function saveDeadline(value) {
  const card=state.selectedCard;if(!card)return;
  try{
    const saved=await api(`/api/v1/cards/${card.id}`,json("PATCH",{due_date:value}));
    Object.assign(card,saved);
    const inState=state.cards.find(c=>c.id===card.id);if(inState)Object.assign(inState,saved);
    state.loadVersion++;renderDeadline(card);renderBoard();metaSaved();
  }catch(e){toastError(e.message);}
}
$("#card-deadline").addEventListener("change",()=>saveDeadline($("#card-deadline").value || null));
$("#work-type-custom").addEventListener("change",()=>saveWorkType($("#work-type-custom").value.trim()));
for (const preset of document.querySelectorAll(".deadline-presets [data-preset]")) {
  preset.addEventListener("click",()=>{
    let value=null;
    if(preset.dataset.preset!=="clear"){
      const date=new Date();
      date.setDate(date.getDate()+({tomorrow:1,three:3,week:7}[preset.dataset.preset]||0));
      value=isoDay(date);$("#card-deadline").value=value;
    }else $("#card-deadline").value="";
    saveDeadline(value);
  });
}
$("#add-prereq").addEventListener("click",()=>{
  if(!state.selectedCard)return;
  openPrereqPicker(state.selectedCard,!state.prereqOpen);
});
$("#delete-card").addEventListener("click",()=>{
  $("#delete-card").hidden=true;$("#delete-confirm-row").hidden=false;$("#delete-confirm").focus();
});
$("#delete-cancel").addEventListener("click",()=>{
  $("#delete-confirm-row").hidden=true;$("#delete-card").hidden=false;$("#delete-card").focus();
});
$("#delete-confirm").addEventListener("click",async event=>{
  const id=state.selected,card=state.cards.find(c=>c.id===id);
  if(!card)return;
  const btn=event.currentTarget;btn.disabled=true;
  try{
    if($("#card-drawer .inline-editor"))throw new Error("Save or cancel your edit before deleting this card.");
    await api(`/api/v1/cards/${id}`,{method:"DELETE"});
    state.cards=state.cards.filter(c=>c.id!==id);state.lastCreated=state.lastCreated.filter(n=>n!==id);
    if(state.proposal){state.proposal=null;renderProposal();}
    closeDialog($("#card-drawer"));await loadProjects();renderBoard();
    toastSuccess(`Card #${id} and its comments were deleted.`);
  }catch(e){toastError(e.message);}
  finally{btn.disabled=false;}
});
async function reviewProjectDeletion(id,returnDialog){
  if($("#board .inline-editor"))throw new Error("Save or cancel your field edit before reviewing a deletion.");
  const preview=await api(`/api/v1/projects/${id}/deletion-preview`,json("POST",{}));
  state.deletion=preview;const dialog=$("#project-delete-dialog");dialog._returnDialog=returnDialog?.id;
  if(returnDialog?.open)returnDialog.close();
  $("#project-delete-summary").textContent=`${preview.project.name}: ${preview.cards.length} cards, ${preview.comment_count} comments and ${preview.briefs.length} saved briefs (including their revisions). Nothing is deleted until you confirm below.`;
  const list=$("#project-delete-items");list.replaceChildren();
  if(!preview.cards.length && !preview.briefs.length)list.append(node("p","muted","This project has no cards or briefs. Only its label will be removed."));
  for(const c of preview.cards)list.append(node("p","",`Card #${c.id} · ${c.title}`));
  for(const d of preview.briefs)list.append(node("p","",`Brief · ${d.title}`));
  $("#project-delete-form").reset();notify("#project-delete-message");showDialog(dialog,$("#projects-open"));
}
$("#project-delete-dialog").addEventListener("close",()=>{
  const dialog=$("#project-delete-dialog"),target=dialog._returnDialog;dialog._returnDialog=null;
  const abandoned=state.deletion;state.deletion=null;
  if(abandoned && state.user)api(`/api/v1/projects/deletions/${abandoned.id}/cancel`,json("POST",{})).catch(()=>{});
  if(state.user && !$("#workspace").hidden && target){showDialog($("#"+target),$("#projects-open"));}
});
$("#project-delete-form").addEventListener("submit",event=>{
  event.preventDefault();const preview=state.deletion;if(!preview || state.deleting)return;
  action($("#project-delete-confirm"),"#project-delete-message",async()=>{
    const name=$("#project-delete-name").value;
    if(name!==preview.project.name)throw new Error("Type the project name exactly as shown above.");
    state.deleting=true;$("#project-delete-name").disabled=true;
    let result;
    try{result=await api(`/api/v1/projects/deletions/${preview.id}/confirm`,json("POST",{approve:true,confirm_name:name}));}
    finally{state.deleting=false;$("#project-delete-name").disabled=false;}
    state.deletion=null;state.proposal=null;state.proposalSelection={selected:[],edits:{}};state.lastCreated=[];
    if(state.selectedPRD && result.deleted_brief_ids.includes(state.selectedPRD.id))state.selectedPRD=null;
    await loadProjects();await loadBoard();renderBriefSelection();renderProposal();
    state.history=[];state.chatId=crypto.randomUUID();drawChat();
    closeDialog($("#project-delete-dialog"));notify("#message",result.message);notify("#chat-message",result.message);
  });
});
start().catch(error=>{configureAuth("login");notify("#auth-error",error.message,true);});

// --- views: Board / Me / Team -------------------------------------------------
// The Me view doubles as anyone's profile page (setView("me", personId)); the
// self-only blocks (pending previews) hide themselves for other people because
// GET /assistant/proposals is account-bound by construction.
const KIND_LABELS = {cards:"Plan preview", assignments:"Assignment preview", actions:"Agent actions"};
function setView(name, profileId) {
  state.profilePerson = name === "me" ? (profileId ?? null) : null;
  $("#view-board").hidden = name !== "board";
  $("#view-me").hidden = name !== "me";
  $("#view-team").hidden = name !== "team";
  for (const tab of document.querySelectorAll(".nav-view")) {
    if (tab.dataset.view === name) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  if (name === "me") renderMe().catch(e => notify("#message", e.message, true));
  if (name === "team") renderTeam().catch(e => notify("#message", e.message, true));
}
for (const tab of document.querySelectorAll(".nav-view"))
  tab.addEventListener("click", () => setView(tab.dataset.view, null));
function openValidationColumn() {
  setView("board");
  requestAnimationFrame(() => {
    const column = document.querySelector('.board-column[data-stage="Validation"]');
    if (column) column.scrollIntoView({block:"start", inline:"center", behavior:"smooth"});
  });
}
function stageCounts(cards) {
  const counts = {};
  for (const c of cards) counts[c.stage] = (counts[c.stage] || 0) + 1;
  return STAGES.filter(s => counts[s]).map(s => `${counts[s]} ${s}`).join(" · ");
}
// ---- Personal workspace ---------------------------------------------------
// One modular layout serves Me and every teammate profile: hero KPIs, a sticky
// identity rail, then a tabbed bento canvas. Team profile clicks reach this same
// renderer through setView("me", person.id), so there is no second dashboard.
const STAGE_PROGRESS = {Spec:15, Ready:35, Building:60, Checks:75, Validation:90, Done:100};
const ME_TABS = [
  {id:"overview", label:"Overview"},
  {id:"cards", label:"My Cards"},
  {id:"deadlines", label:"Deadlines"},
  {id:"files", label:"Files"},
];
const STAGE_FAMILY = {Spec:"slate", Ready:"sky", Building:"butter", Checks:"lav", Validation:"blush", Done:"mint"};
function stageFamily(stage) { return STAGE_FAMILY[stage] || "slate"; }
function stageBadge(stage) { return node("span","badge badge-" + stageFamily(stage), stage); }
function bentoEmpty(text) { return node("p","bento-empty", text); }
function bentoNote(text) { return node("p","bento-note", text); }
function bentoCard(title, meta, extra = "") {
  const card = node("section","bento-card" + (extra ? " " + extra : ""));
  const head = node("div","bento-card-head");
  head.append(node("h3","",title));
  if (meta !== null && meta !== undefined) head.append(node("span","bento-card-count mono-num",String(meta)));
  card.append(head);
  return card;
}
function heroKpi(item) {
  const card = node("article","hero-kpi" + (item.tone ? " is-" + item.tone : ""));
  card.append(node("span","hero-kpi-badge",item.icon));
  card.append(node("b","hero-kpi-num mono-num",String(item.n)));
  card.append(node("span","hero-kpi-label",item.label));
  if (item.link) {
    const link = button(item.link, "hero-kpi-link");
    link.addEventListener("click", item.onLink);
    card.append(link);
  }
  return card;
}
function dueLabel(card) {
  const due = dueDate(card); if (!due) return "";
  const dateOnly = String(card.due_date).length <= 10;
  const locale = document.documentElement.lang === "fa" ? "fa-IR" : undefined;
  const opts = {month:"short", day:"numeric"};
  if (due.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  let text = due.toLocaleDateString(locale, opts);
  if (!dateOnly) text += " · " + due.toLocaleTimeString(locale, {hour:"2-digit", minute:"2-digit"});
  return text;
}
function dueState(card) {
  const due = dueDate(card); if (!due) return null;
  if (card.stage === "Done") return {label:"Done", tone:"mint", title:dueLabel(card)};
  const dateOnly = String(card.due_date).length <= 10;
  const target = dateOnly ? new Date(due.getFullYear(), due.getMonth(), due.getDate(), 23, 59, 59) : due;
  const ms = target.getTime() - Date.now();
  const calendarDays = daysUntil(card);
  const hours = Math.max(1, Math.ceil(Math.abs(ms) / 3600000));
  if (ms < 0) return {
    label: calendarDays < 0 ? `Overdue ${Math.abs(calendarDays)}d` : `Overdue ${hours}h`,
    tone: "coral", title: dueLabel(card),
  };
  if (calendarDays === 0) return {
    label: `${hours}h left`, tone: hours <= 6 ? "amber" : "sky", title: dueLabel(card),
  };
  const days = Math.max(1, calendarDays);
  return {label:`${days}d left`, tone: days <= 2 ? "amber" : "teal", title: dueLabel(card)};
}
function duePillNode(card) {
  const pill = datePill(card); if (!pill) return null;
  const el = node("span", pill.cls, pill.label);
  el.title = pill.title;
  return el;
}
function stageRing(card) {
  const ring = node("span","stage-ring");
  ring.dataset.stage = card.stage;
  ring.title = `${card.stage} · ${STAGE_PROGRESS[card.stage] || 0}% complete`;
  ring.setAttribute("role","img");
  ring.setAttribute("aria-label", ring.title);
  return ring;
}
function shortDate(value) {
  const date = new Date(value); if (isNaN(date.getTime())) return "";
  const locale = document.documentElement.lang === "fa" ? "fa-IR" : undefined;
  return date.toLocaleDateString(locale, {month:"short", day:"numeric"});
}
function deadlineCard(card) {
  const when = dueState(card);
  const tone = when?.tone || "teal";
  const el = button("", "stripe-card deadline-card stripe-" + tone);
  el.setAttribute("aria-label", `${card.title} · ${when?.label || "no deadline"} · ${when?.title || ""}`);
  const top = node("span","deadline-card-top");
  top.append(node("span","deadline-card-title", card.title));
  if (when) top.append(node("span","countdown-pill is-" + tone, when.label));
  const meta = node("span","deadline-card-meta");
  if (card.project_id) meta.append(projectBadge(card.project_id));
  const time = node("time","deadline-card-time", when?.title || "");
  if (card.due_date) time.dateTime = card.due_date;
  meta.append(time);
  el.append(top, meta);
  el.addEventListener("click", () => openCard(card.id, el).catch(error => toastError(error.message)));
  return el;
}
const TRIAGE_PRIORITIES = ["high", "normal", "low"];
const TRIAGE_PRIORITY_LABEL = {high:"High", normal:"Normal", low:"Low"};
function triageOf(card) {
  return state.triage[String(card.id)] || {priority:null, focus:false};
}
function triagePriorityChip(priority) {
  if (!priority) return null;
  const chip = node("span", `priority-chip priority-${priority} triage-priority`, TRIAGE_PRIORITY_LABEL[priority] || priority);
  chip.title = `Your priority: ${TRIAGE_PRIORITY_LABEL[priority] || priority}`;
  return chip;
}
function triageFocusMark() {
  const mark = node("span", "triage-focus-mark", "★");
  mark.title = "Your focus for today";
  mark.setAttribute("role", "img");
  mark.setAttribute("aria-label", "Your focus for today");
  return mark;
}
async function saveTriage(card, patch, control) {
  control.disabled = true;
  try {
    await api(`/api/v1/cards/${card.id}/user-state`, json("PATCH", patch));
    await loadTriage();
    toastSuccess(patch.focus === true ? "Pinned for today."
      : patch.focus === false ? "Focus cleared." : "Priority updated.");
    await renderMe();
  } catch (error) {
    control.disabled = false;
    toastError(error.message);
  }
}
function triageControls(card) {
  const triage = triageOf(card);
  const wrap = node("span","triage-controls");
  const pin = button(triage.focus ? "★ Pinned" : "☆ Pin",
    "mini-action triage-pin" + (triage.focus ? " is-pinned" : ""));
  pin.title = triage.focus ? "Clear today's focus on this card" : "Pin this card as today's focus";
  pin.setAttribute("aria-pressed", String(!!triage.focus));
  pin.setAttribute("aria-label", triage.focus ? `Unpin ${card.title}` : `Pin ${card.title} as today's focus`);
  pin.addEventListener("click", () => saveTriage(card, {focus: !triage.focus}, pin));
  const select = document.createElement("select");
  select.className = "triage-select";
  select.setAttribute("aria-label", `Priority for ${card.title}`);
  select.append(new Option("No priority",""), new Option("High","high"),
    new Option("Normal","normal"), new Option("Low","low"));
  select.value = triage.priority || "";
  select.addEventListener("change", () => saveTriage(card, {priority: select.value || null}, select));
  wrap.append(pin, select);
  return wrap;
}
function triageSort(a, b) {
  const left = triageOf(a), right = triageOf(b);
  return (Number(!!right.focus) - Number(!!left.focus))
    || (left.priority ? TRIAGE_PRIORITIES.indexOf(left.priority) : 3)
      - (right.priority ? TRIAGE_PRIORITIES.indexOf(right.priority) : 3)
    || STAGES.indexOf(a.stage) - STAGES.indexOf(b.stage);
}
function cardRow(card, list, personal = false) {
  const row = node("div","card-row");
  row.append(stageRing(card));
  const main = button("", "card-row-main");
  main.setAttribute("aria-label", `Open card #${card.id}: ${card.title}`);
  main.append(node("span","card-row-title", card.title));
  const meta = node("span","card-row-meta");
  if (card.project_id) meta.append(projectBadge(card.project_id));
  const due = duePillNode(card); if (due) meta.append(due);
  meta.append(stageBadge(card.stage));
  if (personal) {
    const triage = triageOf(card);
    const priority = triagePriorityChip(triage.priority);
    if (priority) meta.append(priority);
    if (triage.focus) {
      const focus = node("span","triage-focus-pill","★ Focus");
      focus.title = "Your focus for today";
      meta.append(focus);
    }
  }
  main.append(meta);
  main.addEventListener("click", () => openCard(card.id, main).catch(error => toastError(error.message)));
  const actions = node("span","card-row-actions");
  if (personal) actions.append(triageControls(card));
  const next = (MOVES[card.stage] || [])[0];
  if (next) {
    const move = button(`Move to ${next}`, "mini-action primary-action");
    move.title = `Move card #${card.id} to ${next}`;
    move.setAttribute("aria-label", `Move ${card.title} to ${next}`);
    move.addEventListener("click", () => {
      move.disabled = true;
      moveCardStage(card.id, next).then(() => renderMe()).catch(error => { move.disabled = false; notify("#message", error.message, true); });
    });
    actions.append(move);
  }
  const reply = button("Reply", "mini-action");
  reply.title = `Reply to card #${card.id}`;
  reply.setAttribute("aria-label", `Reply on ${card.title}`);
  reply.addEventListener("click", () => inlineReply(card, list, row));
  actions.append(reply);
  row.append(main, actions);
  list.append(row);
  return row;
}
function commentRow(item) {
  const row = button("", "comment-row");
  row.setAttribute("aria-label", `Open the comment on ${item.card_title}`);
  const mark = node("span","comment-row-mark","“");
  mark.setAttribute("aria-hidden","true");
  const copy = node("span","comment-row-copy");
  copy.append(node("span","comment-row-title", item.card_title), node("span","comment-row-text", item.text));
  row.append(mark, copy);
  if (item.created_at) {
    const time = node("time","comment-row-time", shortDate(item.created_at));
    time.dateTime = item.created_at;
    time.title = new Date(item.created_at).toLocaleString();
    row.append(time);
  }
  row.addEventListener("click", () => openCardComment(item.card_id, item.id, row).catch(error => toastError(error.message)));
  return row;
}
function fileRow(kind, label, projectId, open) {
  const row = button("", "file-row");
  row.setAttribute("aria-label", `Open ${kind === "DOC" ? "document" : "brief"} ${label}`);
  row.append(node("span","file-row-icon " + (kind === "DOC" ? "is-doc" : "is-brief"), kind));
  const copy = node("span","file-row-copy");
  copy.append(node("strong","",label));
  if (projectId) copy.append(projectBadge(projectId));
  row.append(copy);
  row.addEventListener("click", () => open(row));
  return row;
}
function filesGroup(title, items, kind, emptyText) {
  const card = bentoCard(title, items.length);
  if (!items.length) card.append(bentoEmpty(emptyText));
  else {
    const list = node("div","file-list");
    for (const item of items) list.append(fileRow(kind, item.label, item.project_id, item.open));
    card.append(list);
  }
  return card;
}
function queueBanner(icon, title, copy, ctaLabel, onCta) {
  const banner = node("div","queue-banner");
  banner.append(node("span","queue-banner-icon",icon));
  const text = node("div","queue-banner-copy");
  text.append(node("strong","",title), node("p","",copy));
  banner.append(text);
  if (ctaLabel) {
    const cta = button(ctaLabel, "mini-action primary-action");
    cta.addEventListener("click", onCta);
    banner.append(cta);
  }
  return banner;
}
async function renderMe() {
  const box = $("#me-content");
  stateView(box, "loading", "Loading your workspace…");
  try { await Promise.all([loadBoard(), loadPeople()]); }
  catch (e) { box.className = "me-workspace"; stateView(box, "error", "Could not load your workspace: " + e.message, () => setView("me", state.profilePerson)); return; }
  const pid = state.profilePerson ?? state.user?.person_id;
  const person = personById(pid);
  if (!person) { box.className = "me-workspace"; stateView(box, "empty", "This account has no team profile yet."); return; }
  const isSelf = state.user && String(person.id) === String(state.user.person_id);
  // The previews endpoint is account-bound, so teammates get an honest note
  // instead of a borrowed queue. Comments are workspace-visible.
  const fetched = await Promise.allSettled([
    isSelf ? api("/api/v1/assistant/proposals") : Promise.resolve({proposals: []}),
    api(`/api/v1/people/${person.id}/comments?limit=12`),
  ]);
  const pending = fetched[0].status === "fulfilled" ? (fetched[0].value.proposals || []) : [];
  const feed = fetched[1].status === "fulfilled" ? (fetched[1].value || {comments: []}) : {comments: []};
  if (fetched[0].status === "rejected") notify("#message", fetched[0].reason.message, true);
  if (fetched[1].status === "rejected") notify("#message", fetched[1].reason.message, true);
  const mine = state.cards.filter(c => c.assignee && String(c.assignee.identifier) === String(person.id));
  const openCards = mine.filter(c => c.stage !== "Done")
    .sort((a, b) => (dueDate(a) || new Date(8640000000000000)) - (dueDate(b) || new Date(8640000000000000)));
  const openDue = openCards.filter(c => dueDate(c));
  const queue = state.cards.filter(c => c.stage === "Validation");
  const checks = mine.filter(c => c.stage === "Checks");
  const myProjects = [...new Set(mine.map(c => c.project_id).filter(Boolean))];
  let docs = [], briefs = [];
  if (myProjects.length) {
    const got = await Promise.allSettled([api("/api/v1/knowledge"), api("/api/v1/prds")]);
    if (got[0].status === "fulfilled") docs = got[0].value.documents || [];
    if (got[1].status === "fulfilled") briefs = Array.isArray(got[1].value) ? got[1].value : [];
  }
  const docList = docs.filter(d => myProjects.includes(d.project_id));
  const briefList = briefs.filter(b => myProjects.includes(b.project_id));
  const docItems = docList.map(d => ({kind:"DOC", label:d.source_name, project_id:d.project_id, open:() => $("#knowledge-open").click()}));
  const briefItems = briefList.map(b => ({kind:"BRIEF", label:b.title, project_id:b.project_id, open:opener => openBriefWith(b.id, opener)}));

  box.className = "me-workspace";
  box.replaceChildren();

  const role = person.workspace_role === "owner"
    ? "Workspace owner"
    : person.account_status === "active" ? "Member"
    : person.account_status === "invited" ? "Invited" : "Profile only";
  const handle = usernameFor(person);
  const projectId = $("#project-filter").value;
  // Project overrides arrive with the people payload keyed "project:<id>";
  // they replace only skills/responsibility, never the global profile.
  const scoped = projectId ? person.scoped_skills?.[`project:${projectId}`] : null;
  const override = scoped && Array.isArray(scoped.skills) ? scoped : null;
  const skills = override ? override.skills : (person.skills || []);
  const responsibility = override ? override.responsibility : (person.responsibility || "");

  function identityRail() {
    const rail = node("aside","identity-rail");
    const top = node("div","identity-top");
    top.append(node("span", avatarClass(person) + " avatar-xl identity-avatar", initials(person.name)));
    top.append(node("h2","identity-name", person.name));
    if (handle) {
      const pill = button("@" + handle, "handle-pill");
      pill.title = "Copy @" + handle;
      pill.setAttribute("aria-label", `Copy @${handle}`);
      pill.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText("@" + handle);
          pill.classList.add("is-copied");
          toastSuccess("Handle copied to the clipboard.");
          setTimeout(() => pill.classList.remove("is-copied"), 1600);
        } catch (error) { toastError("Could not copy the handle."); }
      });
      top.append(pill);
    } else top.append(node("span","handle-pill is-disabled","No @handle"));
    const meta = node("div","identity-meta");
    meta.append(node("span","role-pill",role));
    if (!isSelf) {
      const back = button("← Back to team", "identity-back");
      back.title = "Return to the team roster";
      back.addEventListener("click", () => setView("team"));
      meta.append(back);
    }
    top.append(meta);
    if (responsibility) top.append(node("p","identity-resp", responsibility));
    rail.append(top);

    const skillsBlock = node("section","identity-section");
    const skillsHead = node("div","identity-section-head");
    skillsHead.append(node("h3","eyebrow","Skills"));
    if (override) {
      const badge = node("span","override-badge","Project override");
      badge.title = "This project carries its own skill list for " + person.name;
      skillsHead.append(badge);
    }
    const canEditSkills = (isSelf || state.user?.is_admin) && (person.user_id || isSelf);
    if (canEditSkills) {
      const project = projectId && projectId !== "__none__"
        ? (state.projects.find(item => item.id === projectId) || {id: projectId, name: "this project"})
        : null;
      const edit = button(project ? "Edit project skills" : "Edit global skills", "identity-back");
      edit.title = project
        ? "Customize this person's skills for the selected project"
        : "Edit the global profile every board falls back to";
      edit.addEventListener("click", () => {
        const editorMember = {
          person_id: person.id,
          user_id: person.user_id ?? (isSelf ? state.user.id : null),
          name: person.name,
          skills: skills,
          responsibility: responsibility,
          global_skills: person.skills || [],
          global_responsibility: person.responsibility || "",
          overridden: !!override,
        };
        const onDone = () => renderMe().catch(error => notify("#message", error.message, true));
        if (project) openSkillEditor({kind:"project", id:project.id, name:project.name}, editorMember, onDone);
        else openSkillEditor({kind:"global", personId:person.id, name:person.name}, editorMember, onDone);
      });
      skillsHead.append(edit);
    }
    skillsBlock.append(skillsHead);
    if (skills.length) {
      const chips = node("div","skill-chips");
      for (const skill of skills) chips.append(node("span","skill-chip",skill));
      skillsBlock.append(chips);
    } else skillsBlock.append(node("p","bento-empty","No skills listed."));
    rail.append(skillsBlock);

    const stagesBlock = node("section","identity-section");
    stagesBlock.append(node("h3","eyebrow","Card distribution"));
    const distribution = ["Ready","Building","Validation","Done"].map(stage => ({stage, count: mine.filter(c => c.stage === stage).length}));
    const total = distribution.reduce((sum, item) => sum + item.count, 0);
    const bars = node("div","stage-bars");
    for (const item of distribution) {
      const pct = total ? Math.round(item.count / total * 100) : 0;
      const row = node("div","stage-bar-row");
      row.append(node("span","stage-bar-label",item.stage));
      const meter = document.createElement("progress");
      meter.className = "stage-meter meter-" + item.stage.toLowerCase();
      meter.max = Math.max(1, total);
      meter.value = item.count;
      meter.setAttribute("aria-label", `${item.stage}: ${item.count} card${item.count === 1 ? "" : "s"} (${pct}%)`);
      const pctLabel = node("span","stage-bar-pct");
      pctLabel.append(node("span","mono-num",String(item.count)), document.createTextNode(" · " + pct + "%"));
      row.append(meter, pctLabel);
      bars.append(row);
    }
    stagesBlock.append(bars);
    rail.append(stagesBlock);
    return rail;
  }

  function approvalCard() {
    const card = bentoCard("Awaiting your approval", isSelf ? pending.length : null);
    card.dataset.meApprovals = "1";
    if (!isSelf) {
      card.append(queueBanner("🔒","Approvals are account-bound",
        `Previews belong to the account that requested them. Ask ${person.name} to review from their own Plan with AI.`));
      return card;
    }
    if (!pending.length) {
      card.append(queueBanner("✓","Nothing waiting",
        "Previews you request from Plan with AI appear here until they expire.",
        "Open Plan with AI", () => showDialog($("#assistant-dialog"), $("#assistant-open"))));
      return card;
    }
    const list = node("div","queue-list");
    for (const p of pending) {
      const row = node("div","queue-row");
      const main = button("", "queue-row-main");
      const kind = KIND_LABELS[p.kind] || p.kind;
      main.append(node("span","queue-row-title",kind));
      if (p.expires_at) main.append(node("span","queue-row-meta",
        "expires " + new Date(p.expires_at).toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})));
      main.addEventListener("click", () => showDialog($("#assistant-dialog"), main));
      const actions = node("span","queue-row-actions");
      const approve = button("Apply", "mini-action primary-action");
      approve.setAttribute("aria-label", `Apply ${kind} preview`);
      approve.addEventListener("click", () => actOnProposal(p, true, approve));
      const discard = button("Discard", "mini-action");
      discard.setAttribute("aria-label", `Discard ${kind} preview`);
      discard.addEventListener("click", () => actOnProposal(p, false, discard));
      actions.append(approve, discard);
      row.append(main, actions);
      list.append(row);
    }
    card.append(list);
    return card;
  }

  function validationCard() {
    const card = bentoCard("Awaiting human validation", queue.length);
    card.dataset.meValidation = "1";
    if (!queue.length) {
      card.append(queueBanner("◷","Validation is clear",
        "No card is waiting for a human check right now.",
        "View board", openValidationColumn));
      return card;
    }
    const list = node("div","queue-list");
    for (const c of queue) {
      const row = button("", "queue-row queue-row-button");
      const copy = node("span","queue-row-main");
      const meta = node("span","queue-row-meta");
      meta.append(node("span","mono-num","#" + c.id));
      if (c.project_id) meta.append(projectBadge(c.project_id));
      copy.append(node("span","queue-row-title",c.title), meta);
      row.append(copy, node("span","badge badge-blush","Validation"));
      row.addEventListener("click", () => openCard(c.id, row).catch(error => toastError(error.message)));
      list.append(row);
    }
    card.append(list);
    return card;
  }

  function overviewPanel() {
    const grid = node("div","overview-bento");
    const dueCard = bentoCard("Upcoming deadlines", openDue.length, "bento-span-2");
    dueCard.dataset.meDeadlines = "1";
    if (!openDue.length) {
      dueCard.append(queueBanner("◷","No deadlines yet",
        "Give a card a due date and it appears here, soonest first.",
        "Open board", () => setView("board")));
    } else {
      const dueGrid = node("div","deadline-grid");
      for (const c of openDue.slice(0, 6)) dueGrid.append(deadlineCard(c));
      dueCard.append(dueGrid);
      if (openDue.length > 6) {
        const more = button(`All ${openDue.length} deadlines →`, "bento-more");
        more.addEventListener("click", () => selectTab("deadlines"));
        dueCard.append(more);
      }
    }
    grid.append(dueCard);

    const cards = bentoCard(isSelf ? "Actionable cards" : "Their cards", openCards.length);
    if (!openCards.length) {
      cards.append(bentoEmpty("Nothing is assigned right now."));
    } else {
      const list = node("div","card-list");
      for (const c of openCards.slice(0, 5)) cardRow(c, list, isSelf);
      cards.append(list);
      if (openCards.length > 5) {
        const more = button(`View all ${openCards.length} cards →`, "bento-more");
        more.addEventListener("click", () => selectTab("cards"));
        cards.append(more);
      }
    }
    grid.append(cards);

    const queues = node("div","queue-stack");
    queues.append(approvalCard(), validationCard());
    grid.append(queues);

    const comments = bentoCard("Recent comments", feed.comments.length);
    comments.dataset.meComments = "1";
    if (!feed.comments.length) comments.append(bentoEmpty("No comments yet. Replies on any card show up here."));
    else {
      const list = node("div","comment-list");
      for (const item of feed.comments.slice(0, 4)) list.append(commentRow(item));
      comments.append(list);
      if (feed.comments.length > 4) comments.append(bentoNote(`Showing the latest 4 of ${feed.comments.length}.`));
    }
    grid.append(comments);

    const files = bentoCard("Project files", docItems.length + briefItems.length);
    if (!myProjects.length) files.append(bentoEmpty("No projects attached to these cards yet."));
    else {
      const rows = [...docItems, ...briefItems];
      if (!rows.length) files.append(bentoEmpty("No documents or briefs on these projects yet."));
      else {
        const list = node("div","file-list");
        for (const item of rows.slice(0, 4)) list.append(fileRow(item.kind, item.label, item.project_id, item.open));
        files.append(list);
        if (rows.length > 4) files.append(bentoNote(`Showing 4 of ${rows.length} files.`));
      }
    }
    grid.append(files);
    return grid;
  }

  function cardsPanel() {
    const card = bentoCard(isSelf ? "My Cards" : "Their cards", mine.length, "bento-span-2");
    card.dataset.meCards = "1";
    if (!mine.length) {
      card.append(queueBanner("▦","No cards assigned",
        "Assign a card to " + (isSelf ? "yourself" : person.name) + " and it appears here.",
        "Open board", () => setView("board")));
      return card;
    }
    const list = node("div","card-list");
    // Personal triage is a ranking, not decoration: the pinned card comes
    // first, then High/Normal/Low, and stage order breaks ties.
    const ordered = isSelf ? [...mine].sort(triageSort)
      : [...mine].sort((a, b) => STAGES.indexOf(a.stage) - STAGES.indexOf(b.stage));
    for (const c of ordered) cardRow(c, list, isSelf);
    card.append(list);
    return card;
  }

  function deadlinesPanel() {
    const card = bentoCard("Deadlines", openDue.length, "bento-span-2");
    card.dataset.meDeadlines = "1";
    if (!openDue.length) {
      card.append(queueBanner("◷","No deadlines yet",
        "Give a card a due date and it appears here, soonest first.",
        "Open board", () => setView("board")));
    } else {
      const grid = node("div","deadline-grid");
      for (const c of openDue) grid.append(deadlineCard(c));
      card.append(grid);
    }
    return card;
  }

  function filesPanel() {
    if (!myProjects.length) {
      const card = bentoCard("Project files", 0, "bento-span-2");
      card.append(bentoEmpty("No projects attached to these cards yet."));
      return card;
    }
    const grid = node("div","files-bento");
    grid.append(filesGroup("Documents", docItems, "DOC", "No documents on these projects yet."));
    grid.append(filesGroup("Project briefs", briefItems, "BRIEF", "No saved briefs on these projects yet."));
    return grid;
  }

  const canvas = node("div","bento-canvas");
  const tabs = node("div","bento-tabs");
  tabs.setAttribute("role","tablist");
  tabs.setAttribute("aria-label","Workspace panels");
  const panel = node("div","bento-panel");
  panel.id = "me-panel";
  panel.setAttribute("role","tabpanel");
  panel.tabIndex = 0;
  const tabButtons = {};
  const builders = {overview:overviewPanel, cards:cardsPanel, deadlines:deadlinesPanel, files:filesPanel};
  let active = state.meTabs[String(person.id)] || "overview";
  if (!ME_TABS.some(t => t.id === active)) active = "overview";
  function selectTab(id) {
    if (!ME_TABS.some(t => t.id === id)) id = "overview";
    active = id;
    state.meTabs[String(person.id)] = id;
    for (const [key, btn] of Object.entries(tabButtons)) {
      btn.setAttribute("aria-selected", key === id ? "true" : "false");
      btn.tabIndex = key === id ? 0 : -1;
    }
    panel.setAttribute("aria-labelledby", "me-tab-" + id);
    panel.replaceChildren(builders[id]());
  }
  for (const tab of ME_TABS) {
    const btn = button(tab.label, "bento-tab");
    btn.id = "me-tab-" + tab.id;
    btn.setAttribute("role","tab");
    btn.setAttribute("aria-controls","me-panel");
    btn.addEventListener("click", () => selectTab(tab.id));
    btn.addEventListener("keydown", event => {
      if (!["ArrowRight","ArrowLeft","Home","End"].includes(event.key)) return;
      event.preventDefault();
      const index = ME_TABS.findIndex(t => t.id === active);
      const next = event.key === "Home" ? 0
        : event.key === "End" ? ME_TABS.length - 1
        : (index + (event.key === "ArrowRight" ? 1 : -1) + ME_TABS.length) % ME_TABS.length;
      selectTab(ME_TABS[next].id);
      tabButtons[ME_TABS[next].id].focus();
    });
    tabs.append(btn);
    tabButtons[tab.id] = btn;
  }
  canvas.append(tabs, panel);

  const hero = node("div","me-hero");
  const heroItems = [
    {n: openCards.length, label: isSelf ? "My open cards" : "Open cards", tone: openCards.length ? "teal" : "",
     icon:"▦", link:"Jump to cards →", onLink:() => selectTab("cards")},
    isSelf
      ? {n: pending.length, label:"Awaiting your approval", tone: pending.length ? "amber" : "",
         icon:"✓", link:"Review →", onLink:() => showDialog($("#assistant-dialog"), $("#assistant-open"))}
      : {n: checks.length, label:"In checks", tone: checks.length ? "lav" : "",
         icon:"◇", link:"Jump to cards →", onLink:() => selectTab("cards")},
    {n: queue.length, label:"Awaiting validation", tone: queue.length ? "blush" : "",
     icon:"◷", link:"View board →", onLink:openValidationColumn},
    {n: feed.comments.length, label:"Recent comments", tone: "",
     icon:"✎", link:"Open feed →", onLink:() => { selectTab("overview"); requestAnimationFrame(() => panel.querySelector("[data-me-comments]")?.scrollIntoView({block:"center", behavior:"smooth"})); }},
  ];
  for (const item of heroItems) hero.append(heroKpi(item));

  const layout = node("div","me-layout");
  layout.append(identityRail(), canvas);
  box.append(hero, layout);
  selectTab(active);
}
async function openBriefWith(id, opener) {
  await openBrief(opener || $("#me-content"));
  const select = $("#brief-library");
  if ([...select.options].some(o => o.value === String(id))) { select.value = String(id); select.dispatchEvent(new Event("change")); }
}
async function actOnProposal(p, approve, control) {
  control.disabled = true;
  try {
    const body = {conversation_id: p.conversation_id};
    if (approve) body.approve = true;
    const path = `/api/v1/assistant/proposals/${p.id}/${approve ? "confirm" : "cancel"}`;
    const result = await api(path, json("POST", body));
    notify("#message", result.message || (approve ? "Preview applied." : "Preview discarded."));
    renderMe();
  } catch (e) {
    control.disabled = false;
    notify("#message", e.message, true);
    // Expired or already acted on: the row is stale by definition.
    if (/expired|no longer pending/i.test(e.message)) renderMe();
  }
}
function inlineReply(card, container, afterWrap) {
  const open = container.querySelector("[data-reply-for]");
  if (open && open.dataset.replyFor === String(card.id)) { open.remove(); return; }
  if (open) open.remove();
  const form = node("form","inline-reply");
  form.dataset.replyFor = String(card.id);
  const input = document.createElement("textarea");
  input.rows = 2; input.required = true;
  input.placeholder = `Reply on “${card.title}”…`;
  input.setAttribute("aria-label", `Reply on card ${card.id}`);
  const actions = node("div","inline-reply-actions");
  const send = button("Comment","button-primary"); send.type = "submit";
  const cancel = button("Cancel"); cancel.type = "button";
  cancel.addEventListener("click", () => form.remove());
  actions.append(send, cancel);
  form.append(input, actions);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    send.disabled = true;
    api(`/api/v1/cards/${card.id}/comments`, json("POST", {text}))
      .then(() => { notify("#message", "Comment added."); renderMe(); })
      .catch(e => { send.disabled = false; notify("#message", e.message, true); });
  });
  afterWrap.after(form);
  input.focus();
}
async function renderTeam() {
  const grid = $("#team-content");
  stateView(grid, "loading", "Loading teams…");
  try {
    await Promise.all([loadBoard(), loadPeople(), loadTeams(), loadSavedTeams(),
      loadWorkplaceDirectory(), loadNotifications()]);
  } catch (error) {
    stateView(grid, "error", "Could not load teams: " + error.message, () => setView("team"));
    return;
  }
  if (state.teamDirectory.teamFilter &&
      !state.savedTeams.some(team => String(team.id) === String(state.teamDirectory.teamFilter)))
    state.teamDirectory.teamFilter = null;
  grid.className = "team-workspace";
  grid.replaceChildren();
  const shell = node("div", "team-shell");
  grid.append(shell);

  const head = node("header", "team-head");
  const copy = node("div", "team-head-copy");
  copy.append(node("p", "eyebrow", "People, squads and spaces"),
    node("h2", "", "Teams & Boards."));
  copy.append(node("p", "team-sub",
    `${plural(state.workplace.length, "person", "people")} in the directory · ` +
    `${plural(state.savedTeams.length, "team")} · ${plural(state.teams.length, "board")}`));
  const headActions = node("div", "team-head-actions");
  const newTeam = button("+ New Team", "button-primary");
  newTeam.addEventListener("click", () => openSquadForm(null));
  const newBoard = button("+ New Board", "button-quiet");
  newBoard.addEventListener("click", openTeamChoose);
  const joinBoard = button("Join a board", "button-quiet");
  joinBoard.addEventListener("click", openTeamJoin);
  headActions.append(newTeam, newBoard, joinBoard);
  head.append(copy, headActions);
  shell.append(head);

  const tabs = node("div", "segmented team-tabs");
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Teams and boards");
  for (const [view, label, count] of [
    ["people", "Teams & People", state.workplace.length],
    ["boards", "Boards", state.teams.length],
  ]) {
    const tab = button(`${label} · ${count}`, "segment");
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-selected", state.teamDirectory.view === view ? "true" : "false");
    tab.setAttribute("aria-pressed", state.teamDirectory.view === view ? "true" : "false");
    tab.addEventListener("click", () => {
      state.teamDirectory.view = view;
      renderTeam();
    });
    tabs.append(tab);
  }
  shell.append(tabs);

  const body = node("div", "team-tab-body");
  shell.append(body);
  body.append(state.teamDirectory.view === "boards" ? boardsPanel() : teamsPeoplePanel());
}

// --- Teams & People: directory, saved squads, talent cards -----------------
function teamsPeoplePanel() {
  const panel = node("section", "team-panel teams-people-panel");
  const toolbar = node("div", "people-toolbar");
  const search = node("div", "directory-search");
  const input = document.createElement("input");
  input.type = "search";
  input.id = "team-people-search";
  input.placeholder = "Filter by name, @username, talent, or work handled…";
  input.value = state.teamDirectory.query || "";
  input.setAttribute("aria-label", "Search the workplace directory");
  input.addEventListener("input", () => {
    state.teamDirectory.query = input.value;
    renderPeopleBody();
  });
  search.append(input);
  toolbar.append(search);

  const toggle = node("div", "segmented");
  toggle.setAttribute("role", "group");
  toggle.setAttribute("aria-label", "Directory layout");
  for (const [layout, label] of [["grid", "Grid"], ["list", "List"]]) {
    const btn = button(label, "segment");
    btn.setAttribute("aria-pressed", state.teamDirectory.layout === layout ? "true" : "false");
    btn.addEventListener("click", () => {
      state.teamDirectory.layout = layout;
      renderTeam();
    });
    toggle.append(btn);
  }
  toolbar.append(toggle);
  panel.append(toolbar);
  panel.append(savedTeamsStrip());
  const body = node("div", "people-directory-body");
  body.id = "people-directory-body";
  panel.append(body);
  renderPeopleBody(body);
  return panel;
}

function savedTeamsStrip() {
  const strip = node("div", "saved-teams-strip");
  const all = button("", "saved-team-pill" + (state.teamDirectory.teamFilter ? "" : " is-active"));
  all.append(node("strong", "", "All people"),
    node("span", "muted small", String(state.workplace.length)));
  all.addEventListener("click", () => {
    state.teamDirectory.teamFilter = null;
    renderTeam();
  });
  strip.append(all);
  for (const team of state.savedTeams) {
    const active = String(state.teamDirectory.teamFilter) === String(team.id);
    const pill = node("div", "saved-team-pill" + (active ? " is-active" : ""));
    const pick = button("", "saved-team-main");
    pick.append(node("strong", "", team.name),
      node("span", "muted small", `${team.member_count} ${team.member_count === 1 ? "person" : "people"}`));
    if (team.members.length) pick.append(memberAvatarStack(team.members.slice(0, 4)));
    pick.addEventListener("click", () => {
      state.teamDirectory.teamFilter = active ? null : team.id;
      renderTeam();
    });
    pill.append(pick);
    const edit = button("✎", "icon-button saved-team-edit");
    edit.setAttribute("aria-label", `Edit team ${team.name}`);
    edit.title = "Edit team";
    edit.addEventListener("click", event => {
      event.stopPropagation();
      openSquadForm(team);
    });
    pill.append(edit);
    strip.append(pill);
  }
  if (!state.savedTeams.length) {
    const hint = node("span", "muted small saved-teams-hint",
      "No Teams yet — create one to invite a whole squad to any board.");
    strip.append(hint);
  }
  return strip;
}

function renderPeopleBody(host = $("#people-directory-body")) {
  const body = host;
  if (!body) return;
  const directory = state.teamDirectory;
  const team = directory.teamFilter
    ? state.savedTeams.find(item => String(item.id) === String(directory.teamFilter))
    : null;
  const memberIds = team ? new Set(team.members.map(member => String(member.user_id))) : null;
  const query = directory.query.trim().toLowerCase();
  const entries = state.workplace.filter(person => {
    if (memberIds && !memberIds.has(String(person.user_id))) return false;
    if (!query) return true;
    return [person.name, person.username, person.responsibility || "",
      ...(person.skills || []), ...(person.most_handled || []).map(item => item.label)]
      .join(" ").toLowerCase().includes(query);
  });
  body.replaceChildren();
  const summary = node("div", "directory-summary");
  summary.append(node("span", "muted small",
    `${plural(entries.length, "person", "people")}${team ? ` in ${team.name}` : ""}${query ? " matching" : ""}`));
  body.append(summary);
  if (!entries.length) {
    body.append(node("p", "state-empty",
      query ? "No one matches that search." : "No people here yet. Anyone who joins a board appears automatically."));
    return;
  }
  if (directory.layout === "list") {
    const list = node("div", "directory-list");
    for (const person of entries) list.append(personListRow(person));
    body.append(list);
  } else {
    const grid = node("div", "people-card-grid");
    for (const person of entries) grid.append(personTalentCard(person));
    body.append(grid);
  }
}

function mostHandledRow(person) {
  const row = node("div", "most-handled-row");
  row.append(node("span", "most-handled-label", "Most handled"));
  const items = (person.most_handled || []).slice(0, 3);
  if (!items.length) {
    row.append(node("span", "muted small", "No finished cards yet"));
    return row;
  }
  for (const item of items) {
    const pill = node("span", "most-handled-pill");
    pill.append(node("span", "spark", "✦"), node("span", "", item.label));
    pill.title = `${item.count} completed ${item.count === 1 ? "card" : "cards"}`;
    row.append(pill);
  }
  return row;
}

function personTalentCard(person) {
  const card = button("", "people-talent-card");
  const top = node("div", "directory-card-top");
  top.append(node("span", avatarClass(person, "avatar avatar-lg directory-avatar"), initials(person.name)));
  const identity = node("div", "directory-identity");
  identity.append(node("strong", "directory-name", person.name),
    node("span", "people-handle", "@" + (person.username || usernameFor(person))));
  top.append(identity);
  const pills = node("div", "directory-pills");
  pills.append(rolePill(person.workspace_role === "owner" ? "owner" : "member"));
  card.append(top, pills);

  card.append(node("span", "talent-label", "Talents"));
  card.append((person.skills || []).length
    ? skillChips(person.skills, 4)
    : node("p", "bento-empty", "No skills listed."));
  card.append(mostHandledRow(person));

  const privileged = !!state.user?.is_admin;
  const stats = memberStats(person.id, null, privileged);
  const footer = node("div", "directory-card-foot");
  if (privileged) {
    footer.append(statCell(stats.ready, "Ready"), statCell(stats.building, "Building"), statCell(stats.done, "Done"));
  } else {
    footer.append(statCell(stats.open, "Open"), statCell(stats.done, "Done"));
  }
  card.append(footer);
  card.setAttribute("aria-label", `Open ${person.name}'s profile`);
  card.addEventListener("click", () => setView("me", person.id));
  return card;
}

function personListRow(person) {
  const row = node("div", "directory-row");
  const who = button("", "directory-row-main");
  who.append(node("span", avatarClass(person, "avatar directory-avatar"), initials(person.name)));
  const copy = node("div", "directory-row-copy");
  const title = node("div", "directory-row-title");
  title.append(node("strong", "", person.name),
    node("span", "people-handle", "@" + (person.username || usernameFor(person))));
  copy.append(title);
  if ((person.skills || []).length) copy.append(skillChips(person.skills, 4));
  copy.append(mostHandledRow(person));
  who.append(copy);
  who.addEventListener("click", () => setView("me", person.id));
  row.append(who);
  const meta = node("div", "directory-row-meta");
  meta.append(rolePill(person.workspace_role === "owner" ? "owner" : "member"));
  row.append(meta);
  return row;
}

// --- Boards: bento grid -----------------------------------------------------
function boardsPanel() {
  const panel = node("section", "team-panel boards-panel");
  const head = node("div", "panel-head");
  const title = node("div", "panel-title");
  title.append(node("h3", "", "Boards"),
    node("p", "muted small", "Each board holds projects, cards, members and its own join code."));
  head.append(title);
  const actions = node("div", "panel-actions");
  const join = button("Join with a code", "button-quiet");
  join.addEventListener("click", openTeamJoin);
  const add = button("+ New board", "button-primary");
  add.addEventListener("click", openTeamChoose);
  actions.append(join, add);
  head.append(actions);
  panel.append(head);
  if (!state.teams.length) {
    panel.append(queueBanner("▦", "No boards yet",
      "Create one, then invite a saved Team or share its join code.", "Create a board", openTeamChoose));
    return panel;
  }
  const grid = node("div", "boards-bento-grid");
  for (const board of state.teams) grid.append(boardBentoCard(board));
  panel.append(grid);
  return panel;
}

function boardBentoCard(board) {
  const card = node("article", "board-bento-card");
  const top = node("div", "board-bento-top");
  const title = node("div", "board-bento-title");
  title.append(node("h4", "", board.name));
  if (board.description) title.append(node("p", "team-board-desc", board.description));
  top.append(title);
  card.append(top);

  const roleRow = node("div", "board-role-row");
  roleRow.append(rolePill(board.role));
  if (board.pending_count) roleRow.append(node("span", "attention-pill", `${board.pending_count} request${board.pending_count === 1 ? "" : "s"}`));
  if (board.pending_invite_count) roleRow.append(node("span", "meta-pill", `${board.pending_invite_count} invite${board.pending_invite_count === 1 ? "" : "s"} pending`));
  card.append(roleRow);

  const stats = node("div", "board-bento-stats");
  stats.append(statBlock(board.member_count || 0, "members"),
    statBlock(board.active_card_count || 0, "active cards"),
    statBlock(board.card_count || 0, "cards"));
  card.append(stats);

  const people = node("div", "team-board-people");
  people.append(memberAvatarStack(board.member_preview || []));
  people.append(node("span", "muted small", plural(board.member_count || 0, "member")));
  card.append(people);

  const actions = node("div", "team-board-actions");
  if (board.is_owner) {
    const edit = button("Edit", "mini-action");
    edit.addEventListener("click", () => openTeamForm(board));
    actions.append(edit);
    const code = button("Join code", "mini-action");
    code.title = "Generate a new code; the old one stops working.";
    code.addEventListener("click", () => showJoinCode(board));
    actions.append(code);
  }
  const invite = button("Invite / Members", "mini-action primary-action");
  invite.addEventListener("click", () => openBoardInvite(board));
  actions.append(invite);
  card.append(actions);
  return card;
}

async function loadTeams() {
  const data = await api("/api/v1/team-boards");
  state.teams = data.boards;
}

function teamBoardsSection() {
  const panel = node("section", "team-panel team-boards-panel");
  const head = node("div", "panel-head");
  const title = node("div", "panel-title");
  title.append(node("h3", "", "Team boards"),
    node("p", "muted small", "Each board has its own roster, roles and join code."));
  head.append(title);
  const actions = node("div", "panel-actions");
  const add = button("+ New team board", "button-primary");
  add.addEventListener("click", openTeamChoose);
  actions.append(add);
  head.append(actions);
  panel.append(head);
  if (!state.teams.length) {
    panel.append(queueBanner("▦", "No team boards yet",
      "Create one, then add accounts from the directory.", "Create a board", openTeamChoose));
    return panel;
  }
  const grid = node("div", "team-board-grid");
  for (const team of state.teams) grid.append(teamBoardCard(team));
  panel.append(grid);
  return panel;
}

function teamBoardCard(team) {
  const card = node("article", "team-board-card");
  const top = node("div", "team-board-top");
  const title = node("div", "team-board-title");
  title.append(node("h4", "", team.name));
  if (team.description) title.append(node("p", "team-board-desc", team.description));
  top.append(title);
  if (team.status === "pending") top.append(node("span", "attention-pill", "Awaiting approval"));
  card.append(top);

  const strip = node("div", "role-strip " + roleClass(team.role));
  strip.append(node("span", "role-strip-dot"),
    node("span", "role-strip-role", ROLE_LABEL[team.role] || team.role),
    node("span", "role-strip-sep", "·"),
    node("span", "role-strip-status", team.status === "pending" ? "Request sent" : "Active board"));
  card.append(strip);

  const stats = node("div", "team-board-stats");
  stats.append(
    statBlock(team.member_count || 0, "members"),
    statBlock(team.active_card_count || 0, "active cards"),
    statBlock(team.overdue_count || 0, "overdue", (team.overdue_count || 0) > 0));
  card.append(stats);

  const people = node("div", "team-board-people");
  people.append(memberAvatarStack(team.member_preview || []));
  people.append(node("span", "muted small", team.pending_count
    ? `${plural(team.pending_count, "request")} to approve`
    : plural(team.member_count || 0, "member")));
  card.append(people);

  const actions = node("div", "team-board-actions");
  if (team.is_owner) {
    const edit = button("Edit", "mini-action");
    edit.addEventListener("click", () => openTeamForm(team));
    actions.append(edit);
    const code = button("Join code", "mini-action");
    code.title = "Generate a new code; the old one stops working.";
    code.addEventListener("click", () => showJoinCode(team));
    actions.append(code);
  }
  const members = button("Members", "mini-action primary-action");
  members.addEventListener("click", () => showMembers(team));
  actions.append(members);
  card.append(actions);
  return card;
}

function statBlock(n, label, attention) {
  const box = node("div", "board-stat" + (attention ? " is-attention" : ""));
  box.append(node("b", "mono-num", String(n)), node("span", "", label));
  return box;
}

function teamPulseSection() {
  const panel = node("section", "team-panel team-pulse-panel");
  const head = node("div", "panel-head");
  head.append(node("h3", "", "Team pulse"), node("span", "muted small", "Live from the board"));
  panel.append(head);
  const open = state.cards.filter(card => card.stage !== "Done");
  const overdue = open.filter(card => dueDate(card) && daysUntil(card) < 0);
  const validation = state.cards.filter(card => card.stage === "Validation");
  const pending = state.teams.reduce((sum, team) => sum + (team.pending_count || 0), 0);
  const kpis = node("div", "pulse-kpis");
  kpis.append(
    pulseKpi(state.people.length, "people", ""),
    pulseKpi(open.length, "open cards", ""),
    pulseKpi(overdue.length, "overdue", overdue.length ? "is-coral" : ""),
    pulseKpi(validation.length, "in validation", validation.length ? "is-lav" : ""));
  panel.append(kpis);
  if (pending) {
    panel.append(queueBanner("◷", "Approvals waiting",
      `${plural(pending, "join request")} across your boards.`, "Review boards", () => {
        const team = state.teams.find(item => item.pending_count);
        if (team) showMembers(team);
      }));
  }
  const workload = state.people.map(person => ({
    person,
    count: open.filter(card => card.assignee &&
      String(card.assignee.identifier) === String(person.id)).length,
  })).filter(item => item.count).sort((a, b) => b.count - a.count).slice(0, 5);
  if (workload.length) {
    const list = node("div", "pulse-workload");
    list.append(node("h4", "", "Open workload"));
    for (const item of workload) {
      const row = node("div", "pulse-workload-row");
      row.append(avatarNode(item.person, item.person.name),
        node("span", "pulse-workload-name", item.person.name),
        node("span", "team-count mono-num", String(item.count)));
      list.append(row);
    }
    panel.append(list);
  }
  return panel;
}

function pulseKpi(n, label, tone) {
  const box = node("div", "pulse-kpi " + (tone || ""));
  box.append(node("b", "mono-num", String(n)), node("span", "", label));
  return box;
}

// --- Directory: Grid | List, search, board scope ---------------------------
function directoryPanel() {
  const panel = node("section", "team-panel directory-panel");
  const head = node("div", "panel-head directory-head");
  const title = node("div", "panel-title");
  title.append(node("h3", "", "Directory"),
    node("p", "muted small", "Search by name, @username or skill. Click a card for the full profile."));
  head.append(title);
  const controls = node("div", "directory-controls");

  const scopeLabel = document.createElement("label");
  scopeLabel.className = "directory-scope";
  scopeLabel.append(node("span", "field-label", "Scope"));
  const scope = document.createElement("select");
  scope.id = "directory-scope";
  scope.append(new Option("Whole workspace", ""));
  for (const team of state.teams.filter(team => team.status === "active"))
    scope.add(new Option(team.name, String(team.id)));
  scope.value = state.teamDirectory.scope || "";
  scope.addEventListener("change", () => {
    state.teamDirectory.scope = scope.value;
    renderDirectoryBody();
  });
  scopeLabel.append(scope);
  controls.append(scopeLabel);

  const search = node("div", "directory-search");
  const input = document.createElement("input");
  input.type = "search";
  input.id = "directory-search";
  input.placeholder = "Search people…";
  input.value = state.teamDirectory.query || "";
  input.setAttribute("aria-label", "Search the directory");
  input.addEventListener("input", () => {
    state.teamDirectory.query = input.value;
    renderDirectoryBody();
  });
  search.append(input);
  controls.append(search);

  const toggle = node("div", "segmented");
  toggle.setAttribute("role", "group");
  toggle.setAttribute("aria-label", "Directory layout");
  for (const [layout, label] of [["grid", "Grid"], ["list", "List"]]) {
    const btn = button(label, "segment");
    btn.dataset.layout = layout;
    btn.setAttribute("aria-pressed", state.teamDirectory.layout === layout ? "true" : "false");
    btn.addEventListener("click", () => {
      state.teamDirectory.layout = layout;
      for (const other of toggle.children) other.setAttribute("aria-pressed", other === btn ? "true" : "false");
      renderDirectoryBody();
    });
    toggle.append(btn);
  }
  controls.append(toggle);
  head.append(controls);
  panel.append(head);
  const body = node("div", "directory-body");
  body.id = "directory-body";
  panel.append(body);
  return panel;
}

async function directoryData(scope) {
  if (!scope) {
    return {
      entries: state.people.map(person => ({
        person_id: person.id,
        user_id: person.user_id,
        name: person.name,
        username: person.username || usernameFor(person),
        avatar_color: person.avatar_color || "",
        skills: person.skills || [],
        responsibility: person.responsibility || "",
        global_skills: person.skills || [],
        global_responsibility: person.responsibility || "",
        role: person.workspace_role,
        status: person.account_status,
        overridden: false,
        is_owner: person.workspace_role === "owner",
      })),
      roster: null,
    };
  }
  const roster = await loadBoardRoster(scope);
  return {
    entries: roster.members.map(member => ({...member, person_id: member.person_id})),
    roster,
  };
}

async function renderDirectoryBody() {
  const body = $("#directory-body");
  if (!body) return;
  const directory = state.teamDirectory;
  stateView(body, "loading", "Loading the directory…");
  try {
    const {entries, roster} = await directoryData(directory.scope);
    const query = directory.query.trim().toLowerCase();
    const filtered = query ? entries.filter(entry => [
      entry.name, entry.username, entry.responsibility || "", ...(entry.skills || []),
    ].join(" ").toLowerCase().includes(query)) : entries;
    body.replaceChildren();
    const summary = node("div", "directory-summary");
    summary.append(node("span", "muted small",
      `${plural(filtered.length, "person", "people")}${query ? " matching" : ""}`));
    body.append(summary);
    if (!filtered.length) {
      body.append(node("p", "state-empty",
        query ? "No one matches that search." : "No people in this scope yet."));
      return;
    }
    body.append(directory.layout === "list"
      ? directoryList(filtered, directory.scope, roster)
      : directoryGrid(filtered, directory.scope));
  } catch (error) {
    stateView(body, "error", "Could not load the directory: " + error.message, () => renderDirectoryBody());
  }
}

function directoryGrid(entries, scope) {
  const grid = node("div", "directory-grid");
  for (const entry of entries) grid.append(directoryCard(entry, scope));
  return grid;
}

function directoryCard(entry, scope) {
  const card = button("", "directory-card");
  const top = node("div", "directory-card-top");
  top.append(node("span", avatarClass(entry) + " avatar-lg directory-avatar", initials(entry.name)));
  const identity = node("div", "directory-identity");
  identity.append(node("strong", "directory-name", entry.name),
    node("span", "people-handle", "@" + entry.username));
  top.append(identity);
  card.append(top);

  const pills = node("div", "directory-pills");
  pills.append(rolePill(entry.role));
  if (entry.overridden) pills.append(node("span", "override-badge", "Custom"));
  if (entry.status !== "active") pills.append(accountStatusPill(entry.status));
  card.append(pills);

  card.append(entry.skills.length
    ? skillChips(entry.skills, 3)
    : node("p", "bento-empty", "No skills listed."));

  const privileged = scope ? ["owner", "leader"].includes(entry.role) : entry.role === "owner";
  const stats = memberStats(entry.person_id, scope || null, privileged);
  const footer = node("div", "directory-card-foot");
  if (privileged) {
    footer.append(statCell(stats.ready, "Ready"), statCell(stats.building, "Building"), statCell(stats.done, "Done"));
  } else {
    footer.append(statCell(stats.open, "Open"), statCell(stats.done, "Done"));
  }
  card.append(footer);
  card.setAttribute("aria-label", `Open ${entry.name}'s profile`);
  card.addEventListener("click", () => setView("me", entry.person_id));
  return card;
}

function statCell(n, label) {
  const cell = node("div", "directory-stat");
  cell.append(node("b", "mono-num", String(n)), node("span", "", label));
  return cell;
}

function directoryList(entries, scope, roster) {
  const list = node("div", "directory-list");
  for (const entry of entries) list.append(directoryRow(entry, scope, roster));
  return list;
}

function directoryRow(entry, scope, roster) {
  const row = node("div", "directory-row");
  const who = button("", "directory-row-main");
  who.append(node("span", avatarClass(entry) + " avatar directory-avatar", initials(entry.name)));
  const copy = node("div", "directory-row-copy");
  const title = node("div", "directory-row-title");
  title.append(node("strong", "", entry.name), node("span", "people-handle", "@" + entry.username));
  copy.append(title);
  if (entry.skills.length) copy.append(skillChips(entry.skills, 4));
  who.append(copy);
  who.addEventListener("click", () => setView("me", entry.person_id));
  row.append(who);

  const meta = node("div", "directory-row-meta");
  meta.append(scope ? directoryRoleControl(entry, scope, roster) : rolePill(entry.role));
  if (entry.overridden) meta.append(node("span", "override-badge", "Custom"));
  meta.append(node("span", "muted small", plural(activeCardCount(entry.person_id, scope || null), "active card")));
  meta.append(accountStatusPill(entry.status));
  row.append(meta);

  const actions = node("div", "directory-row-actions");
  if (scope && roster?.is_owner && entry.status === "pending") {
    const yes = button("Approve", "mini-action primary-action");
    const no = button("Reject", "mini-action");
    yes.addEventListener("click", () => decideJoin(boardById(scope), entry, true, yes));
    no.addEventListener("click", () => decideJoin(boardById(scope), entry, false, no));
    actions.append(yes, no);
  } else {
    const canEdit = scope
      ? (roster?.can_manage || entry.user_id === state.user?.id)
      : (state.user?.is_admin || entry.person_id === state.user?.person_id);
    if (canEdit) {
      const edit = button("Edit skills", "mini-action");
      edit.addEventListener("click", () => {
        if (scope) {
          openSkillEditor({kind:"board", id:Number(scope), name: boardById(scope)?.name || "this board"},
            entry, () => renderDirectoryBody());
        } else {
          openSkillEditor({kind:"global", personId:entry.person_id, name:entry.name},
            entry, () => renderDirectoryBody());
        }
      });
      actions.append(edit);
    }
    if (scope && roster?.can_manage && entry.role !== "owner") {
      const remove = button("Remove", "mini-action danger-action");
      remove.addEventListener("click", () => {
        if (!confirm(`Remove ${entry.name} from this board? Their cards here become unassigned.`)) return;
        action(remove, "#message", async () => {
          await api(`/api/v1/team-boards/${scope}/members/${entry.user_id}`, {method:"DELETE"});
          toastSuccess(`${entry.name} removed from the board.`);
          await loadTeams();
          renderTeam();
        });
      });
      actions.append(remove);
    }
  }
  row.append(actions);
  return row;
}

function directoryRoleControl(entry, scope, roster) {
  if (entry.role === "owner") return rolePill("owner");
  if (roster?.can_manage && entry.status === "active") {
    return roleSwitch(entry, {id:Number(scope), name: boardById(scope)?.name || "this board"},
      () => renderDirectoryBody(), "#message");
  }
  return rolePill(entry.role);
}

// --- Reusable Teams: create / edit a squad ---------------------------------
function openSquadForm(team) {
  state.squadEdit = team ? team.id : null;
  state.squadSelected = new Set((team?.members || []).map(member => String(member.user_id)));
  $("#squad-heading").textContent = team ? "Edit team." : "A new team.";
  $("#squad-name").value = team ? team.name : "";
  $("#squad-desc").value = team ? team.description : "";
  $("#squad-search").value = "";
  $("#squad-submit").textContent = team ? "Save team" : "Create team";
  notify("#squad-message");
  renderSquadMembers();
  showDialog($("#squad-dialog"), null);
  $("#squad-name").focus();
}

function renderSquadMembers() {
  const box = $("#squad-members");
  if (!box) return;
  const query = $("#squad-search").value.trim().toLowerCase();
  const people = state.workplace.filter(person => !query ||
    [person.name, person.username, ...(person.skills || [])].join(" ").toLowerCase().includes(query));
  box.replaceChildren();
  if (!people.length) {
    box.append(node("p", "muted small", "No one in the directory matches that filter."));
  }
  for (const person of people) {
    const row = node("label", "checklist-row");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = state.squadSelected.has(String(person.user_id));
    check.addEventListener("change", () => {
      if (check.checked) state.squadSelected.add(String(person.user_id));
      else state.squadSelected.delete(String(person.user_id));
      $("#squad-count").textContent = `${state.squadSelected.size} selected`;
    });
    row.append(check, avatarNode(person, person.name));
    const copy = node("span", "checklist-copy");
    copy.append(node("strong", "", person.name),
      node("span", "people-handle", "@" + (person.username || usernameFor(person))));
    if ((person.skills || []).length) copy.append(skillChips(person.skills, 3));
    row.append(copy);
    box.append(row);
  }
  $("#squad-count").textContent = `${state.squadSelected.size} selected`;
}

$("#squad-search").addEventListener("input", renderSquadMembers);
$("#squad-form").addEventListener("submit", async event => {
  event.preventDefault();
  const name = $("#squad-name").value.trim();
  if (!name) return;
  const submit = $("#squad-submit");
  submit.disabled = true;
  try {
    const payload = {
      name,
      description: $("#squad-desc").value.trim(),
      member_user_ids: [...state.squadSelected].map(Number),
    };
    if (state.squadEdit === null) {
      await api("/api/v1/teams", json("POST", payload));
    } else {
      await api(`/api/v1/teams/${state.squadEdit}`, json("PATCH", payload));
    }
    await loadSavedTeams();
    $("#squad-dialog").close();
    toastSuccess(state.squadEdit === null ? "Team created." : "Team updated.");
    state.squadEdit = null;
    renderTeam();
  } catch (error) {
    notify("#squad-message", error.message, true);
  } finally {
    submit.disabled = false;
  }
});

// --- Board invite drawer: team checklists, extra search, inline skills ------
async function openBoardInvite(board) {
  state.inviteBoard = board;
  state.inviteSelection = {users: new Set(), teams: new Set()};
  $("#board-invite-heading").textContent = `${board.name} · invites`;
  $("#invite-search").value = "";
  notify("#board-invite-message");
  showDialog($("#board-invite-dialog"), null);
  await renderBoardInvite();
}

async function renderBoardInvite() {
  const board = state.inviteBoard;
  if (!board) return;
  const teamsBox = $("#invite-teams");
  const membersBox = $("#invite-member-list");
  teamsBox.replaceChildren(node("p", "muted small", "Loading saved teams…"));
  membersBox.replaceChildren(node("p", "muted small", "Loading members…"));
  try {
    const [roster] = await Promise.all([loadBoardRoster(board.id), loadSavedTeams(), loadWorkplaceDirectory()]);
    const canManage = roster.can_add || roster.can_manage || state.user?.is_admin;
    teamsBox.closest(".invite-builder").hidden = !canManage;
    const activeIds = new Set(roster.members.filter(member => member.status === "active")
      .map(member => String(member.user_id)));
    const pendingIds = new Set(roster.members.filter(member => member.status === "pending")
      .map(member => String(member.user_id)));
    state.inviteContext = {roster, activeIds, pendingIds};

    teamsBox.replaceChildren();
    if (!state.savedTeams.length) {
      teamsBox.append(node("p", "muted small", "No saved Teams yet. Create one on the Teams tab, then invite the whole squad here."));
    }
    for (const team of state.savedTeams) {
      const group = node("div", "invite-team-group");
      const head = node("label", "invite-team-head");
      const check = document.createElement("input");
      check.type = "checkbox";
      const selectable = team.members.filter(member => !activeIds.has(String(member.user_id)));
      check.checked = selectable.length > 0 && selectable.every(member =>
        state.inviteSelection.users.has(String(member.user_id)));
      check.disabled = !selectable.length;
      check.addEventListener("change", () => {
        for (const member of selectable) {
          if (check.checked) state.inviteSelection.users.add(String(member.user_id));
          else state.inviteSelection.users.delete(String(member.user_id));
        }
        renderBoardInvite();
      });
      head.append(check, node("strong", "", team.name),
        node("span", "muted small", `${team.member_count} ${team.member_count === 1 ? "person" : "people"}`));
      group.append(head);
      for (const member of team.members) {
        const row = node("label", "checklist-row invite-member-check");
        const memberCheck = document.createElement("input");
        memberCheck.type = "checkbox";
        memberCheck.disabled = activeIds.has(String(member.user_id)) || pendingIds.has(String(member.user_id));
        memberCheck.checked = activeIds.has(String(member.user_id)) ||
          state.inviteSelection.users.has(String(member.user_id));
        memberCheck.addEventListener("change", () => {
          if (memberCheck.checked) state.inviteSelection.users.add(String(member.user_id));
          else state.inviteSelection.users.delete(String(member.user_id));
          renderBoardInvite();
        });
        row.append(memberCheck, avatarNode(member, member.name));
        const copy = node("span", "checklist-copy");
        copy.append(node("strong", "", member.name),
          node("span", "people-handle", "@" + member.username));
        if (activeIds.has(String(member.user_id)))
          copy.append(node("span", "account-pill is-active", "Member"));
        else if (pendingIds.has(String(member.user_id)))
          copy.append(node("span", "account-pill is-invited", "Invited"));
        row.append(copy);
        group.append(row);
      }
      teamsBox.append(group);
    }
    renderInviteSearchResults();
    updateInviteSummary();

    membersBox.replaceChildren();
    const active = roster.members.filter(member => member.status === "active");
    $("#invite-member-count").textContent = plural(active.length, "person", "people");
    for (const member of active) membersBox.append(inviteMemberRow(board, member, roster));
    if (!active.length) membersBox.append(node("p", "muted small", "No active members yet."));
  } catch (error) {
    notify("#board-invite-message", error.message, true);
    teamsBox.replaceChildren(node("p", "muted small", error.message));
    membersBox.replaceChildren();
  }
}

function renderInviteSearchResults() {
  const box = $("#invite-search-results");
  if (!box || !state.inviteContext) return;
  const query = $("#invite-search").value.trim().toLowerCase();
  const {activeIds, pendingIds} = state.inviteContext;
  const results = state.workplace.filter(person => !activeIds.has(String(person.user_id)) && !pendingIds.has(String(person.user_id)))
    .filter(person => !query || [person.name, person.username, ...(person.skills || [])]
      .join(" ").toLowerCase().includes(query)).slice(0, 8);
  box.replaceChildren();
  if (!query) {
    box.append(node("p", "muted small", "Start typing to add someone outside the saved teams."));
    return;
  }
  if (!results.length) {
    box.append(node("p", "muted small", "No matching person. They can join with the board code or create an account first."));
    return;
  }
  for (const person of results) {
    const row = node("label", "checklist-row");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = state.inviteSelection.users.has(String(person.user_id));
    check.addEventListener("change", () => {
      if (check.checked) state.inviteSelection.users.add(String(person.user_id));
      else state.inviteSelection.users.delete(String(person.user_id));
      updateInviteSummary();
    });
    row.append(check, avatarNode(person, person.name));
    const copy = node("span", "checklist-copy");
    copy.append(node("strong", "", person.name),
      node("span", "people-handle", "@" + (person.username || usernameFor(person))));
    if ((person.skills || []).length) copy.append(skillChips(person.skills, 3));
    row.append(copy);
    box.append(row);
  }
}

function updateInviteSummary() {
  const {activeIds} = state.inviteContext || {activeIds: new Set()};
  const count = [...state.inviteSelection.users].filter(id => !activeIds.has(id)).length;
  $("#invite-summary").textContent = count
    ? `${count} ${count === 1 ? "person" : "people"} selected`
    : "No one selected yet.";
}

$("#invite-search").addEventListener("input", renderInviteSearchResults);
$("#invite-send").addEventListener("click", async () => {
  const board = state.inviteBoard;
  if (!board) return;
  const {activeIds} = state.inviteContext || {activeIds: new Set()};
  const user_ids = [...state.inviteSelection.users].filter(id => !activeIds.has(id)).map(Number);
  if (!user_ids.length) {
    notify("#board-invite-message", "Select at least one person to invite.", true);
    return;
  }
  const team_ids = state.savedTeams.filter(team => team.members.length &&
    team.members.every(member => state.inviteSelection.users.has(String(member.user_id))))
    .map(team => team.id);
  const send = $("#invite-send");
  send.disabled = true;
  try {
    const result = await api(`/api/v1/team-boards/${board.id}/invites`,
      json("POST", {team_ids, user_ids}));
    notify("#board-invite-message", result.count
      ? `${result.count} invitation${result.count === 1 ? "" : "s"} sent. They will accept from the notification bell.`
      : "Everyone selected is already a member or already invited.");
    state.inviteSelection.users.clear();
    await Promise.all([loadTeams(), loadNotifications()]);
    renderBoardInvite();
  } catch (error) {
    notify("#board-invite-message", error.message, true);
  } finally {
    send.disabled = false;
  }
});

function inviteMemberRow(board, member, roster) {
  const row = node("div", "roster-row invite-member-row");
  row.append(avatarNode({avatar_color: member.avatar_color}, member.name));
  const who = node("div", "roster-who");
  who.append(node("strong", "", member.name), node("span", "people-handle", "@" + member.username));
  const meta = node("div", "roster-meta");
  if (member.overridden) meta.append(node("span", "override-badge", "Custom for board"));
  if (member.skills.length) meta.append(skillChips(member.skills, 4));
  who.append(meta);
  row.append(who);

  const actions = node("div", "roster-actions");
  if (member.role === "owner" || member.is_owner) actions.append(rolePill("owner"));
  else if (roster.can_manage) actions.append(roleSwitch(member, board, renderBoardInvite, "#board-invite-message"));
  else actions.append(rolePill(member.role));
  if (roster.can_manage || member.user_id === state.user?.id) {
    const customize = button("✎ Customize skills", "mini-action");
    customize.addEventListener("click", () => toggleInlineSkills(row, board, member));
    actions.append(customize);
  }
  if (roster.is_owner && member.role !== "owner" && !member.is_owner) {
    const remove = button("Remove", "mini-action danger-action");
    remove.addEventListener("click", () => {
      if (!confirm(`Remove ${member.name} from “${board.name}”? Their cards on this board become unassigned.`)) return;
      action(remove, "#board-invite-message", async () => {
        await api(`/api/v1/team-boards/${board.id}/members/${member.user_id}`, {method: "DELETE"});
        await Promise.all([loadTeams(), loadNotifications()]);
        renderBoardInvite();
        renderTeam();
      });
    });
    actions.append(remove);
  }
  row.append(actions);
  return row;
}

function toggleInlineSkills(row, board, member) {
  const existing = row.querySelector(".inline-skills");
  if (existing) { existing.remove(); return; }
  const form = node("form", "inline-skills");
  const skills = document.createElement("input");
  skills.value = (member.skills || []).join(", ");
  skills.placeholder = "Python, FastAPI, testing";
  skills.maxLength = 2000;
  skills.setAttribute("aria-label", `Skills for ${member.name} on this board`);
  const note = document.createElement("input");
  note.value = member.responsibility || "";
  note.placeholder = "What they do on this board";
  note.maxLength = 2000;
  note.setAttribute("aria-label", `Responsibility for ${member.name} on this board`);
  const save = button("Save", "button-primary");
  save.type = "submit";
  const reset = button("Reset to default", "button-quiet");
  reset.type = "button";
  reset.hidden = !member.overridden;
  const cancel = button("Cancel", "button-quiet");
  cancel.type = "button";
  const actions = node("div", "form-actions");
  actions.append(reset, cancel, save);
  const message = node("p", "feedback");
  message.setAttribute("role", "status");
  form.append(node("span", "field-label", `Custom skills for ${board.name}`), skills, note, actions, message);
  cancel.addEventListener("click", () => form.remove());
  reset.addEventListener("click", async () => {
    reset.disabled = true;
    try {
      await api(`/api/v1/team-boards/${board.id}/members/${member.user_id}/skills`, {method: "DELETE"});
      form.remove();
      await renderBoardInvite();
    } catch (error) { message.textContent = error.message; reset.disabled = false; }
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    save.disabled = true;
    try {
      await api(`/api/v1/team-boards/${board.id}/members/${member.user_id}/skills`,
        json("PUT", {
          skills: skills.value.split(",").map(value => value.trim()).filter(Boolean).slice(0, 30),
          responsibility: note.value.trim(),
        }));
      form.remove();
      await renderBoardInvite();
    } catch (error) {
      message.textContent = error.message;
      save.disabled = false;
    }
  });
  row.after(form);
  skills.focus();
}

// --- Notification bell ------------------------------------------------------
function openNotifications() {
  notify("#notify-message");
  showDialog($("#notify-dialog"), null);
  renderNotifications().catch(error => notify("#notify-message", error.message, true));
}

async function renderNotifications() {
  const list = $("#notify-list");
  list.replaceChildren(node("p", "muted small", "Loading notifications…"));
  await loadNotifications();
  list.replaceChildren();
  const items = state.notifications.items || [];
  if (!items.length) {
    list.append(node("p", "state-empty", "You are all caught up."));
    return;
  }
  for (const item of items) list.append(notificationRow(item));
}

function notificationRow(item) {
  const row = node("div", "notify-item notify-" + item.kind);
  const copy = node("div", "notify-copy");
  if (item.kind === "board_invite") {
    copy.append(node("strong", "", `${item.inviter_name} invited you to ${item.board_name}`));
    copy.append(node("p", "muted small", item.team_name
      ? `Sent with the ${item.team_name} team. Accept to join the board and directory.`
      : "Accept to join the board and appear in the workplace directory."));
    row.append(copy);
    const actions = node("div", "notify-actions");
    const accept = button("Accept", "mini-action primary-action");
    const decline = button("Decline", "mini-action");
    const decide = async (control, verb) => {
      control.disabled = true;
      try {
        const result = await api(`/api/v1/invites/${item.invite_id}/${verb}`, json("POST", {}));
        toastSuccess(result.status === "accepted"
          ? `You joined ${item.board_name}.`
          : `Invitation to ${item.board_name} declined.`);
        await Promise.all([loadTeams(), loadWorkplaceDirectory(), loadSavedTeams(), loadNotifications()]);
        renderNotifications();
        if (!$("#view-team").hidden) renderTeam();
      } catch (error) {
        control.disabled = false;
        notify("#notify-message", error.message, true);
      }
    };
    accept.addEventListener("click", () => decide(accept, "accept"));
    decline.addEventListener("click", () => decide(decline, "decline"));
    actions.append(accept, decline);
    row.append(actions);
    return row;
  }
  if (item.kind === "join_requests") {
    copy.append(node("strong", "", `${plural(item.count, "join request")} on ${item.board_name}`));
    copy.append(node("p", "muted small", "Open the board roster to approve or reject."));
    const review = button("Review", "mini-action");
    review.addEventListener("click", () => {
      $("#notify-dialog").close();
      const board = boardById(item.board_id);
      if (board) showMembers(board);
    });
    row.append(copy, review);
    return row;
  }
  if (item.kind === "card_comments") {
    copy.append(node("strong", "", `${plural(item.count, "new comment")} on ${item.card_title}`));
    const open = button("Open card", "mini-action");
    open.addEventListener("click", () => {
      $("#notify-dialog").close();
      openCard(item.card_id, $("#notify-open")).catch(error => toastError(error.message));
    });
    row.append(copy, open);
    return row;
  }
  if (item.kind === "previews") {
    copy.append(node("strong", "", `${plural(item.count, "AI preview")} waiting for review`));
    copy.append(node("p", "muted small", "Open Plan with AI to approve or discard them."));
    const open = button("Open Plan with AI", "mini-action");
    open.addEventListener("click", () => { $("#notify-dialog").close(); $("#assistant-open").click(); });
    row.append(copy, open);
    return row;
  }
  copy.append(node("strong", "", item.text || item.kind.replaceAll("_", " ")));
  row.append(copy);
  return row;
}

$("#notify-open").addEventListener("click", openNotifications);

// --- Team board dialogs: create, join, members, join code ------------------
function teamDialogMode(mode) {
  $("#team-choose").hidden = mode !== "choose";
  $("#team-form").hidden = mode !== "form";
  $("#team-join-form").hidden = mode !== "join";
  $("#team-members").hidden = mode !== "members";
}
function openTeamChoose() {
  teamDialogMode("choose");
  notify("#teams-message");
  showDialog($("#teams-dialog"), null);
  $("#choose-create").focus();
}
function openTeamForm(board) {
  state.teamEdit = board ? board.id : null;
  $("#team-form-heading").textContent = board ? "Edit board" : "Create a board";
  $("#team-form-submit").textContent = board ? "Save board" : "Create board";
  $("#cancel-team-edit").hidden = false;
  $("#cancel-team-edit").textContent = board ? "Cancel edit" : "Back";
  $("#team-name").value = board ? board.name : "";
  $("#team-desc").value = board ? board.description : "";
  teamDialogMode("form");
  notify("#teams-message");
  showDialog($("#teams-dialog"), null);
  $("#team-name").focus();
}
function openTeamJoin() {
  $("#join-code-input").value = "";
  teamDialogMode("join");
  notify("#teams-message");
  showDialog($("#teams-dialog"), null);
  $("#join-code-input").focus();
}
async function showMembers(board) {
  teamDialogMode("members");
  const box = $("#team-members");
  box.hidden = false;
  box.replaceChildren(node("p", "muted", "Loading members…"));
  showDialog($("#teams-dialog"), null);
  try {
    const roster = await loadBoardRoster(board.id);
    box.replaceChildren();
    const head = node("div", "dash-block-head");
    head.append(node("h3", "", `${board.name} · members`));
    const actions = node("div", "member-head-actions");
    if (roster.is_owner) {
      const code = button("Join code", "button-quiet");
      code.addEventListener("click", () => showJoinCode(board));
      actions.append(code);
    }
    const back = button("Back", "button-quiet");
    back.addEventListener("click", () => { $("#teams-dialog").close(); renderTeam(); });
    actions.append(back);
    head.append(actions);
    box.append(head);
    const refresh = () => { showMembers(board); renderTeam().catch(() => {}); };
    box.append(peopleSearchPanel(board, refresh, "#teams-message"));
    box.append(memberRosterSection(board, roster, refresh));
  } catch (error) {
    box.replaceChildren();
    notify("#teams-message", error.message, true);
  }
}
async function decideJoin(board, member, approve, control) {
  control.disabled = true;
  const target = $("#teams-dialog").open ? "#teams-message" : "#message";
  try {
    const verb = approve ? "approve" : "reject";
    await api(`/api/v1/team-boards/${board.id}/requests/${member.user_id}/${verb}`, json("POST", {}));
    notify(target, `${member.name} ${approve ? "approved" : "rejected"}.`);
    await loadTeams();
    if ($("#teams-dialog").open) showMembers(board);
    renderTeam().catch(() => {});
  } catch (error) {
    control.disabled = false;
    notify(target, error.message, true);
  }
}
async function refreshTeams() {
  try { await loadTeams(); } catch (error) { notify("#teams-message", error.message, true); }
}
$("#choose-create").addEventListener("click", () => openTeamForm(null));
$("#choose-join").addEventListener("click", openTeamJoin);
$("#cancel-team-edit").addEventListener("click", openTeamChoose);
$("#cancel-team-join").addEventListener("click", openTeamChoose);
$("#team-join-form").addEventListener("submit", async event => {
  event.preventDefault();
  const code = $("#join-code-input").value.trim();
  if (!code) return;
  const submit = event.target.querySelector("[type=submit]");
  submit.disabled = true;
  try {
    const result = await api("/api/v1/team-boards/join", json("POST", {code}));
    $("#teams-dialog").close();
    await Promise.all([loadTeams(), loadSavedTeams(), loadWorkplaceDirectory(), loadNotifications(), loadBoardSwitcher()]);
    renderTeam();
    notify("#message", result.message);
  } catch (error) { notify("#teams-message", error.message, true); }
  finally { submit.disabled = false; }
});
$("#team-form").addEventListener("submit", async event => {
  event.preventDefault();
  const name = $("#team-name").value.trim();
  const description = $("#team-desc").value.trim();
  if (!name) return;
  const submit = $("#team-form-submit");
  submit.disabled = true;
  try {
    if (state.teamEdit === null) {
      const created = await api("/api/v1/team-boards", json("POST", {name, description}));
      state.teamEdit = null; $("#team-form").reset(); $("#cancel-team-edit").hidden = true;
      $("#team-form-heading").textContent = "Create a board";
      await loadTeams();
      await loadBoardSwitcher();
      $("#teams-dialog").close();
      renderTeam();
      presentJoinCode(created.board, created.join_code, created.join_code_note);
    } else {
      await api(`/api/v1/team-boards/${state.teamEdit}`, json("PATCH", {name, description}));
      state.teamEdit = null; $("#team-form").reset(); $("#cancel-team-edit").hidden = true;
      $("#team-form-heading").textContent = "Create a board";
      await loadTeams();
      await loadBoardSwitcher();
      $("#teams-dialog").close();
      renderTeam();
      toastSuccess("Board updated.");
    }
  } catch (error) { notify("#teams-message", error.message, true); }
  finally { submit.disabled = false; }
});

function presentJoinCode(board, code, note) {
  $("#join-code-value").value = code;
  $("#join-code-note").textContent = `Shown once for “${board.name}”. ${note || "Copy it now."}`;
  notify("#join-code-message");
  showDialog($("#join-code-dialog"), null);
}
async function showJoinCode(board) {
  if (!board.is_owner) {
    notify("#teams-message", "Only the board owner can rotate the join code.", true);
    return;
  }
  if (!confirm(`Generate a new join code for “${board.name}”? The old code stops working immediately.`)) return;
  try {
    const result = await api(`/api/v1/team-boards/${board.id}/join-code/rotate`, json("POST", {}));
    presentJoinCode(board, result.join_code, result.join_code_note);
  } catch (error) { notify("#teams-message", error.message, true); }
}
$("#join-code-copy").addEventListener("click", async () => {
  const value = $("#join-code-value").value;
  try {
    await navigator.clipboard.writeText(value);
    notify("#join-code-message", "Copied to the clipboard.");
  } catch (error) {
    $("#join-code-value").select();
    notify("#join-code-message", "Select the code and copy it manually.", true);
  }
});

