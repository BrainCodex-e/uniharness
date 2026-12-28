/* 📚 Library: everything UniHarness has stored, and what you can do with it. Uses helpers from index.html. */
const LIB = { tab:"subjects", subject:null, sel:new Set(), mem:null, shown:150, f:{ q:"", type:"", subject:"", show:"", sort:"new" } };
const libApi = async (path, body) => {
  const r = await fetch("/api/library" + path, body ? { method:"POST", headers:{ "Content-Type":"application/json" }, body: JSON.stringify(body) } : undefined);
  const d = await r.json().catch(() => ({}));
  if (!r.ok){ toast("⚠ " + (typeof d.detail === "string" ? d.detail : "That didn't work")); throw new Error(d.detail || r.status); }
  return d;
};
const fmtSize = n => n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : n >= 1e3 ? Math.round(n / 1e3) + " KB" : n + " B";
const fmtDay = t => t ? new Date(t * 1000).toLocaleDateString(undefined, { day:"numeric", month:"short", year: new Date(t * 1000).getFullYear() === new Date().getFullYear() ? undefined : "numeric" }) : "";
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const agentText = x => [x.agent, x.model].filter(Boolean).join(" · ");
const realSubjects = () => (((state.st || {}).courses) || []).filter(c => c.slug !== "general");
const subjOpts = (first, sel = "") => `<option value="">${esc(first)}</option>` + [...realSubjects(), { slug:"general", name:"No subject" }].map(c => `<option value="${esc(c.slug)}" ${c.slug === sel ? "selected" : ""}${ownOpt(c.slug)}>${esc(c.name)}</option>`).join("");

function askChoice(title, sub, options){  // a small dialog: resolves to the chosen key, or null
  return new Promise(ok => {
    const d = $("#courseDlg"); let out = null;
    $("#cdTitle").textContent = title; $("#cdSub").textContent = sub || "";
    $("#cdOpts").innerHTML = options.map(([k, a, b]) => `<button class="opt" data-k="${esc(k)}"><b>${esc(a)}</b><span>${esc(b || "")}</span></button>`).join("");
    $("#cdOpts").querySelectorAll(".opt").forEach(b => b.onclick = () => { out = b.dataset.k; d.close(); });
    $("#cdCancel").onclick = () => d.close(); d.onclose = () => ok(out); d.showModal();
  });
}
function askText(title, value = "", placeholder = ""){
  return new Promise(ok => {
    const d = $("#courseDlg"); let out = null;
    $("#cdTitle").textContent = title; $("#cdSub").textContent = "";
    $("#cdOpts").innerHTML = `<form style="display:flex;gap:8px"><input class="libin" style="flex:1" maxlength="80" value="${esc(value)}" placeholder="${esc(placeholder)}"><button class="btn primary">Save</button></form>`;
    $("#cdOpts form").onsubmit = e => { e.preventDefault(); out = $("#cdOpts input").value.trim() || null; d.close(); };
    $("#cdCancel").onclick = () => d.close(); d.onclose = () => ok(out); d.showModal(); $("#cdOpts input").select();
  });
}
const undoTo = ids => ["Undo", async () => { for (const id of [].concat(ids)) await libApi("/trash", { action:"restore", id }); toast("Restored"); libChanged(); }];
async function libChanged(){  // data changed: refresh this page, the sidebar and an open brain view
  LIB.mem = null;
  if (document.body.classList.contains("lib")) await renderLib();
  if (document.body.classList.contains("brain")) loadBrain();
  if (state.sid){ const r = await fetch(`/api/sessions/${state.sid}`); if (r.ok) applyState((await r.json()).state); }
}
async function deleteMemories(ids){
  const r = await libApi("/memory/delete", { ids }); LIB.sel.clear();
  toast(`Moved ${plural(r.deleted, "item")} to the trash`, undoTo(r.trash)); await libChanged();
}
async function deleteSessions(ids){  // memory belongs to the subject, so only chats without one can take theirs along
  const n = ids.length, rows = (await libApi("/sessions")).filter(x => ids.includes(x.id)), inSub = x => x.course && x.course !== "general";
  const subs = [...new Set(rows.filter(inSub).map(x => cname(x.course)))], where = subs.length === 1 ? subs[0] : "their subjects";
  const files = rows.filter(inSub).some(x => x.loose), facts = rows.filter(x => !inSub(x)).reduce((a, x) => a + x.facts, 0);
  const title = `Delete ${n === 1 ? "this session" : `${n} sessions`}?`, undo = "It goes to the trash, so you can undo it.";
  let drop = false, k = "keep";
  if (subs.length){
    const f = await askChoice(title, `What you learned stays in ${where}. The conversation goes to the trash, so you can undo it.`, files
      ? [["keep", `Keep the files in ${where}`, "Your other chats there can still use them."], ["drop", "Delete the files too", "They go to the trash with the conversation."]]
      : [["keep", "Delete the conversation", ""]]);
    if (!f) return; drop = f === "drop";
  }
  if (facts || !subs.length) k = await askChoice(subs.length ? "And the sessions without a subject?" : title, undo, [
    ["keep", "Delete the conversation, keep what I learned", facts ? `${plural(facts, "memory").replace("memorys", "memories")} stay in the brain.` : "Nothing was saved to the brain from it."],
    ...(facts ? [["forget", "Delete the conversation and what it taught", "Memories that came only from it are removed too."]] : [])]);
  if (!k) return;
  const here = ids.includes(state.sid);
  const r = await libApi("/sessions", { action:"delete", ids, forget: k === "forget", drop_files: drop }); LIB.sel.clear();
  toast(`Moved ${plural(n, "session")} to the trash`, undoTo(r.trash));
  if (here){ state.sid = null; await newSession(); }
  await libChanged();
}

