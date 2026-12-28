/* First-run setup: connect an agent, then say how you like to learn. Also the "How I like to learn" form. */
(() => {
  const SU = { d:null, pick:null, login:null, poll:0, only:false };
  const dlg = $("#setupDlg"), body = $("#suBody");
  const HE = {
    "Use your Claude subscription": "עם מנוי Claude שלך",
    "Use your ChatGPT subscription": "עם מנוי ChatGPT שלך",
    "Use your Google account": "עם חשבון Google שלך",
    "Something went wrong. Try again.": "משהו השתבש. אפשר לנסות שוב.",
    "Not installed on this computer": "לא מותקן במחשב הזה",
    "Signed in": "מחובר",
    "Not signed in": "לא מחובר",
    "Installed": "מותקן",
    "Cancel": "ביטול",
    "Selected ✓": "נבחר ✓",
    "Use this": "בחירה",
    "Sign in": "התחברות",
    "Check again": "בדיקה חוזרת",
    "Finish in the browser window that opened. This page updates by itself.": "יש לסיים את ההתחברות בחלון הדפדפן שנפתח. הדף הזה מתעדכן לבד.",
    "Nothing opened?": "לא נפתח כלום?",
    "Open the sign-in page": "פתיחת דף ההתחברות",
    "Code from the sign-in page": "קוד מדף ההתחברות",
    "If the page shows a code, paste it here": "אם מופיע קוד בדף, מדביקים אותו כאן",
    "Submit": "שליחה",
    "Run this in a terminal, then check again. It needs": "מריצים את הפקודה במסוף ואז בודקים שוב. נדרש",
    "Gemini signs in from a terminal: run this once and choose your Google account.": "ההתחברות ל-Gemini נעשית במסוף: מריצים את הפקודה פעם אחת ובוחרים חשבון Google.",
    "Connect your AI account": "חיבור חשבון ה-AI שלך",
    "UniHarness teaches through an AI plan you already have. Sign in to one to start. Your password stays with the provider; UniHarness never sees it.": "UniHarness מלמד בעזרת מנוי AI שכבר יש לך. כדי להתחיל, מתחברים לאחד מהם. הסיסמה נשארת אצל הספק, ו-UniHarness לא רואה אותה.",
    "Use a local model or an API key instead": "שימוש במודל מקומי או במפתח API",
    "using": "בשימוש:",
    "Not now": "לא עכשיו",
    "Continue": "המשך",
    "The sign-in didn't finish. Try again.": "ההתחברות לא הושלמה. אפשר לנסות שוב.",
    "Connecting…": "מתחבר…",
    "Couldn't switch to it.": "המעבר לא הצליח.",
    "Checking that it answers…": "בודק שמתקבלת תשובה…",
    "The language I write in": "השפה שבה אני כותב/ת",
    "English": "אנגלית",
    "Hebrew": "עברית",
    "Another language…": "שפה אחרת…",
    "Which language?": "איזו שפה?",
    "How do you like to learn?": "איך נוח לך ללמוד?",
    "Changes apply from your next message.": "השינויים יחולו מההודעה הבאה.",
    "All optional. Write in any language. You can change it later in the sidebar.": "הכול רשות. אפשר לכתוב בכל שפה, ולשנות אחר כך בסרגל הצד.",
    "Name": "שם",
    "What the tutor should call you": "איך המורה יפנה אליך",
    "What you study": "מה לומדים",
    "Biology, law, electrical engineering…": "ביולוגיה, משפטים, הנדסת חשמל…",
    "Answer in": "שפת התשובות",
    "What helps you learn": "מה עוזר לך ללמוד",
    "I learn best from worked examples and diagrams.": "הכי קל לי ללמוד מדוגמאות פתורות ומתרשימים.",
    "Short steps, one question at a time, and break reminders": "צעדים קצרים, שאלה אחת בכל פעם ותזכורות להפסקה",
    "Edit every setting (profile.yaml)": "עריכת כל ההגדרות (profile.yaml)",
    "Saved only on this computer, in": "נשמר רק במחשב הזה, בתיקייה",
    "What you send in a chat, and this profile, go to the AI you connected.": "מה שנשלח בצ'אט, וגם הפרופיל הזה, מגיעים ל-AI שחיברת.",
    "Back": "חזרה",
    "Save": "שמירה",
    "Start learning": "מתחילים ללמוד",
    "✨ Help me write this": "✨ עזרה בניסוח",
    "Think of something you learned well. What helped it click: an example, a picture, trying it yourself, or something else?": "נזכרים במשהו שהצלחת ללמוד היטב. מה עזר לזה להתבהר: דוגמה, ציור, התנסות עצמית או משהו אחר?",
    "Your answer, in any language": "התשובה שלך, בכל שפה",
    "Send": "שליחה",
    "Thinking…": "חושב…",
    "Use what we have": "להשתמש במה שיש",
    "Close": "סגירה",
    "The AI you connected asks a few short questions, then writes a draft for you to edit.": "ה-AI שחיברת ישאל כמה שאלות קצרות ויכתוב טיוטה שאפשר לערוך.",
    "Undo": "ביטול השינוי",
    "Draft added. Edit it as you like.": "הטיוטה נוספה. אפשר לערוך אותה.",
    "The AI didn't answer. Try again.": "ה-AI לא ענה. אפשר לנסות שוב.",
    "That doesn't look like the code from the sign-in page.": "זה לא נראה כמו הקוד מדף ההתחברות.",
    "The sign-in isn't running any more. Start it again.": "ההתחברות כבר לא פעילה. צריך להתחיל אותה מחדש.",
    "It didn't answer. Check that it's signed in, then try again.": "לא התקבלה תשובה. כדאי לבדוק שהחשבון מחובר ולנסות שוב."
  };
  let lang = UI.lang;  // one language for the whole app (i18n.js); this dialog brings its own words
  const t = s => (lang === "he" && HE[s]) || s, dir = () => lang === "he" ? "rtl" : "ltr";
  const side = v => v ? "auto" : dir();  // an empty field follows the page, a filled one follows its text
  const head = (title, lead) => { dlg.dir = dir(); dlg.lang = lang; return `<div class="sutop"><h2 id="suTitle">${t(title)}</h2><button class="btn" data-lang lang="${lang === "he" ? "en" : "he"}">${lang === "he" ? "English" : "עברית"}</button></div>
      <p class="lead">${t(lead)}</p>`; };
  const PLAN = { "claude-code":"Use your Claude subscription", codex:"Use your ChatGPT subscription", gemini:"Use your Google account" };
  const INSTALL = { codex:"npm install -g @openai/codex", gemini:"npm install -g @google/gemini-cli" };

  async function api(path, method = "GET", data){
    const r = await fetch("/api/setup" + path, { method, ...(data ? { headers:{ "Content-Type":"application/json" }, body:JSON.stringify(data) } : {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(t(typeof d.detail === "string" ? d.detail : "Something went wrong. Try again."));
    return d;
  }
  const usable = a => a.installed && a.signed_in !== false && a.ready;

  /* ---- step 1: connect an agent ---- */
  function agentCard(a){
    const on = usable(a), L = SU.login && SU.login.kind === a.key ? SU.login : null;
    const line = !a.installed ? t("Not installed on this computer") : a.signed_in ? `${t("Signed in")}${a.account ? ` · <bdi>${esc(a.account)}</bdi>` : ""}`
      : a.signed_in === false ? t("Not signed in") : t("Installed");
    const btn = L ? `<button class="btn" data-cancel="${a.key}">${t("Cancel")}</button>`
      : on ? `<button class="btn ${SU.pick === a.key ? "primary" : ""}" data-pick="${a.key}" aria-pressed="${SU.pick === a.key}">${SU.pick === a.key ? t("Selected ✓") : t("Use this")}</button>`
      : a.installed ? `<button class="btn primary" data-login="${a.key}">${t("Sign in")}</button>`
      : `<button class="btn" data-recheck>${t("Check again")}</button>`;
    let more = "";
    if (L) more = `<div class="sumore" role="status">${t("Finish in the browser window that opened. This page updates by itself.")}
      ${L.url ? `<br>${t("Nothing opened?")} <a href="${esc(L.url)}" target="_blank" rel="noopener">${t("Open the sign-in page")}</a>` : ""}
      ${L.wants_code ? `<div class="codein"><input id="suCode" autocomplete="off" dir="ltr" aria-label="${t("Code from the sign-in page")}" placeholder="${t("If the page shows a code, paste it here")}"><button class="btn" data-code="${a.key}">${t("Submit")}</button></div>` : ""}
      ${L.msg ? `<div class="err">${esc(L.msg)}</div>` : ""}</div>`;
    else if (!a.installed) more = `<div class="sumore">${t("Run this in a terminal, then check again. It needs")} <a href="https://nodejs.org" target="_blank" rel="noopener">Node.js</a>.<br><code dir="ltr">${esc(INSTALL[a.key] || a.detail)}</code></div>`;
    else if (a.key === "gemini") more = `<div class="sumore">${t("Gemini signs in from a terminal: run this once and choose your Google account.")}<br><code dir="ltr">gemini</code></div>`;
    if (SU.err && SU.err.kind === a.key && !L) more += `<div class="sumore"><div class="err">${esc(SU.err.msg)}</div></div>`;
    return `<div class="suopt ${SU.pick === a.key && on ? "sel" : ""}"><div class="suhead"><div><b>${esc(a.label)}</b> <span class="muted">· ${t(PLAN[a.key])}</span>
      <small class="${a.signed_in ? "ok" : ""}">${line}</small></div>${btn}</div>${more}</div>`;
  }
  function stepAgent(msg = ""){
    const code = $("#suCode") ? $("#suCode").value : "", typing = document.activeElement && document.activeElement.id === "suCode";
    const cur = SU.d.current, other = cur && !SU.d.agents.some(a => a.key === cur.key) && cur.ready;
    body.innerHTML = `${head("Connect your AI account", "UniHarness teaches through an AI plan you already have. Sign in to one to start. Your password stays with the provider; UniHarness never sees it.")}
      ${SU.d.agents.map(agentCard).join("")}
      <button class="sulink" data-other>${t("Use a local model or an API key instead")}</button>${other ? ` <span class="muted">· ${t("using")} ${esc(cur.label)}</span>` : ""}
      <div class="row"><button class="btn" data-skip>${t("Not now")}</button><span><span class="muted" role="status" id="suMsg">${esc(msg)}</span>
      <button class="btn primary" data-next ${SU.pick || other ? "" : "disabled"}>${t("Continue")}</button></span></div>`;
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
      if (s.agent.signed_in) SU.pick = kind; else SU.err = { kind, msg:s.error || t("The sign-in didn't finish. Try again.") };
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
    $("#suMsg").textContent = t("Connecting…");
    const fail = m => { SU.err = { kind:a.key, msg:m }; stepAgent(); };
    if (SU.d.agent !== a.key){  // a model name belongs to one agent, so don't carry it over
      const r = await fetch("/api/agents", { method:"PUT", headers:{ "Content-Type":"application/json" }, body:JSON.stringify({ agent:a.key, model:"" }) });
      const d = await r.json().catch(() => ({})); if (!r.ok || !d.ok) return fail(d.error || d.detail || t("Couldn't switch to it."));
      SU.d.agent = a.key;
    }
    if (a.signed_in !== true){
      $("#suMsg").textContent = t("Checking that it answers…");
      const res = await api("/test", "POST").catch(e => ({ ok:false, error:e.message })); if (!res.ok) return fail(t(res.error));
    }
    if (state.sid) try { applyState((await (await fetch(`/api/sessions/${state.sid}`)).json()).state); } catch (_) {}
    stepProfile();
  }

  /* ---- step 2: the learner ---- */
  function readForm(){  // keep what's typed when the page is drawn again
    if (!$("#suName")) return SU.d.profile;
    const pick = $("#suLang").value;
    return SU.d.profile = { name:$("#suName").value, degree:$("#suDegree").value, about_me:$("#suAbout").value, attention:$("#suAtt").checked,
      language: pick === "other" ? $("#suOther").value.trim() || "auto" : pick, other: pick === "other" };
  }
  function helpBox(){
    const H = SU.help; if (!H) return `<button type="button" class="sulink" data-help>${t("✨ Help me write this")}</button>${SU.undo != null ? ` <span class="muted" role="status">${t("Draft added. Edit it as you like.")}</span> <button type="button" class="sulink" data-undo>${t("Undo")}</button>` : ""}`;
    return `<div class="suhelp"><p class="muted" style="margin:0 0 10px">${t("The AI you connected asks a few short questions, then writes a draft for you to edit.")}</p>
      <div class="sulog" role="log">${H.log.map((m, i) => `<p class="${m.who === "me" ? "me" : ""}" dir="auto">${esc(i ? m.text : t(m.text))}</p>`).join("")}${H.busy ? `<p>${t("Thinking…")}</p>` : ""}${H.err ? `<p class="err">${esc(H.err)}</p>` : ""}</div>
      <form data-ask><input id="suAnswer" dir="${side(H.typed)}" value="${esc(H.typed || "")}" autocomplete="off" maxlength="1500" aria-label="${t("Your answer, in any language")}" placeholder="${t("Your answer, in any language")}" ${H.busy ? "disabled" : ""}><button class="btn primary" ${H.busy ? "disabled" : ""}>${t("Send")}</button></form>
      <div style="display:flex;gap:14px;margin-top:8px">${H.draft ? `<button type="button" class="sulink" data-use>${t("Use what we have")}</button>` : ""}<button type="button" class="sulink" data-unhelp>${t("Close")}</button></div></div>`;
  }
  function drawHelp(){
    const box = $("#suHelp"); if (!box) return; box.innerHTML = helpBox();
    const log = box.querySelector(".sulog"); if (log) log.scrollTop = log.scrollHeight;
    const a = $("#suAnswer"); if (a && !a.disabled) a.focus();
  }
  function useDraft(){
    SU.undo = $("#suAbout").value; $("#suAbout").value = SU.help.draft; $("#suAbout").dir = "auto"; SU.help = null; drawHelp(); $("#suAbout").focus();
  }
  async function answer(){
    const H = SU.help, text = $("#suAnswer").value.trim(); if (!H || H.busy || !text) return;
    const log = [...H.log.map((m, i) => i ? m : { who:m.who, text:t(m.text) }), { who:"me", text }];
    H.log.push({ who:"me", text }); H.busy = true; H.err = H.typed = ""; drawHelp();
    try {
      const f = readForm(), r = await api("/interview", "POST", { messages:log, degree:f.degree, about_me:f.about_me });
      if (SU.help !== H) return;  // closed meanwhile
      H.busy = false; H.draft = r.about_me; H.log.push({ who:"ai", text:r.reply });
      if (r.done && r.about_me && $("#suAbout")) return useDraft();
    } catch (e){ H.busy = false; H.log.pop(); H.typed = text; H.err = e.message; }
    if (SU.help === H) drawHelp();
  }
  function stepProfile(){
    const p = SU.d.profile, langs = { auto:"The language I write in", English:"English", Hebrew:"Hebrew" }, other = p.other || !(p.language in langs);
    body.innerHTML = `${head("How do you like to learn?", SU.only ? "Changes apply from your next message." : "All optional. Write in any language. You can change it later in the sidebar.")}
      <label class="sufield">${t("Name")}<input id="suName" dir="${side(p.name)}" value="${esc(p.name)}" placeholder="${t("What the tutor should call you")}"></label>
      <label class="sufield">${t("What you study")}<input id="suDegree" dir="${side(p.degree)}" value="${esc(p.degree)}" placeholder="${t("Biology, law, electrical engineering…")}"></label>
      <label class="sufield">${t("Answer in")}<select id="suLang">${Object.entries(langs).map(([k, v]) => `<option value="${k}" ${!other && k === p.language ? "selected" : ""}>${t(v)}</option>`).join("")}<option value="other" ${other ? "selected" : ""}>${t("Another language…")}</option></select>
        <input id="suOther" dir="auto" ${other ? "" : "hidden"} style="${other ? "" : "display:none"}" maxlength="40" value="${other && !(p.language in langs) ? esc(p.language) : ""}" aria-label="${t("Which language?")}" placeholder="${t("Which language?")}"></label>
      <label class="sufield" style="margin-bottom:6px">${t("What helps you learn")}<textarea id="suAbout" dir="${side(p.about_me)}" rows="4" style="font-family:inherit" placeholder="${t("I learn best from worked examples and diagrams.")}">${esc(p.about_me)}</textarea></label>
      <div id="suHelp">${helpBox()}</div>
      <label class="sucheck"><input type="checkbox" id="suAtt" ${p.attention ? "checked" : ""}><span>${t("Short steps, one question at a time, and break reminders")}</span></label>
      ${SU.only ? `<button class="sulink" data-file>${t("Edit every setting (profile.yaml)")}</button>`
        : `<p class="muted" style="margin:12px 0 0">${t("Saved only on this computer, in")} <code dir="ltr" style="overflow-wrap:anywhere">${esc(SU.d.data_dir)}</code>. ${t("What you send in a chat, and this profile, go to the AI you connected.")}</p>`}
      <div class="row">${SU.only ? `<button class="btn" data-close>${t("Cancel")}</button>` : `<button class="btn" data-back>${t("Back")}</button>`}<span><span class="muted" role="status" id="suMsg"></span>
      <button class="btn primary" data-save>${t(SU.only ? "Save" : "Start learning")}</button></span></div>`;
  }
  async function saveProfile(){
    try {
      const { other, ...form } = readForm();
      await api("/profile", "PUT", form);
      if (!SU.only) await api("/done", "POST");
      dlg.close(); $("#input").focus();
    } catch (e){ $("#suMsg").textContent = "⚠ " + e.message; }
  }
  body.addEventListener("submit", e => { e.preventDefault(); answer(); });
  body.addEventListener("input", e => { const x = e.target; if (x.matches("#suName,#suDegree,#suAbout,#suAnswer")) x.dir = side(x.value); });
  body.addEventListener("change", e => { if (e.target.id === "suLang"){ const o = $("#suOther"), on = e.target.value === "other"; o.hidden = !on; o.style.display = on ? "" : "none"; if (on) o.focus(); } });

  body.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return; const D = b.dataset;
    if ("lang" in D){ UI.set(lang === "he" ? "en" : "he"); $("[data-lang]").focus(); }
    else if ("help" in D){ SU.undo = null; SU.help = { log:[{ who:"ai", text:"Think of something you learned well. What helped it click: an example, a picture, trying it yourself, or something else?" }], draft:"" }; drawHelp(); }
    else if ("use" in D) useDraft();
    else if ("unhelp" in D){ SU.help = null; drawHelp(); }
    else if ("undo" in D){ $("#suAbout").value = SU.undo; SU.undo = null; drawHelp(); }
    else if (D.login) signIn(D.login);
    else if (D.pick){ SU.pick = D.pick; SU.err = null; stepAgent(); }
    else if (D.cancel){ await stopLogin(); stepAgent(); }
    else if (D.code){ try { await api(`/login/${D.code}/code`, "POST", { code:$("#suCode").value }); $("#suCode").value = ""; SU.login.msg = ""; } catch (x){ SU.login.msg = x.message; } stepAgent(); }
    else if ("recheck" in D){ await refresh(); stepAgent(); }
    else if ("next" in D) useAgent();
    else if ("back" in D){ const typed = readForm(); await refresh(); SU.d.profile = typed; SU.help = null; stepAgent(); }
    else if ("save" in D) saveProfile();
    else if ("file" in D){ dlg.close(); openProfileFile(); }
    else if ("other" in D){
      await stopLogin(); dlg.close(); await openAgents();
      $("#agentDlg").addEventListener("close", () => openSetup(), { once:true });
    }
    else if ("skip" in D){ if (SU.d.current.ready) api("/done", "POST").catch(() => {}); dlg.close(); }  // not connected yet: ask again next time
    else if ("close" in D) dlg.close();
  });
  window.addEventListener("uilang", () => {
    lang = UI.lang; if (!dlg.open) return;
    if ($("#suName")){ if (SU.help) SU.help.typed = $("#suAnswer").value; readForm(); stepProfile(); } else stepAgent();
  });
  dlg.addEventListener("close", () => { stopLogin(); });

  async function openSetup(){ SU.only = false; SU.help = SU.undo = SU.err = null; SU.pick = null; await refresh(); stepAgent(); if (!dlg.open) dlg.showModal(); }
  $("#profileBtn").onclick = async () => { SU.only = true; SU.help = SU.undo = null; SU.d = await api(""); stepProfile(); dlg.showModal(); };

  (async () => {
    const d = await api(""); if (!d.managed) return;
    if (!d.done || !d.current.ready) openSetup();
  })().catch(() => {});
})();
