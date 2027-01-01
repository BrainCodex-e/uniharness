/* Syllabus. Existing course data keeps its unit IDs and saved progress. */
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
    box.innerHTML = `<p>Build a syllabus from your goals and course materials.</p>
      <button class="btn primary" id="cmDraw">Build syllabus</button>${kind}`;
    $("#cmDraw").onclick = () => askInCourse("Build a syllabus for this subject using my goals and course materials.");
  } else {
    const by = Object.fromEntries(m.units.map(u => [u.id, u]));
    box.innerHTML = `<div class="pp-goal">${own(m.goal)}</div>
      <div class="cwrap"><div class="cscroll"><ol class="studylist">${m.order.map(id => `<li>
        <button class="cunit ${id === CMAP.sel ? "sel" : ""}" data-u="${esc(id)}" aria-pressed="${id === CMAP.sel}">
          <b>${own(by[id].title)}</b><small>${UNIT_LABEL[by[id].status]}</small>
        </button></li>`).join("")}</ol></div><div id="cmUnit"></div></div>${kind}`;
    box.querySelectorAll(".cunit").forEach(b => b.onclick = () => {
      CMAP.sel = b.dataset.u;
      box.querySelectorAll(".cunit").forEach(item => {
        item.classList.toggle("sel", item === b);
        item.setAttribute("aria-pressed", item === b);
      });
      drawUnit(by[CMAP.sel], by);
    });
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