function openLibrary(tab, subject){
  if (tab) LIB.tab = tab;
  if (subject !== undefined) LIB.subject = subject;
  LIB.sel.clear(); closeBrain(); document.body.classList.add("lib"); renderLib();
}
function closeLibrary(){ document.body.classList.remove("lib"); }
async function renderLib(){
  const o = await libApi(""), tab = LIB.tab; LIB.o = o;
  const tabs = [["subjects","📁 Subjects & files", o.subjects.filter(s => !s.open).length],["sessions","💬 Sessions", o.sessions],["memory","🧠 Memory", null],["agents","🤖 Agents", null],["trash","🗑 Trash", o.trash],["backup","☁ Backup", null]];
  $("#libTabs").innerHTML = tabs.map(([k, l, n]) => `<button data-t="${k}" class="${k === tab ? "on" : ""}" aria-pressed="${k === tab}">${l}${n == null ? "" : ` <span class="n">${n}</span>`}</button>`).join("");
  $("#libTabs").querySelectorAll("button").forEach(b => b.onclick = () => { LIB.sel.clear(); LIB.tab = b.dataset.t; renderLib(); });
  await ({ subjects:libSubjects, sessions:libSessions, memory:libMemory, agents:libAgents, trash:libTrash, backup:libBackup })[tab](o);
}

