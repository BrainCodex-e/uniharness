/* First-run setup: connect an agent, then say how you like to learn. Also the "How I like to learn" form. */
(() => {
  const SU = { d:null, pick:null, login:null, poll:0, only:false };
  const dlg = $("#setupDlg"), body = $("#suBody");
  const PLAN = { "claude-code":"Use your Claude subscription", codex:"Use your ChatGPT subscription", gemini:"Use your Google account" };
  const INSTALL = { codex:"npm install -g @openai/codex", gemini:"npm install -g @google/gemini-cli" };

  async function api(path, method = "GET", data){
    const r = await fetch("/api/setup" + path, { method, ...(data ? { headers:{ "Content-Type":"application/json" }, body:JSON.stringify(data) } : {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "Something went wrong. Try again.");
    return d;
  }
  const usable = a => a.installed && a.signed_in !== false && a.ready;

  /* ---- step 1: connect an agent ---- */
  function agentCard(a){
    const on = usable(a), L = SU.login && SU.login.kind === a.key ? SU.login : null;
    const line = !a.installed ? "Not installed on this computer" : a.signed_in ? `Signed in${a.account ? ` as ${esc(a.account)}` : ""}`
      : a.signed_in === false ? "Not signed in" : "Installed";
    const btn = L ? `<button class="btn" data-cancel="${a.key}">Cancel</button>`
      : on ? `<button class="btn ${SU.pick === a.key ? "primary" : ""}" data-pick="${a.key}" aria-pressed="${SU.pick === a.key}">${SU.pick === a.key ? "Selected ✓" : "Use this"}</button>`
      : a.installed ? `<button class="btn primary" data-login="${a.key}">Sign in</button>`
      : `<button class="btn" data-recheck>Check again</button>`;
    let more = "";
    if (L) more = `<div class="sumore" role="status">Finish in the browser window that opened. This page updates by itself.
      ${L.url ? `<br>Nothing opened? <a href="${esc(L.url)}" target="_blank" rel="noopener">Open the sign-in page</a>` : ""}
      ${L.wants_code ? `<div class="codein"><input id="suCode" autocomplete="off" aria-label="Code from the sign-in page" placeholder="If the page shows a code, paste it here"><button class="btn" data-code="${a.key}">Submit</button></div>` : ""}
      ${L.msg ? `<div class="err">${esc(L.msg)}</div>` : ""}</div>`;
    else if (!a.installed) more = `<div class="sumore">Run this in a terminal (it needs <a href="https://nodejs.org" target="_blank" rel="noopener">Node.js</a>), then check again:<br><code>${esc(INSTALL[a.key] || a.detail)}</code></div>`;
    else if (a.key === "gemini") more = `<div class="sumore">Gemini signs in from a terminal: run <code>gemini</code> once and choose your Google account.</div>`;
    if (SU.err && SU.err.kind === a.key && !L) more += `<div class="sumore"><div class="err">${esc(SU.err.msg)}</div></div>`;
    return `<div class="suopt ${SU.pick === a.key && on ? "sel" : ""}"><div class="suhead"><div><b>${esc(a.label)}</b> <span class="muted">· ${PLAN[a.key]}</span>
      <small class="${a.signed_in ? "ok" : ""}">${line}</small></div>${btn}</div>${more}</div>`;
  }
  function stepAgent(msg = ""){
    const code = $("#suCode") ? $("#suCode").value : "", typing = document.activeElement && document.activeElement.id === "suCode";
    const cur = SU.d.current, other = cur && !SU.d.agents.some(a => a.key === cur.key) && cur.ready;
    body.innerHTML = `<h2 id="suTitle">Connect your AI account</h2>
      <p class="lead">UniHarness teaches through an AI plan you already have. Sign in to one to start. Your password stays with the provider; UniHarness never sees it.</p>
      ${SU.d.agents.map(agentCard).join("")}
      <button class="sulink" data-other>Use a local model or an API key instead</button>${other ? ` <span class="muted">· using ${esc(cur.label)}</span>` : ""}
      <div class="row"><button class="btn" data-skip>Not now</button><span><span class="muted" role="status" id="suMsg">${esc(msg)}</span>
      <button class="btn primary" data-next ${SU.pick || other ? "" : "disabled"}>Continue</button></span></div>`;
    if ($("#suCode")){ $("#suCode").value = code; if (typing) $("#suCode").focus(); }
  }
  async function refresh(){
    SU.d = await api("");
    const ok = SU.d.agents.filter(usable);
    if (!ok.some(a => a.key === SU.pick)) SU.pick = null;
    // preselect only an account we know is signed in
    if (!SU.pick) SU.pick = (ok.find(a => a.key === SU.d.agent && a.signed_in) || (SU.d.current && SU.d.current.ready && !ok.some(a => a.key === SU.d.agent) ? null : ok.find(a => a.signed_in)) || {}).key || null;
  }
  async function signIn(kind){
    SU.err = null;
    try { SU.login = { kind, ...(await api(`/login/${kind}`, "POST")) }; }
    catch (e){ SU.err = { kind, msg:e.message }; return stepAgent(); }
    stepAgent(); clearInterval(SU.poll);
    SU.poll = setInterval(async () => {
      let s; try { s = await api(`/login/${kind}`); } catch (_) { return; }
      if (!SU.login || SU.login.kind !== kind) return;
      if (s.running && !s.agent.signed_in){
        if (s.url !== SU.login.url || s.wants_code !== SU.login.wants_code){ Object.assign(SU.login, s); stepAgent(); }
        return;
      }
      clearInterval(SU.poll); SU.login = null;
      if (s.agent.signed_in) SU.pick = kind; else SU.err = { kind, msg:s.error || "The sign-in didn't finish. Try again." };
      await refresh(); if (dlg.open) stepAgent();
    }, 1500);
  }
  async function stopLogin(){
    clearInterval(SU.poll); const L = SU.login; SU.login = null;
    if (L) await api(`/login/${L.kind}`, "DELETE").catch(() => {});
  }
  async function useAgent(){
    const a = SU.d.agents.find(x => x.key === SU.pick);
    if (!a) return stepProfile();  // a local model or API key, already chosen in the agent settings
    const next = body.querySelector("[data-next]"); next.disabled = true;
    $("#suMsg").textContent = "Connecting…";
    const fail = m => { SU.err = { kind:a.key, msg:m }; stepAgent(); };
    if (SU.d.agent !== a.key){  // a model name belongs to one agent, so don't carry it over
      const r = await fetch("/api/agents", { method:"PUT", headers:{ "Content-Type":"application/json" }, body:JSON.stringify({ agent:a.key, model:"" }) });
      const d = await r.json().catch(() => ({})); if (!r.ok || !d.ok) return fail(d.error || d.detail || "Couldn't switch to it.");
      SU.d.agent = a.key;
    }
    if (a.signed_in !== true){
      $("#suMsg").textContent = "Checking that it answers…";
      const t = await api("/test", "POST").catch(e => ({ ok:false, error:e.message })); if (!t.ok) return fail(t.error);
    }
    if (state.sid) try { applyState((await (await fetch(`/api/sessions/${state.sid}`)).json()).state); } catch (_) {}
    stepProfile();
  }

  /* ---- step 2: the learner ---- */
  function stepProfile(){
    const p = SU.d.profile, langs = { auto:"The language I write in", English:"English", Hebrew:"Hebrew" };
    if (!(p.language in langs)) langs[p.language] = p.language;
    body.innerHTML = `<h2 id="suTitle">How do you like to learn?</h2>
      <p class="lead">${SU.only ? "Changes apply from your next message." : "All optional. You can change it later in the sidebar."}</p>
      <label class="sufield">Name<input id="suName" value="${esc(p.name)}" placeholder="What the tutor should call you"></label>
      <label class="sufield">What you study<input id="suDegree" value="${esc(p.degree)}" placeholder="Biology, law, electrical engineering…"></label>
      <label class="sufield">Answer in<select id="suLang">${Object.entries(langs).map(([k, v]) => `<option value="${esc(k)}" ${k === p.language ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <label class="sufield">What helps you learn<textarea id="suAbout" rows="3" style="font-family:inherit" placeholder="I learn best from worked examples and diagrams.">${esc(p.about_me)}</textarea></label>
      <label class="sucheck"><input type="checkbox" id="suAtt" ${p.attention ? "checked" : ""}><span>Short steps, one question at a time, and break reminders</span></label>
      ${SU.only ? `<button class="sulink" data-file>Edit every setting (profile.yaml)</button>`
        : `<p class="muted" style="margin:12px 0 0">Saved only on this computer, in <code style="overflow-wrap:anywhere">${esc(SU.d.data_dir)}</code>. What you send in a chat, and this profile, go to the AI you connected.</p>`}
      <div class="row">${SU.only ? `<button class="btn" data-close>Cancel</button>` : `<button class="btn" data-back>Back</button>`}<span><span class="muted" role="status" id="suMsg"></span>
      <button class="btn primary" data-save>${SU.only ? "Save" : "Start learning"}</button></span></div>`;
  }
  async function saveProfile(){
    try {
      await api("/profile", "PUT", { name:$("#suName").value, degree:$("#suDegree").value, language:$("#suLang").value, about_me:$("#suAbout").value, attention:$("#suAtt").checked });
      if (!SU.only) await api("/done", "POST");
      dlg.close(); $("#input").focus();
    } catch (e){ $("#suMsg").textContent = "⚠ " + e.message; }
  }

  body.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return; const D = b.dataset;
    if (D.login) signIn(D.login);
    else if (D.pick){ SU.pick = D.pick; SU.err = null; stepAgent(); }
    else if (D.cancel){ await stopLogin(); stepAgent(); }
    else if (D.code){ try { await api(`/login/${D.code}/code`, "POST", { code:$("#suCode").value }); $("#suCode").value = ""; SU.login.msg = ""; } catch (x){ SU.login.msg = x.message; } stepAgent(); }
    else if ("recheck" in D){ await refresh(); stepAgent(); }
    else if ("next" in D) useAgent();
    else if ("back" in D){ await refresh(); stepAgent(); }
    else if ("save" in D) saveProfile();
    else if ("file" in D){ dlg.close(); openProfileFile(); }
    else if ("other" in D){
      await stopLogin(); dlg.close(); await openAgents();
      $("#agentDlg").addEventListener("close", () => openSetup(), { once:true });
    }
    else if ("skip" in D){ if (SU.d.current.ready) api("/done", "POST").catch(() => {}); dlg.close(); }  // not connected yet: ask again next time
    else if ("close" in D) dlg.close();
  });
  dlg.addEventListener("close", () => { stopLogin(); });

  async function openSetup(){ SU.only = false; SU.err = null; SU.pick = null; await refresh(); stepAgent(); if (!dlg.open) dlg.showModal(); }
  $("#profileBtn").onclick = async () => { SU.only = true; SU.d = await api(""); stepProfile(); dlg.showModal(); };

  (async () => {
    const d = await api(""); if (!d.managed) return;
    if (!d.done || !d.current.ready) openSetup();
  })().catch(() => {});
})();
