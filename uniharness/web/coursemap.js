/* 🧭 Course map: the whole subject as units, in the order they build on each other. Uses helpers from index.html and library.js. */
const CMAP = { slug:null, d:null, sel:null };
const UNIT_LABEL = { mastered:"mastered", learned:"learned", current:"you are here", started:"started", ready:"up next", later:"later" };
const KIND_LABEL = { language:"Language: say it yourself", engineering:"Engineering, science, maths: solve a hard problem", other:"Anything else: use it on a new case" };

async function openCourseMap(slug){
  const r = await fetch(`/api/courses/${encodeURIComponent(slug)}/map`); if (!r.ok) return toast("⚠ That didn't work");
  if (CMAP.slug !== slug) CMAP.sel = null;
  CMAP.slug = slug; CMAP.d = await r.json();
  const m = CMAP.d.map; if (m && !m.units.some(u => u.id === CMAP.sel)) CMAP.sel = m.current || m.next;
  if (!$("#cmapDlg").open) $("#cmapDlg").showModal();
  drawCourseMap();
  const at = $("#cmapDlg .cunit.sel"); if (at) at.scrollIntoView({ block:"center", inline:"center" });
}
async function askInCourse(text){  // the tutor does the work, in a chat of that subject
  const slug = CMAP.slug; $("#cmapDlg").close(); closeLibrary(); closeBrain();
  if ((state.st || {}).course !== slug) await newSession(slug);
  send(text);
}
function drawCourseMap(){
  const { d } = CMAP, m = d.map, box = $("#cmapBody");
  const kind = `<label class="ckind"><span>What proves you've mastered it</span> <select id="cmKind">${d.kind ? "" : `<option value="">Not chosen yet</option>`}${Object.entries(KIND_LABEL).map(([k, l]) => `<option value="${k}" ${k === d.kind ? "selected" : ""}>${l}</option>`).join("")}</select></label>`;
  $("#cmapName").innerHTML = own(d.name);
  if (!m){
    box.innerHTML = `<p>This subject has no course map yet. The tutor draws one after a few opening questions: every unit the subject needs, and the order to learn them in.</p>
      <button class="btn primary" id="cmDraw">Draw the course map</button>${kind}`;
    $("#cmDraw").onclick = () => askInCourse("Draw the course map for this subject.");
  } else {
    const by = Object.fromEntries(m.units.map(u => [u.id, u])), edges = m.units.flatMap(u => u.prereqs.map(p => [p, u.id]));
    const { rows } = layoutPlan({ nodes:m.units, edges, order:m.order, goal_id:null });
    const W = 158, H = 62, GX = 14, GY = 34, wide = Math.max(...rows.map(r => r.length)) * (W + GX) - GX, high = rows.length * (H + GY) - GY, at = {};
    rows.forEach((r, l) => { const x0 = (wide - (r.length * (W + GX) - GX)) / 2; r.forEach((id, k) => at[id] = { x:x0 + k * (W + GX), y:l * (H + GY) }); });  // the start on top
    const lines = edges.map(([a, b]) => { const x1 = at[a].x + W / 2, y1 = at[a].y + H, x2 = at[b].x + W / 2, y2 = at[b].y - 3, my = (y1 + y2) / 2, ok = !!by[a].learned_at;
      return `<path d="M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}" fill="none" stroke="${ok ? "var(--accent)" : "var(--faint)"}" stroke-opacity="${ok ? .7 : .45}" stroke-width="1.4"/>`; }).join("");
    const units = m.units.map(u => `<button class="cunit ${u.status}${u.id === CMAP.sel ? " sel" : ""}" data-u="${esc(u.id)}" aria-pressed="${u.id === CMAP.sel}" style="left:${at[u.id].x}px;top:${at[u.id].y}px;width:${W}px;height:${H}px">
      <b>${own(u.title)}</b><small>${UNIT_LABEL[u.status]}</small>${u.total && ["current", "started"].includes(u.status) ? `<i style="width:${100 * u.done / u.total}%"></i>` : ""}</button>`).join("");
    box.innerHTML = `<div class="pp-goal">🎯 ${own(m.goal)}</div>
      <div class="muted"><span>${m.learned} of ${m.total} units learned</span> · <span>${m.mastered} mastered</span></div>
      <div class="bar"><i style="width:${100 * m.learned / m.total}%"></i></div>
      <div class="cwrap"><div class="cscroll" dir="ltr"><div class="cplane" style="width:${wide}px;height:${high}px"><svg width="${wide}" height="${high}" aria-hidden="true">${lines}</svg>${units}</div></div><div id="cmUnit"></div></div>${kind}`;
    box.querySelectorAll(".cunit").forEach(b => b.onclick = () => { const s = box.querySelector(".cscroll"), x = s.scrollLeft, y = s.scrollTop; CMAP.sel = b.dataset.u; drawCourseMap();
      const n = $("#cmapBody .cscroll"); n.scrollLeft = x; n.scrollTop = y; $("#cmapBody .cunit.sel").focus({ preventScroll:true }); });
    if (by[CMAP.sel]) drawUnit(by[CMAP.sel], by);
  }
  $("#cmKind").onchange = async e => { if (!e.target.value) return;
    const r = await fetch(`/api/courses/${encodeURIComponent(CMAP.slug)}/kind`, { method:"POST", headers:{ "Content-Type":"application/json" }, body: JSON.stringify({ kind:e.target.value }) });
    if (!r.ok) return toast("⚠ That didn't work"); CMAP.d = await r.json(); drawCourseMap(); };
}
function drawUnit(u, by){
  const due = u.next_review && u.next_review * 1000 <= Date.now(), go = { current:"Continue", started:"Continue" }[u.status] || (u.learned_at ? "Go over it again" : "Start this unit");
  $("#cmUnit").innerHTML = `<h4>${own(u.title)}</h4><div class="muted"><span>${UNIT_LABEL[u.status]}</span>${u.quick && !u.learned_at ? ` · <span>quick pass</span>` : ""}</div>
    <p>${own(u.goal)}</p>
    ${u.prereqs.length ? `<div><span class="muted">Builds on:</span> ${u.prereqs.map(p => own(by[p].title)).join(", ")}</div>` : ""}
    ${u.next_review ? `<div>${due ? `<span>Time to review it</span>` : `<span class="muted">Next review:</span> <bdi>${esc(fmtDay(u.next_review))}</bdi>`}</div>` : ""}
    ${u.steps.length ? `<ul class="csteps">${u.steps.map(s => `<li>${own(s.title)} <span class="lv ${s.level || ""}">${s.held ? "you know it" : LEVEL_LABEL[s.level] || "not started"}</span></li>`).join("")}</ul>` : ""}
    <button class="btn primary" id="cmGo">${go}</button>`;
  $("#cmGo").onclick = () => askInCourse(u.learned_at ? `Let's go over the unit "${u.title}" again.` : `Let's work on the unit "${u.title}".`);
}
$("#cmapClose").onclick = () => $("#cmapDlg").close();
$("#cmapLink").onclick = () => openCourseMap(state.st.course);
$("#bCourse").onclick = () => openCourseMap($("#bScope").value.slice(2));
window.addEventListener("uilang", () => { if ((state.st || {}).plan) renderPlan(); });