/* ---- subjects & files */
const MAX_FILE = 30 * 1024 * 1024;  // the server's limit
function dropToLibrary(dt){  // a file dropped anywhere on the library goes to the subject that's open
  const folders = new Set([...dt.items].filter(x => x.kind === "file").flatMap((x, n) => x.webkitGetAsEntry?.()?.isDirectory ? [n] : []));
  const files = [...dt.files].filter((f, n) => !folders.has(n));
  if (LIB.tab !== "subjects" || !$("#lsUp")) return toast("Open a subject first, then drop the files there");
  if (folders.size && !files.length) return toast("Folders can't be added. Drop the files inside them");
  addToLibrary(files, folders.size);
}
async function addToLibrary(files, folders = 0){
  const to = LIB.target; if (!files.length || !to || LIB.adding) return;
  LIB.adding = true;
  try {
    const big = files.filter(f => f.size > MAX_FILE), same = files.filter(f => f.size <= MAX_FILE && to.have.has(f.name));
    let go = files.filter(f => f.size <= MAX_FILE);
    if (same.length){
      const k = await askChoice("Replace files you already have?", same.map(f => f.name).join(", "), [["replace", "Replace them", "The old versions aren't kept."], ["skip", "Keep the old ones", "Only files with new names are added."]]);
      if (!k) return;
      if (k === "skip") go = go.filter(f => !same.includes(f));
    }
    const left = [...(big.length ? [`Larger than 30 MB: ${big.map(f => f.name).join(", ")}`] : []), ...(folders ? ["Folders can't be added. Drop the files inside them"] : [])];
    if (!go.length){ if (left.length) toast("⚠ " + left.join(" · ")); return; }
    const box = $("#lsUp"); if (box){ box.disabled = true; box.querySelector("b").textContent = "Adding…"; }
    const fd = new FormData(); go.forEach(f => fd.append("files", f));
    let ok = false, d = {};
    try { const r = await fetch(`/api/courses/${encodeURIComponent(to.slug)}/upload`, { method:"POST", body:fd }); ok = r.ok; d = await r.json(); } catch { ok = false; }
    await libChanged();
    toast(ok ? [`Added ${plural(d.saved.length, "file")} to ${to.name}`, ...left].join(" · ") : "⚠ " + (typeof d.detail === "string" ? d.detail : "Upload failed"));
  } finally { LIB.adding = false; }
}
async function libSubjects(o){
  const subs = [...o.subjects].sort((a, b) => a.open - b.open || b.last - a.last);
  if (!subs.some(s => s.slug === LIB.subject)) LIB.subject = (subs.find(s => s.slug === (state.st || {}).course) || subs[0] || {}).slug || null;
  const total = Object.values(o.sizes).reduce((a, b) => a + b, 0);
  $("#libBody").innerHTML = `<div class="lib2">
    <div class="libnav">
      ${subs.map(s => `<button data-s="${esc(s.slug)}" class="${s.slug === LIB.subject ? "on" : ""}"><b>${own(s.name)}</b><span>${plural(s.files + s.chat_files, "file")} · ${plural(s.facts, "fact")} · ${plural(s.sessions, "session")}</span></button>`).join("") || `<p class="muted">No subjects yet. You don't need one to study, but they keep files and memory together.</p>`}
      <button id="libNew" class="add">＋ New subject</button>
      <details class="libsizes"><summary>Stored on this computer: ${fmtSize(total)}</summary>${Object.entries(o.sizes).map(([k, v]) => `<div><span>${esc(k)}</span><span>${fmtSize(v)}</span></div>`).join("")}<code>${esc(o.data_dir)}</code></details>
    </div><div id="libSub"></div></div>`;
  $("#libBody").querySelectorAll("[data-s]").forEach(b => b.onclick = () => { LIB.subject = b.dataset.s; renderLib(); });
  $("#libNew").onclick = async () => { const name = await askText("New subject", "", "e.g. Guitar, Spanish, Optics"); if (!name) return;
    LIB.subject = (await libApi("/subject", { action:"create", name })).slug; libChanged(); };
  const s = subs.find(x => x.slug === LIB.subject); if (!s) return;
  const [files, sess, chat, ix] = await Promise.all([libApi("/files?subject=" + encodeURIComponent(s.slug)), libApi("/sessions"), libApi("/chat-files?subject=" + encodeURIComponent(s.slug)), libApi("/index?subject=" + encodeURIComponent(s.slug))]);
  const loose = chat.filter(f => !f.kept && !f.same_as);
  const mine = sess.filter(x => (x.course || "general") === s.slug);
  const readState = f => !f.readable ? `<span class="muted">not a text file</span>` : f.read === "yes" ? `<span style="color:var(--good)">✓ in memory</span> <span class="muted">${plural(f.facts, "fact")}</span>`
    : `<button class="lnkb" data-read="${esc(f.path)}">${f.read === "changed" ? "Changed: read again" : "Read into memory"}</button>`;
  const chatRead = f => { const own = files.find(x => x.path === f.kept);
    return own ? readState(own) : f.readable ? `<button class="lnkb" data-cread="${esc(f.path)}">Read into memory</button>` : `<span class="muted">not a text file</span>`; };
  $("#libSub").innerHTML = `<div class="libh"><h3>${own(s.name)}</h3>
      <button class="btn" id="lsStart">＋ New session here</button>${s.open ? "" : `<button class="btn" id="lsRen">Rename</button><button class="btn" id="lsDel">🗑 Delete</button>`}</div>
    <p class="muted">${s.open ? "Sessions you started without picking a subject, and anything saved from them." : `${plural(s.concepts, "concept")} tracked${s.due ? ` · ${s.due} due for review` : ""}${s.last ? ` · last studied ${fmtDay(s.last)}` : ""}`}</p>
    ${ix.pages || ix.pictures ? `<div class="libix"><span>🔎 ${ix.model === "ready" ? (ix.meaning < ix.pages ? `Preparing search: ${ix.meaning} of ${plural(ix.pages, "page")}` : `${plural(ix.pages, "page")} searchable by words and by meaning, in any language`) : `${plural(ix.pages, "page")} searchable by exact words`}${ix.described ? ` · ${ix.described} picture pages described` : ""}</span>
      ${ix.model === "download" ? `<button class="btn" id="ixGet" title="Runs on this computer; your files aren't sent anywhere">Search by meaning too (${ix.model_mb} MB download)</button>` : ix.model === "install" ? `<span class="muted">For search by meaning: <code>pip install 'uniharness[semantic]'</code></span>` : ""}
      ${ix.pictures ? `<button class="btn" id="ixDesc" title="Your background agent looks at each page once and writes down what it shows. Uses a little of your plan.">Describe ${plural(ix.pictures, "picture page")}</button>` : ""}</div>` : ""}
    <h4>Files <span class="n">${files.length}</span></h4>
    <button class="libdrop" id="lsUp"><b>Drop files here</b><span>or click to choose. PDFs, notes or photos, up to 30 MB each</span></button>
    ${files.length ? `<table class="libt"><thead><tr><th>Name</th><th>Size</th><th>Changed</th><th>Memory</th><th></th></tr></thead><tbody>${files.map(f => `<tr>
      <td class="nm"><a href="/api/library/file?subject=${encodeURIComponent(s.slug)}&path=${encodeURIComponent(f.path)}" target="_blank" rel="noopener" title="${esc(f.path)}">${f.note ? "📝" : "📄"} ${esc(f.name)}</a>${f.note ? ` <span class="tag">note by the tutor</span>` : ""}</td>
      <td>${fmtSize(f.size)}</td><td>${fmtDay(f.modified)}</td><td>${readState(f)}</td>
      <td class="act"><select data-mv="${esc(f.path)}" aria-label="Move ${esc(f.name)}">${subjOpts("Move…")}</select><button class="lnkb" data-del="${esc(f.path)}" data-facts="${f.facts}" aria-label="Delete ${esc(f.name)}">🗑</button></td></tr>`).join("")}</tbody></table>` : `<p class="muted">No files here. Add PDFs, notes or photos and the tutor can teach from them.</p>`}
    ${chat.length ? `<div class="libh" style="margin-top:22px"><h4 style="margin:0;flex:1">Attached in chats <span class="n">${chat.length}</span></h4>${s.open && loose.length > 1 ? `<button class="btn" id="lsKeep">Use all ${loose.length} in other chats</button>` : ""}</div>
    <p class="muted" style="margin:4px 0">${s.open ? "Only the chat they were attached in can use these." : "Every chat in this subject can use these."}</p>
    <table class="libt"><thead><tr><th>Name</th><th>Size</th><th>Attached</th><th>Chat</th><th>${s.open ? "" : "Memory"}</th></tr></thead><tbody>${chat.map(f => `<tr>
      <td class="nm"><a href="/api/library/file?subject=${encodeURIComponent(s.slug)}&path=${encodeURIComponent(f.path)}" target="_blank" rel="noopener">📎 <bdi>${esc(f.name)}</bdi></a>${f.same_as ? `<div class="muted" style="font-size:12px">same content as <bdi>${esc(f.same_as)}</bdi></div>` : ""}</td>
      <td>${fmtSize(f.size)}</td><td>${fmtDay(f.modified)}</td><td><a data-open="${esc(f.session)}"><bdi>${mathTitle(f.title)}</bdi></a></td>
      ${s.open ? `<td class="act">${f.kept ? `<span class="muted">✓ in all chats</span>` : `<button class="lnkb" data-keep="${esc(f.path)}" title="Chats without a subject can use this file, and it stays if you delete this chat">Use in other chats</button>`}` : `<td>${chatRead(f)}`}</td></tr>`).join("")}</tbody></table>` : ""}
    <h4>Sessions <span class="n">${mine.length}</span></h4>
    ${mine.length ? `<ul class="libl">${mine.slice(0, 30).map(x => `<li><a data-open="${esc(x.id)}"><bdi>${mathTitle(x.title)}</bdi></a><span class="muted">${fmtDay(x.last_active)}${(x.agents || []).length ? " · " + esc(x.agents.map(agentText).join(", ")) : ""}</span></li>`).join("")}</ul>` : `<p class="muted">None yet.</p>`}
    <h4>What you learned <span class="n">${s.facts}</span></h4>
    <button class="btn" id="lsMem">See and clean up these memories</button>`;
  const root = $("#libSub"), file = (action, path, more = {}) => libApi("/file", { action, subject:s.slug, path, ...more });
  root.querySelectorAll("[data-open]").forEach(a => a.onclick = () => { closeLibrary(); openSession(a.dataset.open); });
  const keep = async paths => { const r = await libApi("/file", { action:"keep", subject:s.slug, paths }); toast(`Added ${plural(r.added.length, "file")} to ${s.name}`); libChanged(); };
  root.querySelectorAll("[data-keep]").forEach(b => b.onclick = () => keep([b.dataset.keep]));
  if ($("#lsKeep")) $("#lsKeep").onclick = () => keep(loose.map(f => f.path));
  if (ix.model === "ready" && ix.meaning < ix.pages) setTimeout(() => { if ($("#libSub") === root && document.body.classList.contains("lib")) renderLib(); }, 2500);
  const follow = (b, job) => { b.disabled = true; const poll = async () => { const x = (await (await fetch("/api/brain/jobs")).json()).find(y => y.id === job); if (!x) return;
    if (x.status === "running"){ if (b.isConnected) b.textContent = x.message || "Working…"; return setTimeout(poll, 1200); } toast(`${x.label}: ${x.message}`); libChanged(); }; poll(); };
  root.querySelectorAll("[data-read]").forEach(b => b.onclick = async () => follow(b, (await file("read", b.dataset.read)).job));
  root.querySelectorAll("[data-cread]").forEach(b => b.onclick = async () => {  // reading works on the subject's own files
    const r = await file("keep", "", { paths:[b.dataset.cread] }); if (r.added.length) follow(b, (await file("read", "materials/" + r.added[0])).job); else renderLib(); });
  for (const [id, action] of [["ixGet", "download"], ["ixDesc", "describe"]]) if ($("#" + id)) $("#" + id).onclick = async e => follow(e.target, (await libApi("/index", { action, subject:s.slug })).job);
  root.querySelectorAll("[data-mv]").forEach(sl => sl.onchange = async () => { const to = sl.value; if (!to || to === s.slug){ sl.value = ""; return; }
    if (to === "general" && !o.subjects.some(x => x.open)){ toast("Start a session without a subject first"); sl.value = ""; return; }
    const r = await file("move", sl.dataset.mv, { to }); toast(`Moved${r.facts ? `, with ${plural(r.facts, "fact")}` : ""}`); libChanged(); });
  root.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { const n = +b.dataset.facts;
    const k = n ? await askChoice("Delete this file?", "It goes to the trash, so you can undo it.", [["keep", "Delete the file, keep what I learned from it", `${plural(n, "fact")} stay in the brain.`], ["forget", "Delete the file and its facts", "Facts you also met elsewhere are kept."]]) : "keep";
    if (!k) return; const r = await file("delete", b.dataset.del, { forget: k === "forget" }); toast("Moved to the trash", undoTo(r.trash)); libChanged(); });
  $("#lsMem").onclick = () => { LIB.f = { q:"", type:"", subject:s.slug, show:"", sort:"new" }; LIB.tab = "memory"; renderLib(); };
  $("#lsStart").onclick = () => { closeLibrary(); newSession(s.open ? null : s.slug); };
  $("#lsUp").onclick = () => { const i = document.createElement("input"); i.type = "file"; i.multiple = true; i.onchange = () => addToLibrary([...i.files]); i.click(); };
  LIB.target = { slug:s.slug, name:s.name, have:new Set(files.filter(f => f.path.startsWith("materials/")).map(f => f.path.slice(10))) };
  if (!s.open){
    $("#lsRen").onclick = async () => { const name = await askText("Rename subject", s.name); if (name){ await libApi("/subject", { action:"rename", subject:s.slug, name }); libChanged(); } };
    $("#lsDel").onclick = async () => { const k = await askChoice(`Delete “${s.name}”?`, `Its ${plural(s.files, "file")} and progress go to the trash. Its ${plural(s.sessions, "session")} stay, without a subject.`, [
        ["keep", "Delete it, keep what I learned", `${plural(s.facts, "fact")} stay in the brain, not tied to a subject.`], ["forget", "Delete it and what I learned in it", "Facts that also belong to another subject are kept."]]);
      if (!k) return; const r = await libApi("/subject", { action:"delete", subject:s.slug, forget: k === "forget" }); LIB.subject = null; toast(`Moved “${s.name}” to the trash`, undoTo(r.trash)); libChanged(); };
  }
}

/* ---- sessions */
async function libSessions(){
  const all = await libApi("/sessions"), name = c => c && c !== "general" ? cname(c) : "–";
  const q = (LIB.f.sq || "").toLowerCase(), list = all.filter(s => !q || `${s.title} ${name(s.course)} ${(s.agents || []).map(agentText).join(" ")}`.toLowerCase().includes(q));
  $("#libBody").innerHTML = `<div class="libbar"><input id="lqs" class="libin" placeholder="Find a session, subject or agent…" value="${esc(LIB.f.sq || "")}"><span class="muted" id="lsn"></span><button class="btn" id="lsdel" disabled>🗑 Delete</button></div>
    <table class="libt"><thead><tr><th><input type="checkbox" id="lall" aria-label="Select all"></th><th>Session</th><th>Subject</th><th>Agent and model</th><th>Messages</th><th>Facts</th><th>Last used</th><th>Size</th><th></th></tr></thead><tbody>
    ${list.map(s => `<tr><td><input type="checkbox" data-id="${esc(s.id)}" data-facts="${s.facts}" aria-label="Select"></td><td class="nm"><a data-open="${esc(s.id)}"><bdi>${mathTitle(s.title)}</bdi></a></td>
      <td><select data-sub="${esc(s.id)}" aria-label="Subject">${subjOpts("No subject", s.course).replace(/<option value="general"[^]*?<\/option>/, "")}</select></td>
      <td>${(s.agents || []).map(x => `<div>${esc(agentText(x))}</div>`).join("") || `<span class="muted" title="Recorded from this version on">not recorded</span>`}</td>
      <td>${s.turns ?? "–"}</td><td>${s.facts}</td><td>${fmtDay(s.last_active)}</td><td>${fmtSize(s.size)}</td><td class="act"><button class="lnkb" data-ren="${esc(s.id)}" aria-label="Rename">✎</button></td></tr>`).join("")}</tbody></table>`;
  const B_ = $("#libBody"), boxes = [...B_.querySelectorAll("input[data-id]")], picked = () => boxes.filter(b => b.checked);
  const upd = () => { const n = picked().length; $("#lsn").textContent = n ? `${n} selected` : plural(list.length, "session"); $("#lsdel").disabled = !n; }; upd();
  boxes.forEach(b => b.onchange = upd); $("#lall").onchange = e => { boxes.forEach(b => b.checked = e.target.checked); upd(); };
  $("#lsdel").onclick = () => deleteSessions(picked().map(b => b.dataset.id));
  searchBox("#lqs", v => { LIB.f.sq = v; return libSessions(); });
  B_.querySelectorAll("[data-open]").forEach(a => a.onclick = () => { closeLibrary(); openSession(a.dataset.open); });
  B_.querySelectorAll("[data-sub]").forEach(sl => sl.onchange = async () => { await moveSession(sl.dataset.sub, sl.value || "general"); libChanged(); });
  B_.querySelectorAll("[data-ren]").forEach(b => b.onclick = async () => { const s = list.find(x => x.id === b.dataset.ren), t = await askText("Rename session", s.title);
    if (t){ await libApi("/sessions", { action:"rename", ids:[s.id], title:t }); libChanged(); } });
}
function searchBox(sel, apply){  // filter as you type, keeping the cursor where it was
  let t; $(sel).oninput = e => { clearTimeout(t); t = setTimeout(async () => { const v = e.target.value; await apply(v); const i = $(sel); if (i){ i.focus(); i.setSelectionRange(v.length, v.length); } }, 220); };
}

/* ---- memory */
const MTYPE = { fact:"● Fact", concept:"■ Concept", misconception:"▲ Mistake", source:"▪ Source", exam:"★ Deadline" };
async function libMemory(){
  LIB.mem = LIB.mem || await libApi("/memory");
  const f = LIB.f, q = f.q.toLowerCase(), W = { solid:3, learning:2, shaky:1 };
  let list = LIB.mem.filter(m => (!f.type || m.type === f.type) && (!q || `${m.text} ${m.origin}`.toLowerCase().includes(q))
    && (!f.subject || (f.subject === "general" ? !m.subjects.length || m.subjects.includes("general") : m.subjects.includes(f.subject)))
    && (!f.show || (f.show === "untested" ? !m.status && ["fact","concept"].includes(m.type) : f.show === "loose" ? !m.links : f.show === "nosub" ? !m.subjects.length : m.status === f.show)));
  if (f.sort === "old") list = [...list].reverse(); if (f.sort === "weak") list = [...list].sort((a, b) => (W[a.status] || 0) - (W[b.status] || 0)); if (f.sort === "az") list = [...list].sort((a, b) => a.text.localeCompare(b.text));
  const opt = (v, l, cur) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`, ids = new Set(list.map(m => m.id));
  LIB.sel.forEach(i => { if (!ids.has(i)) LIB.sel.delete(i); });
  $("#libBody").innerHTML = `<div class="libbar"><input id="lq" class="libin" placeholder="Search your memory…" value="${esc(f.q)}">
      <select id="lt" aria-label="Kind">${opt("", "All kinds", f.type)}${Object.entries(MTYPE).map(([k, l]) => opt(k, l, f.type)).join("")}</select>
      <select id="lsu" aria-label="Subject">${subjOpts("All subjects", f.subject)}</select>
      <select id="lsh" aria-label="Show">${[["","Everything"],["untested","Not tested yet"],["shaky","Shaky"],["learning","Learning"],["solid","Solid"],["loose","Not linked to anything"],["nosub","Not tied to a subject"]].map(([v, l]) => opt(v, l, f.show)).join("")}</select>
      <select id="lso" aria-label="Sort">${[["new","Newest first"],["old","Oldest first"],["weak","Weakest first"],["az","A to Z"]].map(([v, l]) => opt(v, l, f.sort)).join("")}</select></div>
    <div class="libbar"><label><input type="checkbox" id="lall"> Select all ${list.length}</label><span class="muted" id="lmn"></span><select id="lmv" aria-label="Move facts">${subjOpts("Move facts to…")}</select><button class="btn" id="lmdel" disabled>🗑 Delete selected</button></div>
    <div class="libmem">${list.slice(0, LIB.shown).map(m => `<div class="mrow"><input type="checkbox" data-id="${esc(m.id)}" ${LIB.sel.has(m.id) ? "checked" : ""} aria-label="Select"><div><div class="md">${renderMd(m.text)}</div>
      <div class="meta"><span>${MTYPE[m.type]}</span>${m.status ? `<span style="color:${MCOL[m.status]}">${m.status}</span>` : ""}${m.subjects.map(s => `<span>${own(cname(s))}</span>`).join("")}${m.origin ? `<span>from ${own(m.origin)}</span>` : ""}${m.created ? `<span>${fmtDay(m.created)}</span>` : ""}<span>${plural(m.links, "link")}</span></div></div>
      <button class="lnkb" data-see="${esc(m.id)}" title="See it in the brain">🧠</button><button class="lnkb" data-del="${esc(m.id)}" aria-label="Delete">🗑</button></div>`).join("") || `<p class="muted">Nothing matches.</p>`}</div>
    ${list.length > LIB.shown ? `<button class="btn" id="lmore">Show more (${list.length - LIB.shown})</button>` : ""}`;
  const upd = () => { $("#lmn").textContent = LIB.sel.size ? `${LIB.sel.size} selected` : ""; $("#lmdel").disabled = !LIB.sel.size; $("#lall").checked = list.length > 0 && LIB.sel.size === list.length; }; upd();
  searchBox("#lq", v => { f.q = v; LIB.shown = 150; return libMemory(); });
  for (const [id, k] of [["lt","type"],["lsu","subject"],["lsh","show"],["lso","sort"]]) $("#" + id).onchange = e => { f[k] = e.target.value; LIB.shown = 150; libMemory(); };
  $("#lall").onchange = e => { list.forEach(m => e.target.checked ? LIB.sel.add(m.id) : LIB.sel.delete(m.id)); $("#libBody").querySelectorAll("input[data-id]").forEach(b => b.checked = e.target.checked); upd(); };
  $("#libBody").querySelectorAll("input[data-id]").forEach(b => b.onchange = () => { b.checked ? LIB.sel.add(b.dataset.id) : LIB.sel.delete(b.dataset.id); upd(); });
  $("#libBody").querySelectorAll("[data-del]").forEach(b => b.onclick = () => deleteMemories([b.dataset.del]));
  $("#libBody").querySelectorAll("[data-see]").forEach(b => b.onclick = () => { closeLibrary(); openBrain({ all:true, focus:b.dataset.see }); });
  $("#lmdel").onclick = () => deleteMemories([...LIB.sel]);
  $("#lmv").onchange = async e => { const to = e.target.value, facts = [...LIB.sel].filter(i => i.startsWith("fact:")).map(i => i.slice(5)); e.target.value = "";
    if (!to || !facts.length) return toast("Select some facts first");
    if (to === "general") for (const s of new Set(LIB.mem.filter(m => LIB.sel.has(m.id)).flatMap(m => m.subjects))) await setFactCourses(facts, "remove", null, s); else await setFactCourses(facts, "move", to);
    toast(`Moved ${plural(facts.length, "fact")}`); LIB.sel.clear(); libChanged(); };
  if ($("#lmore")) $("#lmore").onclick = () => { LIB.shown += 300; libMemory(); };
}

