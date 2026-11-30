"use strict";
const $ = selector => document.querySelector(selector);
const STAGES = ["Spec", "Ready", "Building", "Checks", "Validation", "Done"];
const MOVES = {Spec:["Ready"], Ready:["Building"], Building:["Checks"], Checks:["Validation","Building"], Validation:["Done","Building"], Done:[]};
let dragCard = null; // {id, stage} of the card currently being dragged; read by column dragover to decide a legal highlight.
const state = {projects:[], chatProjectId:null, projectEdit:null, deletion:null, cards:[], people:[], peopleReady:false, selected:null, opener:null, detailsVersion:0, loadVersion:0, history:[], chatBusy:false, personEdit:null, chatId:crypto.randomUUID(), proposal:null, lastCreated:[], threadId:null, threadVersion:0, threadBusy:false, selectedPRD:null, briefEdit:null, briefs:[], briefSource:"Pasted brief", authEpoch:0, user:null, authMode:"login", inviteToken:null, useKnowledge:false, useAgent:false, knowledgeDocs:[], knowledgePending:[], knowledgeBusy:false, teams:[], teamEdit:null};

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
  for (const b of document.querySelectorAll("[data-dir]")) b.setAttribute("aria-pressed", b.dataset.dir === dir ? "true" : "false");
  try { localStorage.setItem("zm-dir", dir); } catch (e) {}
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
  if (dialog.id === "details") { state.detailsVersion++; state.selected = null; }
  if (dialog.id === "thread-dialog") {state.threadId=null; state.threadVersion++;}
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
function personById(id) { return state.people.find(p => p.id === id) || null; }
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
    notify("#message", `Moved card #${id} to ${updated.stage}.`);
  } catch (error) {
    notify("#message", error.message, true);
  }
}
async function loadBoard() {
  const version = ++state.loadVersion;
  const cards = await api("/api/v1/cards");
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
  renderPeople(); renderPersonFilter(); renderBoard(); renderAccountProfile();
  const selected = state.cards.find(c => c.id === state.selected);
  if (selected) renderAssignee(selected);
}
function renderAccountProfile() {
  const box = $("#account-profile"); if (!box) return;
  const self = selfPerson();
  box.replaceChildren();
  if (!self || !state.user) return;
  const head = node("div","profile-head");
  const id = node("div","profile-id");
  id.append(node("h3","",self.name),
    node("p","muted small",`@${state.user.username}${state.user.is_admin ? " · Workspace owner" : " · Teammate"}`));
  head.append(node("span",avatarClass(self)+" avatar-lg",initials(self.name)), id);
  box.append(head);
  if (self.responsibility) box.append(node("p","muted small",self.responsibility));
  if (self.skills.length) {
    const chips = node("div","skill-chips");
    for (const s of self.skills) chips.append(node("span","skill-chip",s));
    box.append(chips);
  }
  const mine = state.cards.filter(c => c.assignee && String(c.assignee.identifier) === String(self.id));
  if (mine.length) {
    const counts = {};
    for (const c of mine) counts[c.stage] = (counts[c.stage] || 0) + 1;
    box.append(node("p","muted small","On the board: " + STAGES.filter(s => counts[s]).map(s => `${counts[s]} in ${s}`).join(" · ")));
  } else box.append(node("p","muted small","No cards assigned to you yet."));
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
  box.append(node("p","muted small","Generated avatars only: initials plus one palette colour. The board never stores photo uploads."));
}
async function saveAvatarColor(color) {
  const self = selfPerson(); if (!self) return;
  try {
    const updated = await api(`/api/v1/people/${self.id}`, json("PUT",
      {name:self.name, skills:self.skills, responsibility:self.responsibility, avatar_color:color}));
    state.people = state.people.map(p => p.id === updated.id ? updated : p);
    renderAccountProfile(); renderPeople(); renderBoard();
    notify("#account-message", color ? `Avatar colour set to ${color}.` : "Avatar colour reset to default.");
  } catch (e) { notify("#account-message", e.message, true); }
}
function renderPersonFilter() {
  const select = $("#person-filter"); const value = select.value;
  select.replaceChildren(new Option("Everyone", ""), new Option("Unassigned", "unassigned"));
  for (const p of state.people) select.add(new Option(p.name, String(p.id)));
  if ([...select.options].some(o => o.value === value)) select.value = value;
  $("#people-count").textContent = state.people.length;
}
function renderBoard() {
  const board = $("#board"); board.replaceChildren();
  const filter = $("#person-filter").value;
  const projectFilter=$("#project-filter").value;
  const visible = state.cards.filter(c => (!filter || (filter === "unassigned" ? !c.assignee : String(c.assignee?.identifier) === filter)) && (!projectFilter || (projectFilter==="__none__" ? !c.project_id : c.project_id===projectFilter)));
  $("#board-total").textContent = `${visible.length}${filter || projectFilter ? ` of ${state.cards.length}` : ""} ${state.cards.length === 1 ? "card" : "cards"}`;
  for (const stage of STAGES) {
    const column = node("section", "board-column"); column.dataset.stage = stage;
    const matches = visible.filter(c => c.stage === stage);
    const heading = node("div", "column-header");
    const dot = node("span", "stage-dot"); dot.setAttribute("aria-hidden","true");
    heading.append(dot, node("h3", "", stage), node("span", "column-count", matches.length));
    const add = button("+", "column-add"); add.setAttribute("aria-label", `Add a card`); add.title = "Add a card (new cards start in Spec)";
    add.addEventListener("click", () => openCreate(add)); heading.append(add);
    column.append(heading);
    if (!matches.length) column.append(node("p", "column-empty", "No cards"));
    column.addEventListener("dragover", event => {
      if (!dragCard || dragCard.stage === stage || !MOVES[dragCard.stage].includes(stage)) return;
      event.preventDefault(); event.dataTransfer.dropEffect = "move"; column.classList.add("drop-target");
    });
    column.addEventListener("dragleave", event => { if (!column.contains(event.relatedTarget)) column.classList.remove("drop-target"); });
    column.addEventListener("drop", event => {
      event.preventDefault(); column.classList.remove("drop-target");
      const id = Number(event.dataTransfer.getData("text/plain"));
      if (!id || !dragCard || dragCard.stage === stage || !MOVES[dragCard.stage].includes(stage)) return;
      moveCardStage(id, stage);
    });
    for (const card of matches) {
      const article = node("article", "board-card"); article.dataset.cardId = card.id;
      article.tabIndex = 0; article.setAttribute("aria-label", `Open card ${card.id}: ${card.title}. Drag to the next or previous stage to move it.`);
      const open = () => openCard(card.id, article).catch(e => notify("#message",e.message,true));
      article.addEventListener("click", event => {if (!event.target.closest("button,input,textarea,form,select")) open();});
      article.addEventListener("keydown", event => {if (event.target === article && ["Enter"," "].includes(event.key)) {event.preventDefault(); open();}});
      article.draggable = true;
      article.addEventListener("dragstart", event => { dragCard = {id:card.id, stage:card.stage}; event.dataTransfer.setData("text/plain", String(card.id)); event.dataTransfer.effectAllowed = "move"; article.classList.add("dragging"); });
      article.addEventListener("dragend", () => { dragCard = null; article.classList.remove("dragging"); document.querySelectorAll(".board-column.drop-target").forEach(c => c.classList.remove("drop-target")); });
      const title = button(card.title,"editable card-title"); title.setAttribute("aria-label",`Edit title: ${card.title}`);
      title.addEventListener("click", () => editField(title, card, "title", false));
      const label=projectBadge(card.project_id,true);label.addEventListener("click",async()=>{try{await openCard(card.id,label);$("#card-project").focus();}catch(e){notify("#message",e.message,true);}});
      article.append(label,title);
      const bottom = node("div","card-bottom");
      const assign = button("", "member-chip"); const name = assigneeName(card);
      const aPerson = card.assignee ? personById(card.assignee.identifier) : null;
      assign.setAttribute("aria-label",`Assign ${card.title}. Current: ${name}`);
      assign.title = name;
      assign.append(node("span", aPerson ? avatarClass(aPerson) : (card.assignee ? "avatar" : "avatar avatar-none"), card.assignee ? initials(name) : ""));
      assign.addEventListener("click", async () => {
        try {await openCard(card.id,assign); $("#assignee-select").focus();} catch(e) {notify("#message",e.message,true);}
      });
      const discussion = button("", "comment-trigger");
      discussion.dataset.commentCount = card.id;
      setCommentLabel(discussion, card);
      discussion.addEventListener("click", () => openThread(card.id,discussion).catch(e=>notify("#message",e.message,true)));
      bottom.append(assign,discussion); article.append(bottom);
      column.append(article);
    }
    board.append(column);
  }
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
      if (state.selected === card.id && $("#details").open) renderFields(updated);
      notify(state.selected === card.id ? "#detail-message" : "#message","Saved.");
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
    ["title","Title",false,"Add a title"],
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
  if(card.depends_on?.length){
    const block=node("div","card-dependencies");block.append(node("span","field-label","Prerequisites · finish before Building"));
    for(const id of card.depends_on){
      const dependency=state.cards.find(c=>c.id===id);const control=button(`#${id} ${dependency?.title || "Prerequisite"} · ${dependency?.stage || "Unavailable"}`,"dependency-link");
      control.addEventListener("click",()=>openCard(id,control).catch(e=>notify("#detail-message",e.message,true)));block.append(control);
    }
    if(card.source_prd_id)block.append(node("p","muted small",`From project brief · revision ${card.source_prd_revision}`));
    fields.append(block);
  }
  if(card.source_passages?.length){
    const block=node("div","card-dependencies");block.append(node("span","field-label","From the brief · source passages"));
    for(const passage of card.source_passages)block.append(node("p","passage-quote",`${passage.id} · “${passage.quote}”`));
    fields.append(block);
  }
}
function renderStage(card) {
  const select = $("#stage-select"); select.replaceChildren(new Option(card.stage,card.stage));
  for (const stage of MOVES[card.stage] || []) select.add(new Option(`Move to ${stage}`,stage));
  select.value = card.stage; select.disabled = !(MOVES[card.stage] || []).length;
  $("#stage-hint").textContent = select.disabled ? "Done is final in this workflow." : "Stage and assignment changes save immediately. Only allowed next stages are shown.";
}
function renderAssignee(card) {
  const select = $("#assignee-select"); select.replaceChildren(new Option("Unassigned",""));
  for (const p of state.people) select.add(new Option(p.name,String(p.id)));
  if (card.assignee) {
    const value = String(card.assignee.identifier);
    if (![...select.options].some(o => o.value === value)) select.add(new Option(assigneeName(card),value));
    select.value = value;
  }
  select.disabled = !state.peopleReady;
  if (!state.peopleReady) select.title = "Install the team API to enable assignment.";
}
async function openCard(id,opener) {
  if ($("#board .inline-editor")) throw new Error("Save or cancel the field edit before opening a card.");
  const version = ++state.detailsVersion;
  const card = await api(`/api/v1/cards/${id}`);
  if (version !== state.detailsVersion) return;
  state.selected = id; notify("#detail-message");
  $("#card-reference").textContent = `Card #${id}`;
  renderFields(card); renderStage(card); renderAssignee(card);$("#card-project").value=card.project_id || "";
  showDialog($("#details"),opener);
}
$("#stage-select").addEventListener("change",async event => {
  const select = event.target; const id = state.selected; const stage = select.value;
  await action(select,"#detail-message",async () => {
    const updated = await api(`/api/v1/cards/${id}/stage`,json("PATCH",{stage}));
    if (updated.stage !== stage) throw new Error("The server did not confirm this stage change.");
    state.loadVersion++; upsert(updated);
    if (state.selected === id) notify("#detail-message",`Moved to ${updated.stage}.`);
  });
  if (state.selected === id) renderStage(state.cards.find(c => c.id === id));
});
$("#assignee-select").addEventListener("change",async event => {
  const select = event.target; const id = state.selected; const personId = select.value ? Number(select.value) : null;
  await action(select,"#detail-message",async () => {
    const updated = await api(`/api/v1/cards/${id}/assignee`,json("PATCH",{person_id:personId}));
    state.loadVersion++; upsert(updated);
    if (state.selected === id) notify("#detail-message","Assignment saved.");
  });
  if (state.selected === id) renderAssignee(state.cards.find(c => c.id === id));
});
function openCreate(opener) {$("#create-project").value=state.projects.some(p=>p.id===$("#project-filter").value) ? $("#project-filter").value : "";notify($("#card-form .feedback")); showDialog($("#create-dialog"),opener);}
$("#new-card").addEventListener("click",event => openCreate(event.currentTarget));
$("#card-form").addEventListener("submit",event => {
  event.preventDefault(); const form = event.currentTarget;
  action(form.querySelector("[type=submit]"),form.querySelector(".feedback"),async () => {
    const fields = new FormData(form);
    const created = await api("/api/v1/cards",json("POST",{title:fields.get("title"),goal:fields.get("goal"),project_id:fields.get("project_id") || null}));
    state.loadVersion++; upsert(created); form.reset(); $("#person-filter").value=""; renderBoard();
    closeDialog($("#create-dialog")); await openCard(created.id,$("#new-card"));
  });
});
$("#person-filter").addEventListener("change",renderBoard);
$("#refresh").addEventListener("click",event => action(event.currentTarget,"#message",async () => {
  if ($("#board .inline-editor")) throw new Error("Save or cancel the field edit before refreshing.");
  await loadBoard();
}));
function renderPeople() {
  const list = $("#people-list"); list.replaceChildren();
  if (!state.people.length) list.append(node("p","muted","No people yet. Add your first teammate below."));
  for (const p of state.people) {
    const row = node("div","person-row"); const copy = node("div","person-copy");
    copy.append(node("strong","",p.name),node("p","",p.skills.join(" · ") || "No skills listed"));
    if (p.responsibility) copy.append(node("p","",p.responsibility));
    const edit = button("Edit"); edit.setAttribute("aria-label",`Edit ${p.name}`);
    edit.addEventListener("click",() => {
      $("#person-form").hidden=false; state.personEdit=p.id; $("#person-name").value=p.name; $("#person-skills").value=p.skills.join(", "); $("#person-role").value=p.responsibility;
      $("#person-form-heading").textContent="Edit person"; $("#person-form [type=submit]").textContent="Save person"; $("#cancel-person-edit").hidden=false; $("#person-name").focus();
    });
    const controls=node("div","person-actions");
    if (state.user?.is_admin || state.user?.person_id===p.id) controls.append(edit);
    if (p.has_login) copy.append(node("span","login-label","Account connected"));
    else if (state.user?.is_admin) {
      const invite=button("Invite"); invite.setAttribute("aria-label",`Invite ${p.name}`);
      invite.addEventListener("click",()=>action(invite,"#team-message",async()=>{
        const result=await api("/api/v1/auth/invitations",json("POST",{person_id:p.id}));
        const url=new URL(location.href);url.search="";url.hash="invite="+result.token;
        $("#invite-url").value=url.href;notify("#invite-message");showDialog($("#invite-dialog"),invite);
      }));controls.append(invite);
    }
    row.append(avatarNode(p, p.name),copy,controls); list.append(row);
  }
}
function resetPersonForm() {
  $("#person-form").reset(); $("#person-form").hidden=!state.user?.is_admin; state.personEdit=null; $("#person-form-heading").textContent="Add a person"; $("#person-form [type=submit]").textContent="Add person"; $("#cancel-person-edit").hidden=true;
}
$("#cancel-person-edit").addEventListener("click",resetPersonForm);
$("#team-open").addEventListener("click",event => {
  showDialog($("#team-dialog"),event.currentTarget);
  loadPeople().catch(e => notify("#team-message",`People API unavailable. Install app/team.py and its router first. ${e.message}`,true));
});
$("#person-form").addEventListener("submit",event => {
  event.preventDefault(); const form = event.currentTarget;
  action(form.querySelector("[type=submit]"),"#team-message",async () => {
    const fields = new FormData(form);
    const body = {name:fields.get("name"),skills:fields.get("skills").split(",").map(s=>s.trim()).filter(Boolean),responsibility:fields.get("responsibility")};
    await api(state.personEdit ? `/api/v1/people/${state.personEdit}` : "/api/v1/people",json(state.personEdit ? "PUT" : "POST",body));
    resetPersonForm(); await loadPeople(); notify("#team-message","Person saved.");
  });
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
    const avatar=node("span",avatarClass(personById(item.author_id)),initials(item.author));
    const copy=node("div","thread-copy");
    const header=node("div","thread-message-header");header.append(node("strong","",item.author));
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
async function openThread(id,opener) {
  const version=++state.threadVersion;const card=state.cards.find(c=>c.id===id) || await api(`/api/v1/cards/${id}`);
  if (version!==state.threadVersion)return;
  state.threadId=id;$("#thread-reference").textContent=`Discussion · Card #${id}`;
  $("#thread-title").textContent=card.title;$("#thread-text").value="";
  const me=selfPerson();
  $("#composer-avatar").textContent=initials(state.user.name);if(me)$("#composer-avatar").className=avatarClass(me);$("#composer-name").textContent=state.user.name;
  $("#thread-messages").dataset.signature="";$("#thread-messages").textContent="Loading replies…";
  notify("#thread-status");showDialog($("#thread-dialog"),opener);
  try {await refreshThread(true);} catch(e){notify("#thread-status",e.message,true);}
}
$("#open-discussion").addEventListener("click",event=>{
  if(state.selected!==null)openThread(state.selected,event.currentTarget).catch(e=>notify("#detail-message",e.message,true));
});
$("#thread-form").addEventListener("submit",event=>{
  event.preventDefault();const id=state.threadId;const version=state.threadVersion;
  action(event.currentTarget.querySelector("[type=submit]"),"#thread-status",async()=>{
    await postReply(id,$("#thread-text").value);
    if(state.threadId!==id || version!==state.threadVersion)return;
    $("#thread-text").value="";await refreshThread(true);notify("#thread-status","Reply posted.");
  });
});
setInterval(async()=>{
  if (!$("#thread-dialog").open || state.threadBusy)return;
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
  if (!state.history.length) {
    const welcome=node("div","chat-welcome");welcome.append(node("span","sparkle","✧"),node("h3","","From an idea to a real plan."),node("p","","Talk it through, preview the cards, then approve creation and assignments separately."));history.append(welcome);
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
  $("#proposal-panel").querySelectorAll("button").forEach(b=>{b.disabled=busy;});
}
async function chatAction(work) {
  if(state.chatBusy)return;
  setChatBusy(true);notify("#chat-message");
  try {await work();}catch(e){notify("#chat-message",e.message,true);}
  finally{setChatBusy(false);renderBriefSelection();}
}
function cardName(id){return state.cards.find(c=>c.id===id)?.title || `Card #${id}`;}
function renderProposal() {
  const panel=$("#proposal-panel");panel.replaceChildren();panel.hidden=!state.proposal;
  if(!state.proposal)return;
  const p=state.proposal;
  const eyebrow = p.kind==="cards" ? "1 · Review cards before creating"
                 : p.kind==="actions" ? "Review these changes before applying"
                 : "2 · Review assignments before applying";
  panel.append(node("p","eyebrow",eyebrow));
  if(p.data.prd)panel.append(node("p","proposal-source",`From ${p.data.prd.title} · revision ${p.data.prd.revision}`));
  if(p.kind==="cards")panel.append(projectBadge(p.data.project_id));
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
    for(const card of p.data.cards) {
      const item=node("details","proposed-card");
      const summary=node("summary","",card.title);
      if(card.key){
        const names=(card.depends_on || []).map(key=>p.data.cards.find(c=>c.key===key)?.title || key);
        summary.append(node("span","draft-dependency",names.length ? "After: "+names.join(" · ") : "No prerequisites in this plan"));
        if(card.source_passages?.length)summary.append(node("span","draft-dependency","From brief passages: "+card.source_passages.join(" · ")));
      }
      item.append(summary,node("p","",card.goal));
      const criteria=node("ul");for(const text of card.acceptance_criteria)criteria.append(node("li","",text));
      item.append(node("strong","small","Acceptance criteria"),criteria);
      if(card.out_of_scope)item.append(node("p","muted small",`Out of scope: ${card.out_of_scope}`));
      list.append(item);
    }
  } else {
    for(const assignment of p.data.assignments) {
      const row=node("article","proposed-assignment");
      const person=state.people.find(p=>p.id===assignment.person_id);
      row.append(node("strong","",cardName(assignment.card_id)),node("span","assignment-choice",person ? `→ ${person.name}` : "→ Leave unassigned"),node("p","muted small",assignment.reason));list.append(row);
    }
  }
  panel.append(list,node("p","muted small",(p.kind==="cards" ? "No cards created yet. " : "No assignments applied yet. ")+"Preview expires after 30 minutes. Discuss a revision to replace it."));
  const controls=node("div","proposal-actions");
  const confirm=button(p.kind==="cards" ? `Create ${p.data.cards.length} ${p.data.cards.length===1 ? "card" : "cards"}` : "Yes, apply these assignments","button-primary");confirm.id="confirm-proposal";
  confirm.addEventListener("click",()=>chatAction(confirmProposal));
  const revise=button("Change this");revise.addEventListener("click",()=>chatAction(async()=>{
    await cancelProposal();$("#chat-input").placeholder="Tell me what should change…";$("#chat-input").focus();
  }));
  const dismiss=button("Dismiss");dismiss.addEventListener("click",()=>chatAction(cancelProposal));
  controls.append(confirm,revise,dismiss);panel.append(controls);
}
async function cancelProposal() {
  if(!state.proposal)return;
  try {
    await api(`/api/v1/assistant/proposals/${state.proposal.id}/cancel`,json("POST",{conversation_id:state.chatId}));
    state.proposal=null;renderProposal();notify("#chat-message","Preview dismissed. No changes were applied.");
  } catch(error) {
    if (/^HTTP (404|409|410):/.test(error.message)) {
      state.proposal=null;renderProposal();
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
    state.proposal=result.proposal || null;drawChat();renderProposal();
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
  let receipt;
  try{
    receipt=await api(`/api/v1/assistant/proposals/${proposal.id}/confirm`,json("POST",{conversation_id:state.chatId,approve:true}));
  }catch(error){
    if(error.message.startsWith("HTTP 404") || error.message.startsWith("HTTP 409") || error.message.startsWith("HTTP 410")){state.proposal=null;renderProposal();}
    throw error;
  }
  state.proposal=null;renderProposal();state.loadVersion++;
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
  state.history=[];state.chatId=crypto.randomUUID();state.proposal=null;state.lastCreated=[];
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
async function enterWorkspace(user) {
  state.user=user;$("#auth-screen").hidden=true;$("#workspace").hidden=false;
  const selfNow=personById(user.person_id);
  $("#account-open").replaceChildren(selfNow?avatarNode(selfNow,user.name):node("span","avatar",initials(user.name)),node("span","account-name",user.name));
  $("#person-form").hidden=!user.is_admin;
  $("#account-description").textContent=`${user.name} · @${user.username}${user.is_admin ? " · Workspace owner" : ""}`;
  setView("board", null); // a previous session's view never survives logout
  await loadProjects();await Promise.all([loadBoard(),loadPeople()]);
}
function expireSession() {
  state.selectedPRD=null;state.briefs=[];state.projects=[];state.chatProjectId=null;renderProjectOptions();renderBriefSelection();
  state.teams=[];state.teamEdit=null;
  state.knowledgeDocs=[];state.knowledgePending=[];renderKnowledgePending();
  state.authEpoch++;state.user=null;state.cards=[];state.people=[];state.history=[];state.proposal=null;
  state.threadId=null;state.threadVersion++;state.loadVersion++;state.chatId=crypto.randomUUID();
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
  $("#auth-help").textContent=setup ? "Saved on this computer in a local SQLite database." : invite ? "This invitation is personal and can only be used once." : "Need an account? Ask the workspace owner for an invitation.";
}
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
$("#account-open").addEventListener("click",event=>showDialog($("#account-dialog"),event.currentTarget));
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
  $("#selected-brief").textContent=state.selectedPRD ? `${state.selectedPRD.title} · revision ${state.selectedPRD.revision}` : "No brief selected · chat works without one";
  $("#brief-open").textContent=state.selectedPRD ? "Change brief" : "Add brief";
  $("#brief-detach").hidden=!state.selectedPRD;
  $("#chat-project").value=state.selectedPRD?.project_id || state.chatProjectId || "";
  $("#chat-project").disabled=!!state.selectedPRD || state.chatBusy;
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
  state.history=[];state.chatId=crypto.randomUUID();state.proposal=null;state.lastCreated=[];$("#suggest-assignments").hidden=true;$("#chat-input").value="";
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
function renderKnowledge(){
  const list=$("#knowledge-list");list.replaceChildren();
  if(!state.knowledgeDocs.length)list.append(node("p","muted","No saved documents yet. Extract a PDF or Word file above and review its passages."));
  for(const doc of state.knowledgeDocs){
    const row=node("div","knowledge-doc");
    const info=node("div","knowledge-doc-copy");
    const docStatus = doc.status || "ready";
    const statusChip = node("span",`doc-status doc-${docStatus}`,docStatus);
    if(doc.error)statusChip.title=doc.error;
    const head=node("div","knowledge-doc-head");head.append(node("strong","",doc.source_name),statusChip);
    info.append(head);
    if(doc.project_id)info.append(projectBadge(doc.project_id,false));
    if(docStatus==="failed")info.append(node("p","","Ingest failed: "+(doc.error||"see details")+" · re-upload the same file name to retry."));
    else if(docStatus==="processing"||docStatus==="pending")info.append(node("p","","Ingesting… open this dialog again shortly to see the result."));
    else info.append(node("p","",`${doc.chunk_count} passages · ${doc.page_count ? doc.page_count+" pages · " : ""}${doc.embedded_chunks}/${doc.chunk_count} embedded · ${doc.characters.toLocaleString()} characters`));
    row.append(info);
    if(knowledgeCanDelete(doc)){
      const remove=button("Remove","button-danger");remove.setAttribute("aria-label",`Remove ${doc.source_name}`);
      remove.addEventListener("click",()=>action(remove,"#knowledge-message",async()=>{
        if(!confirm(`Remove ${doc.source_name} and its passages from the library? Cards and briefs are not affected.`))return;
        await api(`/api/v1/knowledge/${encodeURIComponent(doc.source_name)}`,{method:"DELETE"});
        await loadKnowledge();notify("#knowledge-message","Document removed. Its vectors were cleaned with it.");
      }));
      row.append(remove);
    }
    list.append(row);
  }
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
$("#knowledge-files").addEventListener("change",async event=>{
  const files=[...event.currentTarget.files];event.currentTarget.value="";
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
});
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
    if(!results.results.length)box.append(node("p","muted","No passages matched. Keyword search compares word forms; try the Embed button for semantic matching."));
    for(const hit of results.results){
      const line=node("div","knowledge-chunk");
      line.append(node("span","knowledge-chunk-ref",`${hit.source}${hit.page?` · p.${hit.page}`:""}${hit.heading?` · ${hit.heading}`:""}${hit.similarity!==undefined?` · ${Math.round(hit.similarity*100)}% similar`:hit.matches!==undefined?` · ${hit.matches} words`:""}`),node("span","knowledge-chunk-text",hit.text));
      box.append(line);
    }
  });
});
$("#use-knowledge").addEventListener("click",event=>{
  state.useKnowledge=!state.useKnowledge;
  event.currentTarget.textContent=state.useKnowledge ? "📚 Library on" : "📚 Library off";
  event.currentTarget.setAttribute("aria-pressed",String(state.useKnowledge));
  event.currentTarget.classList.toggle("toggle-active",state.useKnowledge);
  notify("#chat-message",state.useKnowledge ? "Answers may quote saved passages with [K1]-style citations when they match your question. Passages are untrusted text; approvals stay separate." : "Knowledge passages off. Plain conversation.");
});
$("#use-agent").addEventListener("click",event=>{
  state.useAgent=!state.useAgent;
  event.currentTarget.textContent=state.useAgent ? "🤖 Agent on" : "🤖 Agent off";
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
  try{const user=await api("/api/v1/auth/me");await enterWorkspace(user);}
  catch(error){configureAuth("login");if(!error.message.startsWith("HTTP 401"))notify("#auth-error",error.message,true);}
}
function projectBadge(id,interactive=false){
  const p=state.projects.find(p=>p.id===id);
  return interactive ? button(p?.name || "Ungrouped",`project-label project-${p?.color || "none"}`) : node("span",`project-label project-${p?.color || "none"}`,p?.name || "Ungrouped");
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
}
async function loadProjects(){
  state.projects=await api("/api/v1/projects");renderProjectOptions();renderProjects();
}
function resetProjectForm(){
  state.projectEdit=null;$("#project-form").reset();$("#project-form-heading").textContent="Add a project";$("#cancel-project-edit").hidden=true;
}
function renderProjects(){
  const list=$("#projects-list");list.replaceChildren();
  if(!state.projects.length)list.append(node("p","muted","No projects yet. Existing cards stay Ungrouped until you label them."));
  for(const project of state.projects){
    const row=node("div","project-row"),copy=node("div","project-row-copy"),actions=node("div","project-row-actions");
    copy.append(projectBadge(project.id),node("p","",`${project.card_count} cards · ${project.brief_count} briefs`));
    const view=button("View");view.addEventListener("click",()=>{$("#project-filter").value=project.id;renderBoard();closeDialog($("#projects-dialog"));});
    const log=button("Log");log.setAttribute("aria-label",`Show activity log for ${project.name}`);
    log.addEventListener("click",()=>openProjectLog(project));
    actions.append(view,log);
    if(state.user && (state.user.is_admin || project.owner_id===state.user.id)){
      const edit=button("Edit");edit.addEventListener("click",()=>{state.projectEdit=project.id;$("#project-name").value=project.name;$("#project-color").value=project.color;$("#project-form-heading").textContent="Edit project";$("#cancel-project-edit").hidden=false;$("#project-name").focus();});
      const remove=button("Delete","button-danger");remove.setAttribute("aria-label",`Delete project ${project.name}`);remove.addEventListener("click",()=>action(remove,"#projects-message",()=>reviewProjectDeletion(project.id,$("#projects-dialog"))));actions.append(edit,remove);
    }
    row.append(copy,actions);list.append(row);
  }
}
$("#projects-open").addEventListener("click",event=>action(event.currentTarget,"#message",async()=>{await loadProjects();resetProjectForm();notify("#projects-message");showDialog($("#projects-dialog"),$("#projects-open"));}));
$("#cancel-project-edit").addEventListener("click",resetProjectForm);
$("#project-form").addEventListener("submit",event=>{
  event.preventDefault();action($("#project-form [type=submit]"),"#projects-message",async()=>{
    const saved=await api(state.projectEdit ? `/api/v1/projects/${state.projectEdit}` : "/api/v1/projects",json(state.projectEdit ? "PUT" : "POST",{name:$("#project-name").value.trim(),color:$("#project-color").value}));
    resetProjectForm();await loadProjects();$("#project-filter").value=saved.id;renderBoard();notify("#projects-message","Project saved. Label existing cards in their details, or select it when creating new cards and briefs.");
  });
});
$("#project-filter").addEventListener("change",renderBoard);
const LOG_LABELS = {created:"created", moved:"stage move", commented:"comment", assigned:"assignment", unassigned:"unassignment"};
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
$("#card-project").addEventListener("change",event=>{
  const select=event.currentTarget,id=state.selected,value=select.value || null;
  action(select,"#detail-message",async()=>{
    try{const updated=await api(`/api/v1/cards/${id}`,json("PATCH",{project_id:value}));upsert(updated);notify("#detail-message","Project label saved.");}
    finally{if(state.selected===id)select.value=state.cards.find(c=>c.id===id)?.project_id || "";}
  });
});
$("#delete-card").addEventListener("click",event=>action(event.currentTarget,"#detail-message",async()=>{
  const id=state.selected,card=state.cards.find(c=>c.id===id);
  if(!card)return;
  if($("#details .inline-editor"))throw new Error("Save or cancel your edit before deleting this card.");
  if(!confirm(`Permanently delete #${id} ${card.title} and all its comments from the saved workspace? This cannot be undone in the app.`))return;
  await api(`/api/v1/cards/${id}`,{method:"DELETE"});
  state.cards=state.cards.filter(c=>c.id!==id);state.lastCreated=state.lastCreated.filter(n=>n!==id);
  if(state.proposal){state.proposal=null;renderProposal();}
  closeDialog($("#details"));await loadProjects();renderBoard();notify("#message",`Card #${id} and its comments were deleted from the saved workspace.`);
}));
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
    state.deletion=null;state.proposal=null;state.lastCreated=[];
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
function dashRow(text, onOpen, meta) {
  const row = button("", "dash-row");
  row.append(node("span","",text));
  if (meta) row.append(node("time","dash-time",new Date(meta).toLocaleString([], {dateStyle:"medium", timeStyle:"short"})));
  row.addEventListener("click", onOpen);
  return row;
}
function stageCounts(cards) {
  const counts = {};
  for (const c of cards) counts[c.stage] = (counts[c.stage] || 0) + 1;
  return STAGES.filter(s => counts[s]).map(s => `${counts[s]} ${s}`).join(" · ");
}
function dashBlock(title, badge, parent) {
  const section = node("section","dash-block");
  const head = node("div","dash-block-head");
  head.append(node("h3","",title));
  if (badge) head.append(node("span","attention-pill",badge));
  section.append(head);
  const rows = node("div","dash-rows"); section.append(rows);
  parent.append(section); return rows;
}
function dashKpis(items) {
  const strip = node("div","kpi-strip");
  for (const item of items) {
    const kpi = node("div","kpi" + (item.attention ? " kpi-attention" : ""));
    kpi.append(node("b","",String(item.n)), node("span","",item.label));
    strip.append(kpi);
  }
  return strip;
}
async function renderMe() {
  const box = $("#me-content");
  stateView(box, "loading", "Loading your dashboard…");
  try { await Promise.all([loadBoard(), loadPeople()]); }
  catch (e) { stateView(box, "error", "Could not load your dashboard: " + e.message, () => setView("me", state.profilePerson)); return; }
  const pid = state.profilePerson ?? state.user?.person_id;
  const person = personById(pid);
  box.replaceChildren();
  if (!person) { stateView(box, "empty", "This account has no team profile yet."); return; }
  const isSelf = state.user && person.id === state.user.person_id;
  // Parallel fetch of the two feeds; the previews endpoint is account-bound
  // and therefore asked only in self mode (others get an empty list locally).
  const fetched = await Promise.allSettled([
    isSelf ? api("/api/v1/assistant/proposals") : Promise.resolve({proposals: []}),
    api(`/api/v1/people/${person.id}/comments?limit=12`),
  ]);
  const pending = fetched[0].status === "fulfilled" ? fetched[0].value.proposals : [];
  const feed = fetched[1].status === "fulfilled" ? fetched[1].value : {comments: []};
  if (fetched[0].status === "rejected") notify("#message", fetched[0].reason.message, true);
  if (fetched[1].status === "rejected") notify("#message", fetched[1].reason.message, true);
  const mine = state.cards.filter(c => c.assignee && String(c.assignee.identifier) === String(person.id));
  const queue = state.cards.filter(c => c.stage === "Validation");
  const top = node("div","dash-top");
  const head = node("div","profile-head");
  const idline = node("div","profile-id");
  idline.append(node("h2","",person.name), node("p","muted small", isSelf
    ? `@${state.user.username}${state.user.is_admin ? " · Workspace owner" : " · Teammate"}`
    : person.has_login ? "Team member" : "Team profile — no login yet"));
  head.append(node("span", avatarClass(person) + " avatar-lg", initials(person.name)), idline);
  top.append(head);
  if (person.responsibility) top.append(node("p","muted small",person.responsibility));
  if (person.skills.length) {
    const chips = node("div","skill-chips");
    for (const s of person.skills) chips.append(node("span","skill-chip",s));
    top.append(chips);
  }
  top.append(dashKpis(isSelf ? [
    {n: pending.length, label: "Awaiting your approval", attention: pending.length > 0},
    {n: queue.length, label: "Awaiting validation", attention: queue.length > 0},
    {n: mine.length, label: "My open cards"},
    {n: feed.comments.length, label: "Recent comments"},
  ] : [
    {n: mine.length, label: "Assigned cards"},
    {n: queue.length, label: "In Validation"},
    {n: feed.comments.length, label: "Recent comments"},
  ]));
  box.append(top);
  const main = node("div","dash-col");
  const rail = node("div","dash-col");
  box.append(main, rail);
  if (isSelf) {
    const waitRows = dashBlock("Awaiting your approval", pending.length ? `${pending.length} waiting` : null, main);
    if (!pending.length) waitRows.append(node("p","muted small","Nothing pending. Previews you request from Plan with AI appear here until they expire."));
    else for (const p of pending) {
      const wrap = node("div","dash-row-wrap");
      wrap.append(dashRow(
        `${KIND_LABELS[p.kind] || p.kind} · expires ${new Date(p.expires_at).toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})}`,
        () => showDialog($("#assistant-dialog"), $("#assistant-open"))));
      const approve = button("Apply", "row-btn row-approve");
      approve.setAttribute("aria-label", `Apply ${KIND_LABELS[p.kind] || p.kind} preview`);
      approve.addEventListener("click", () => actOnProposal(p, true, approve));
      const discard = button("Discard", "row-btn row-discard");
      discard.setAttribute("aria-label", `Discard ${KIND_LABELS[p.kind] || p.kind} preview`);
      discard.addEventListener("click", () => actOnProposal(p, false, discard));
      wrap.append(approve, discard);
      waitRows.append(wrap);
    }
  }
  const boardRows = dashBlock(isSelf ? "My cards" : "Their cards", null, main);
  if (!mine.length) boardRows.append(node("p","muted small","Nothing assigned right now."));
  else for (const stage of STAGES) {
    for (const c of mine.filter(card => card.stage === stage)) {
      const wrap = node("div","dash-row-wrap");
      wrap.append(dashRow(`${stage} · ${c.title}`, () => openCard(c.id)));
      const next = (MOVES[stage] || [])[0];
      if (next) {
        const move = button(`Move to ${next}`, "move-next");
        move.title = `Move card #${c.id} to ${next}`;
        move.setAttribute("aria-label", `Move ${c.title} to ${next}`);
        move.addEventListener("click", event => {
          event.stopPropagation();
          move.disabled = true;
          moveCardStage(c.id, next).then(() => renderMe()).catch(e => { move.disabled = false; notify("#message", e.message, true); });
        });
        wrap.append(move);
      }
      boardRows.append(wrap);
      const reply = button("Reply", "move-next");
      reply.title = `Reply to card #${c.id}`;
      reply.setAttribute("aria-label", `Reply on ${c.title}`);
      reply.addEventListener("click", event => { event.stopPropagation(); inlineReply(c, boardRows, wrap); });
      wrap.append(reply);
    }
  }
  if (isSelf) {
    const valRows = dashBlock("Awaiting human validation", queue.length ? `${queue.length} queued` : null, rail);
    if (!queue.length) valRows.append(node("p","muted small","The Validation column is empty — nothing to review."));
    else for (const c of queue) valRows.append(dashRow(`#${c.id} ${c.title}`, () => openCard(c.id)));
  }
  const feedRows = dashBlock("Recent comments", null, rail);
  if (!feed.comments.length) feedRows.append(node("p","muted small","No comments yet."));
  else for (const item of feed.comments)
    feedRows.append(dashRow(`On “${item.card_title}”: ${item.text}`, () => openCard(item.card_id), item.created_at));
  const filesRows = dashBlock("Project files", null, rail);
  const myProjects = [...new Set(mine.map(c => c.project_id).filter(Boolean))];
  let docs = [], briefs = [];
  if (myProjects.length) {
    const got = await Promise.allSettled([api("/api/v1/knowledge"), api("/api/v1/prds")]);
    if (got[0].status === "fulfilled") docs = got[0].value.documents || [];
    if (got[1].status === "fulfilled") briefs = Array.isArray(got[1].value) ? got[1].value : [];
  }
  const docList = docs.filter(d => myProjects.includes(d.project_id));
  const briefList = briefs.filter(b => myProjects.includes(b.project_id));
  if (!myProjects.length) filesRows.append(node("p","muted small","No projects attached to these cards yet."));
  else if (!docList.length && !briefList.length) filesRows.append(node("p","muted small","No documents or briefs on these projects yet."));
  for (const d of docList) filesRows.append(dashRow("Doc · " + d.source_name, () => $("#knowledge-open").click()));
  for (const b of briefList) filesRows.append(dashRow("Brief · " + b.title, event => openBriefWith(b.id, event.currentTarget)));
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
  stateView(grid, "loading", "Loading the team…");
  try { await Promise.all([loadBoard(), loadPeople(), loadTeams()]); }
  catch (e) { stateView(grid, "error", "Could not load the team: " + e.message, () => setView("team")); return; }
  grid.replaceChildren();
  // Everything stacks in one column (.team-flow); only the people tiles form
  // a grid (.roster-grid) — mixing both into one auto-fill grid is what made
  // the wide blocks look smashed into 220px columns.
  const flow = node("div","team-flow");
  grid.append(flow);
  flow.append(node("h2","","The team."));
  flow.append(teamsSection());
  const withLogin = state.people.filter(p => p.has_login).length;
  flow.append(node("p","team-sub","" + state.people.length + (state.people.length === 1 ? " person · " : " people · ") +
    withLogin + " with logins · click anyone for their dashboard"));
  let stats = null;
  try { stats = await api("/api/v1/stats"); } catch (e) { notify("#message", e.message, true); }
  if (stats) {
    const strip = node("div","kpi-strip");
    strip.append(kpiNode(stats.total_cards, "Total cards"),
      kpiNode(stats.validation_queue, "In Validation", stats.validation_queue > 0),
      kpiNode(stats.completed, "Completed"),
      kpiNode(stats.recent_comments_7d, "Comments this week"));
    flow.append(strip);
    if (stats.per_person.length) {
      const table = node("div","workload");
      table.append(node("h3","","Workload"));
      for (const p of stats.per_person) {
        const row = node("div","workload-row");
        row.append(node("span","workload-who", p.name));
        const pills = node("div","workload-pills");
        for (const stage of STAGES) {
          if (p.by_stage[stage]) pills.append(node("span","workload-pill", `${p.by_stage[stage]} ${stage}`));
        }
        if (!pills.children.length) pills.append(node("span","muted small","No open cards"));
        row.append(pills);
        table.append(row);
      }
      flow.append(table);
    }
  }
  const roster = node("div","roster-grid");
  for (const p of state.people) {
    const tile = button("", "person-tile");
    const load = stageCounts(state.cards.filter(c => c.assignee && String(c.assignee.identifier) === String(p.id)));
    const nameEl = node("strong","",p.name);
    tile.append(node("span", avatarClass(p) + " avatar-lg", initials(p.name)), nameEl,
      node("span","muted small", p.has_login ? "Has a login" : "Profile only — can be invited"),
      node("span","muted small", load || "No open cards"));
    tile.addEventListener("click", () => setView("me", p.id));
    roster.append(tile);
  }
  if (!state.people.length) roster.append(node("p","muted","No people yet. Add teammates from the People dialog."));
  flow.append(roster);
}

// --- Team boards: create, edit, info ----------------------------------------
// The board model (docs/specs/boards.md): each team board is its own space.
// This slice surfaces the boards you belong to and lets owners create/rename/
// re-describe them; read isolation lands with P2b.
const TEAM_ROLE_LABEL = {owner: "Owner", leader: "Leader", member: "Member"};
async function loadTeams() {
  const data = await api("/api/v1/team-boards");
  state.teams = data.boards;
}
function teamsSection() {
  const block = node("section","dash-block team-boards");
  const head = node("div","dash-block-head");
  head.append(node("h3","","Team boards"));
  const add = button("+", "add-plus");
  add.setAttribute("aria-label", "New team board or join one");
  add.title = "Create a team board or join with a code";
  add.addEventListener("click", openTeamChoose);
  head.append(add);
  block.append(head);
  if (!state.teams.length) { block.append(node("p","muted small","You are not in any team board yet.")); return block; }
  for (const t of state.teams) {
    const card = node("div","team-card");
    const main = node("div","team-card-main");
    main.append(node("strong","",t.name));
    if (t.description) main.append(node("p","team-desc", t.description));
    const meta = node("div","team-meta");
    meta.append(node("span","role-pill", TEAM_ROLE_LABEL[t.role] || t.role));
    if (t.status === "pending") meta.append(node("span","attention-pill","awaiting approval"));
    if (typeof t.member_count === "number") meta.append(node("span","team-count", `${t.member_count} member${t.member_count===1?"":"s"}`));
    if (t.pending_count) meta.append(node("span","attention-pill", `${t.pending_count} to approve`));
    if (typeof t.card_count === "number") meta.append(node("span","team-count", `${t.card_count} card${t.card_count===1?"":"s"}`));
    main.append(meta);
    card.append(main);
    const actions = node("div","team-actions");
    if (t.is_owner) {
      const edit = button("Edit", "row-btn"); edit.addEventListener("click", () => openTeamForm(t)); actions.append(edit);
      const code = button("New join code", "row-btn"); code.title = "The code is shown once; this generates a fresh one and voids the old."; code.addEventListener("click", () => showJoinCode(t)); actions.append(code);
    }
    const members = button("Members", "row-btn"); members.addEventListener("click", () => showMembers(t)); actions.append(members);
    if (actions.children.length) card.append(actions);
    block.append(card);
  }
  return block;
}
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
  $("#team-form-heading").textContent = board ? "Edit team board" : "Create a team board";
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
  box.replaceChildren(node("p","muted","Loading members…"));
  box.hidden = false;
  showDialog($("#teams-dialog"), null);
  const render = roster => {
    box.replaceChildren();
    const head = node("div","dash-block-head");
    head.append(node("h3","",`${board.name} · members`));
    const back = button("Back","button-quiet"); back.addEventListener("click", () => { $("#teams-dialog").close(); renderTeam(); });
    head.append(back);
    box.append(head);
    for (const m of roster.members) {
      const row = node("div","member-row");
      row.append(node("span","member-name", `${m.name} · @${m.username}`),
        node("span","role-pill", TEAM_ROLE_LABEL[m.role] || m.role));
      if (m.status === "pending" && roster.is_owner) {
        const yes = button("Approve", "row-btn row-approve");
        const no = button("Reject", "row-btn row-discard");
        yes.addEventListener("click", () => decideJoin(board, m, true, yes));
        no.addEventListener("click", () => decideJoin(board, m, false, no));
        row.append(yes, no);
      } else if (m.status === "pending") {
        row.append(node("span","attention-pill","pending"));
      }
      box.append(row);
    }
    if (!roster.members.length) box.append(node("p","muted small","No members yet."));
  };
  try {
    render(await api(`/api/v1/team-boards/${board.id}/members`));
  } catch (e) { box.replaceChildren(); notify("#teams-message", e.message, true); }
}
async function decideJoin(board, member, approve, control) {
  control.disabled = true;
  try {
    const verb = approve ? "approve" : "reject";
    await api(`/api/v1/team-boards/${board.id}/requests/${member.user_id}/${verb}`, json("POST", {}));
    notify("#teams-message", `${member.name} ${approve ? "approved" : "rejected"}.`);
    await loadTeams();
    showMembers(board); // re-render the panel with fresh data
    renderTeamBoardsOnly();
  } catch (e) { control.disabled = false; notify("#teams-message", e.message, true); }
}
function renderTeamBoardsOnly() { /* keep the Team view cards in sync after approvals */
  const host = $("#team-content .team-boards"); if (host) host.replaceWith(teamsSection());
}
async function refreshTeams() {
  try { await loadTeams(); } catch (e) { notify("#teams-message", e.message, true); }
}
$("#choose-create").addEventListener("click", () => openTeamForm(null));
$("#choose-join").addEventListener("click", openTeamJoin);
$("#cancel-team-edit").addEventListener("click", openTeamChoose);
$("#cancel-team-join").addEventListener("click", openTeamChoose);
$("#team-join-form").addEventListener("submit", async event => {
  event.preventDefault();
  const code = $("#join-code-input").value.trim();
  if (!code) return;
  const submit = event.target.querySelector("[type=submit]"); submit.disabled = true;
  try {
    const result = await api("/api/v1/team-boards/join", json("POST", {code}));
    $("#teams-dialog").close();
    await loadTeams(); renderTeam();
    notify("#message", result.message);
  } catch (e) { notify("#teams-message", e.message, true); }
  finally { submit.disabled = false; }
});
$("#team-form").addEventListener("submit", async event => {
  event.preventDefault();
  const name = $("#team-name").value.trim();
  const description = $("#team-desc").value.trim();
  if (!name) return;
  const submit = $("#team-form-submit"); submit.disabled = true;
  try {
    if (state.teamEdit === null) {
      const created = await api("/api/v1/team-boards", json("POST", {name, description}));
      notify("#teams-message", `Created. Join code (shown once): ${created.join_code}`);
    } else {
      await api(`/api/v1/team-boards/${state.teamEdit}`, json("PATCH", {name, description}));
      notify("#teams-message", "Board updated.");
    }
    state.teamEdit = null; $("#team-form").reset(); $("#cancel-team-edit").hidden = true;
    $("#team-form-heading").textContent = "Create a team board";
    await loadTeams();
    $("#teams-dialog").close();
    renderTeam();
  } catch (e) { notify("#teams-message", e.message, true); }
  finally { submit.disabled = false; }
});
async function showJoinCode(board) {
  notify("#teams-message", "Loading code…");
  try {
    const result = await api(`/api/v1/team-boards/${board.id}/join-code/rotate`, json("POST", {}));
    notify("#teams-message", `New join code for “${board.name}” (shown once): ${result.join_code}`);
  } catch (e) { notify("#teams-message", e.message, true); }
}