/* ---- agents */
async function libAgents(){
  const d = await libApi("/agents"), s = d.settings, bk = s.brain_agent && s.brain_agent !== "same" ? s.brain_agent : s.agent, here = (state.st || {}).agent_own ? state.st.agent_key : s.agent;
  const lab = (a, m) => (a.model_labels || {})[m] || m;
  $("#libBody").innerHTML = `<p class="muted">The agent is the program that runs your tutor. Your files, memory and progress stay the same whichever one you use.</p><div class="libag">${d.agents.map(a => {
    const roles = [a.key === s.agent && "default tutor", a.key === here && "this conversation", a.key === bk && "saves knowledge in the background"].filter(Boolean);
    const model = a.key === s.agent && s.model ? s.model : a.key === "openai-compatible" ? s.openai_compatible.model : a.default_model;
    return `<div class="agc ${a.ready ? "" : "off"}"><div class="libh"><h3><span class="dot ${a.ready ? "ok" : ""}"></span>${esc(a.label)}</h3><span class="muted">${a.ready ? "ready" : "not set up"}</span></div>
      <dl><dt>Type</dt><dd>${esc(a.type)}</dd><dt>Uses</dt><dd>${esc(a.plan)}</dd><dt>Model</dt><dd>${model ? esc(lab(a, model)) : "the agent's own default"}</dd>
      ${a.models.length ? `<dt>Can also run</dt><dd>${a.models.filter(m => m !== model).map(m => esc(lab(a, m).split(" · ")[0])).join(", ") || "–"}</dd>` : ""}
      <dt>Used in</dt><dd>${a.used_in ? `${plural(a.used_in, "session")}${a.used_models.length ? ` (${esc(a.used_models.join(", "))})` : ""}` : "no recorded sessions"}</dd><dt>Status</dt><dd>${esc(a.detail)}</dd></dl>
      ${a.ready && ["claude-code", "codex"].includes(a.key) ? `<div data-use="${a.key}" style="margin-top:10px"></div>` : ""}
      ${roles.map(r => `<span class="tag">${r}</span>`).join("")}</div>`; }).join("")}</div><button class="btn" id="lags">⚙ Change the default agent and settings</button>`;
  $("#lags").onclick = openAgents;
  $("#libBody").querySelectorAll("[data-use]").forEach(async x => { try { x.innerHTML = usageHtml((await (await fetch("/api/usage?agent=" + x.dataset.use)).json()).limits); } catch (_) {} });
}

/* ---- trash */
async function libTrash(){
  const list = await libApi("/trash"), K = { memory:"🧠 Memory", file:"📄 File", session:"💬 Session", subject:"📁 Subject" };
  $("#libBody").innerHTML = `<div class="libbar"><span class="muted" style="flex:1">Deleted things stay here until you empty the trash.</span>${list.length ? `<button class="btn danger" id="lemp">Empty the trash</button>` : ""}</div>
    ${list.length ? `<table class="libt"><thead><tr><th>What</th><th>Kind</th><th>Deleted</th><th>Size</th><th></th></tr></thead><tbody>${list.map(m => `<tr><td class="nm">${esc(m.label)}</td><td>${K[m.kind] || esc(m.kind)}</td><td>${fmtDay(m.t)}</td><td>${fmtSize(m.size)}</td>
      <td class="act"><button class="btn" data-res="${esc(m.id)}">Restore</button><button class="lnkb" data-gone="${esc(m.id)}">Delete forever</button></td></tr>`).join("")}</tbody></table>` : `<p class="muted">The trash is empty.</p>`}`;
  const sure = (what, go) => askChoice(`Delete ${what} forever?`, "This can't be undone.", [["y", "Delete forever", ""]]).then(k => k && go());
  $("#libBody").querySelectorAll("[data-res]").forEach(b => b.onclick = async () => { const r = await libApi("/trash", { action:"restore", id:b.dataset.res }); toast(`Restored “${r.label.slice(0, 60)}”`); libChanged(); });
  $("#libBody").querySelectorAll("[data-gone]").forEach(b => b.onclick = () => sure("this", async () => { await libApi("/trash", { action:"empty", ids:[b.dataset.gone] }); libChanged(); }));
  if ($("#lemp")) $("#lemp").onclick = () => sure(plural(list.length, "item"), async () => { await libApi("/trash", { action:"empty" }); libChanged(); });
}
$("#libBtn").onclick = () => document.body.classList.contains("lib") ? closeLibrary() : openLibrary();
$("#libClose").onclick = closeLibrary;
$("#filesLink").onclick = () => openLibrary("subjects", (state.st || {}).course || "general");
$("#histAll").onclick = () => openLibrary("sessions");
$("#bManage").onclick = () => { const v = $("#bScope").value; LIB.f = { q:"", type:"", subject: v.startsWith("c:") ? v.slice(2) : "", show:"", sort:"new" }; openLibrary("memory"); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && document.body.classList.contains("lib") && !document.querySelector("dialog[open]")) closeLibrary(); });

/* ---- backup (Google Drive) ---- */
const bkApi = async (path = "", body) => {
  const r = await fetch("/api/backup" + path, body ? { method:"POST", headers:{ "Content-Type":"application/json" }, body: JSON.stringify(body) } : undefined);
  const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "That didn't work. Try again."); return d;
};
function askPassphrase(title, sub, confirm){  // resolves to the text, or null
  return new Promise(ok => {
    const d = $("#courseDlg"); let out = null;
    $("#cdTitle").textContent = title; $("#cdSub").textContent = sub;
    $("#cdOpts").innerHTML = `<form style="display:grid;gap:8px"><input class="libin" type="password" autocomplete="off" aria-label="Passphrase" placeholder="Passphrase">${confirm ? `<input class="libin" type="password" autocomplete="off" aria-label="Passphrase again" placeholder="Type it again">` : ""}<span class="muted" role="status"></span><button class="btn primary">Continue</button></form>`;
    const [a, b] = $("#cdOpts").querySelectorAll("input");
    $("#cdOpts form").onsubmit = e => { e.preventDefault(); const say = m => $("#cdOpts form .muted").textContent = m;
      if (confirm && a.value.length < 8) return say("Use at least 8 characters."); if (confirm && a.value !== b.value) return say("They don't match."); out = a.value; d.close(); };
    $("#cdCancel").onclick = () => d.close(); d.onclose = () => { $("#cdOpts").innerHTML = ""; ok(out); }; d.showModal(); a.focus();
  });
}
async function libBackup(){
  const el = $("#libBody"), s = await bkApi(), here = () => LIB.tab === "backup" && document.body.classList.contains("lib");
  if (!here()) return;
  const act = (id, fn) => { const b = $(id); if (b) b.onclick = async () => { b.disabled = true; try { await fn(); } catch (e){ toast("⚠ " + e.message); } if (here()) libBackup(); }; };
  if (s.restore_waiting){
    el.innerHTML = `<h3>Your backup is ready to restore</h3><p>Close UniHarness and start it again to finish. What you have now is moved to a <code>before-restore</code> folder inside your data folder, not deleted.</p><button class="btn" id="bkNoRestore">Don't restore</button>`;
    return act("#bkNoRestore", () => bkApi("/cancel-restore", {}));
  }
  if (!s.connected){
    el.innerHTML = `<h3>Back up to Google Drive</h3><p>Saves your subjects, sessions, memory and progress to your own Drive once a week while UniHarness is open. Each backup replaces the previous one, which goes to Drive's trash. It can only see files it creates there. Sign-ins and API keys are never included.</p>
      ${s.available ? `<button class="btn primary" id="bkGo">${s.signing_in ? "Open Google's page again" : "Connect Google Drive"}</button>${s.signing_in ? ` <button class="btn" id="bkStop">Cancel</button><p class="muted" role="status">Finish in the tab that opened. This page updates by itself.</p>` : ""}`
        : `<p class="muted">Google Drive isn't set up in this copy of UniHarness yet. You can still back up to a folder with <code>scripts/backup.sh</code>.</p>`}
      ${s.signin_error || s.error ? `<p style="color:var(--bad)">${esc(s.signin_error || s.error)}</p>` : ""}`;
    if ($("#bkGo")) $("#bkGo").onclick = async () => {
      const w = window.open("", "_blank");  // opened by the click itself, so it isn't blocked as a pop-up
      try { const { url } = await bkApi("/connect", {}); if (w) w.location = url; else location.href = url; } catch (e){ if (w) w.close(); toast("⚠ " + e.message); }
      libBackup();
    };
    act("#bkStop", () => bkApi("/cancel", {}));
    if (s.signing_in) setTimeout(() => { if (here()) bkApi().then(n => { if (!n.signing_in) libBackup(); else setTimeout(() => here() && libBackup(), 1500); }); }, 1500);
    return;
  }
  el.innerHTML = `<h3>Google Drive${s.account ? ` · ${esc(s.account)}` : ""}</h3>
    <p role="status">${s.doing ? esc(s.doing) : s.last ? `Last backup: ${new Date(s.last * 1000).toLocaleString()} · ${fmtSize(s.size)}` : "No backup yet."}</p>
    ${s.error && !s.doing ? `<p style="color:var(--bad)">The last backup failed: ${esc(s.error)}</p>` : ""}
    <div class="libbar"><button class="btn primary" id="bkRun" ${s.doing ? "disabled" : ""}>Back up now</button>
      <label><input type="checkbox" id="bkAuto" ${s.auto ? "checked" : ""}> Every week while UniHarness is open</label></div>
    <p>${s.encrypted ? "🔒 Encrypted with your passphrase before upload." : "Not encrypted: anyone who can open your Drive can read it."} <button class="lnkb" id="bkPass">${s.encrypted ? "Change passphrase" : "Encrypt with a passphrase"}</button>${s.encrypted ? ` <button class="lnkb" id="bkPlain">Stop encrypting</button>` : ""}</p>
    <h3>Backups in your Drive</h3><div id="bkList" class="muted">Loading…</div>
    <p><button class="lnkb" id="bkOff">Disconnect Google Drive</button></p>`;
  $("#bkRun").onclick = async () => { $("#bkRun").disabled = true; el.querySelector("[role=status]").textContent = "Backing up…"; try { await bkApi("/run", {}); toast("Backed up"); } catch (e){ toast("⚠ " + e.message); } if (here()) libBackup(); };
  $("#bkAuto").onchange = e => bkApi("/auto", { on:e.target.checked }).catch(x => toast("⚠ " + x.message));
  act("#bkPass", async () => { const t = await askPassphrase("Encrypt your backups", "You'll need this passphrase to restore on another computer. If you lose it, nobody can open these backups. Backups already in Drive don't change.", true); if (t) await bkApi("/passphrase", { text:t }); });
  act("#bkPlain", () => bkApi("/passphrase", { text:"" }));
  act("#bkOff", async () => { if (await askChoice("Disconnect Google Drive?", "Weekly backups stop. The backups already in your Drive stay there.", [["yes", "Disconnect", ""]])) await bkApi("/disconnect", {}); });
  try {
    const list = await bkApi("/list"); if (!here() || !$("#bkList")) return;
    $("#bkList").className = ""; $("#bkList").innerHTML = list.length ? `<table class="libt"><thead><tr><th>Date</th><th>Size</th><th>From</th><th></th></tr></thead><tbody>${list.map((b, i) => `<tr><td class="nm">${b.encrypted ? "🔒 " : ""}${new Date(b.created).toLocaleString()}</td><td>${fmtSize(b.size)}</td><td>${b.here ? "This computer" : "Another copy"}</td><td class="act"><button class="btn" data-bk="${i}">Restore</button></td></tr>`).join("")}</tbody></table>` : `<p class="muted">None yet.</p>`;
    $("#bkList").querySelectorAll("[data-bk]").forEach(x => x.onclick = async () => {
      const b = list[+x.dataset.bk];
      if (!await askChoice("Restore this backup?", "It replaces your subjects, sessions and memory the next time UniHarness starts. What you have now is kept in a separate folder.", [["yes", "Restore", new Date(b.created).toLocaleString()]])) return;
      const go = p => bkApi("/restore", { id:b.id, passphrase:p });
      try {
        toast("Downloading…");
        try { await go(""); } catch (e){ if (!/passphrase/i.test(e.message)) throw e; const p = await askPassphrase("Passphrase for this backup", "The one you chose when it was made.", false); if (!p) return; await go(p); }
      } catch (e){ toast("⚠ " + e.message); }
      libBackup();
    });
  } catch (e){ if ($("#bkList")) $("#bkList").textContent = e.message; }
}
// a backup that stopped working must not stay quiet
bkApi().then(s => { if (s.error) toast("⚠ Backup: " + s.error, ["Open", () => openLibrary("backup")]); }).catch(() => {});
