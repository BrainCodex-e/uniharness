/* 🎧 Talk: speak with the tutor, hear words, and listen to audio lessons. The sound is handled by this computer (voice.py).
   The microphone is open only while you talk or say a word back; what it hears goes to this app and nowhere else. */
window.Talk = (() => {
  const LANGS = { en:"English", es:"Español", he:"עברית" };
  const HEAR = 16000, PAUSE = 1100, LONGEST = 90;  // a pause this long (ms) means you've finished; LONGEST in seconds
  let info = null, on = false, lang = localStorage.getItem("uh_talk_lang") || (UI.he ? "he" : "en");
  let mic = null, waiting = [], hearing = 0, speech = 0, heardAt = 0;
  let auto = localStorage.getItem("uh_read") === "1", textLang = UI.he ? "he" : "en";  // auto: read every reply, microphone off
  const reads = () => on || auto, speakLang = () => on ? lang : textLang;
  const noticeLang = t => { if (/[\u0590-\u05ff]/.test(t)) textLang = "he"; else if (/[a-z]{3}/i.test(t)) textLang = "en"; };
  const line = (en, he, es) => ({ en, he, es })[speakLang()] || en;  // what it says by itself, in the language you're speaking
  const refresh = async () => info = await (await fetch("/api/voice")).json();
  const ready = l => !!info && info.installed && info.ready[l === "he" ? "he" : "main"];

  /* ---- microphone: finds where you start and stop */
  async function openMic(onUtterance, onLevel, pause = PAUSE){
    if (!navigator.mediaDevices) throw new Error("The microphone only works on this computer's own address (localhost).");
    const stream = await navigator.mediaDevices.getUserMedia({ audio:{ echoCancellation:true, noiseSuppression:true, autoGainControl:true, channelCount:1 } });
    let ctx, src;
    try { ctx = new AudioContext({ sampleRate:HEAR }); src = ctx.createMediaStreamSource(stream); }
    catch (e) { ctx = new AudioContext(); src = ctx.createMediaStreamSource(stream); }  // Firefox keeps the microphone's own rate
    const code = "registerProcessor('uh-mic', class extends AudioWorkletProcessor { constructor(){ super(); this.b = new Float32Array(sampleRate / 50 | 0); this.n = 0; } process(i){ const x = i[0][0]; if (x) for (const v of x){ this.b[this.n++] = v; if (this.n === this.b.length){ this.port.postMessage(this.b.slice()); this.n = 0; } } return true; } })";
    const url = URL.createObjectURL(new Blob([code], { type:"text/javascript" }));
    await ctx.audioWorklet.addModule(url); URL.revokeObjectURL(url);
    const node = new AudioWorkletNode(ctx, "uh-mic"); src.connect(node); node.connect(ctx.destination);  // it outputs silence
    await ctx.resume();
    let floor = 0.004, before = [], took = null, loud = 0, quiet = 0, voiced = 0;
    const done = () => { const f = took, v = voiced; took = null; loud = quiet = voiced = 0; if (f && v >= 10) onUtterance(toPcm(f, ctx.sampleRate)); };
    node.port.onmessage = ({ data }) => {  // 20 ms at a time
      if (m.muted){ took = null; before = []; loud = 0; onLevel && onLevel(0, false); return; }
      let e = 0; for (const v of data) e += v * v; e = Math.sqrt(e / data.length);
      const over = playing();  // while it's speaking, only a clear, steady voice interrupts it
      const isVoice = e > Math.max(over ? 0.03 : 0.01, floor * (over ? 5 : 3));
      if (!took && !isVoice) floor = Math.min(0.05, floor * 0.97 + e * 0.03);
      if (!took){
        before.push(data); if (before.length > 30) before.shift();
        loud = isVoice ? loud + 1 : Math.max(0, loud - 1);
        if (loud >= (over ? 14 : 5)){ took = before; before = []; quiet = 0; voiced = loud; cutOff = state.busy; hush(); }
      } else {
        took.push(data); if (isVoice){ quiet = 0; voiced++; } else quiet++;
        if (quiet * 20 >= pause || took.length * 20 >= LONGEST * 1000) done();
      }
      onLevel && onLevel(e, !!took);
    };
    const m = { muted:false, finish:done, close(){ node.port.onmessage = null; stream.getTracks().forEach(t => t.stop()); ctx.close(); } };
    return m;
  }
  function toPcm(frames, rate){
    const all = new Float32Array(frames.reduce((n, f) => n + f.length, 0)); let at = 0; for (const f of frames){ all.set(f, at); at += f.length; }
    const step = rate / HEAR, out = new Int16Array(Math.floor(all.length / step));
    for (let i = 0; i < out.length; i++){
      const a = Math.floor(i * step), b = Math.max(a + 1, Math.floor((i + 1) * step)); let s = 0; for (let k = a; k < b; k++) s += all[k];
      out[i] = Math.max(-1, Math.min(1, s / (b - a))) * 32767; }
    return out;
  }
  async function hear(pcm, l){
    const r = await fetch(`/api/voice/hear?lang=${l}`, { method:"POST", headers:{ "Content-Type":"application/octet-stream" }, body:pcm.buffer });
    const d = await r.json(); if (!r.ok) throw new Error(d.detail || "I couldn't hear that"); return d.text;
  }

  /* ---- speaking: one queue; the next piece is made while this one plays */
  let queue = [], player = null, pump = false;
  const playing = () => !!player;
  function hush(){ speech++; queue = []; if (player){ player.pause(); const p = player; player = null; p.finished && p.finished(); } paint(); }
  function say(text, opts = {}){
    if (!text || !text.trim()) return;
    const run = speech;
    queue.push({ run, clip: fetchClip(text, opts, queue.length ? queue[queue.length - 1].clip : null) }); play();
  }
  async function fetchClip(text, opts, after){
    const run = speech;
    if (after) await after.catch(() => {});  // one at a time: the computer makes them in order
    if (run !== speech) return null;  // stopped meanwhile: don't make what nobody will hear
    const r = await fetch("/api/voice/say", { method:"POST", headers:{ "Content-Type":"application/json" }, body:JSON.stringify({ text, lang:opts.lang || speakLang(), slow:!!opts.slow }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "I couldn't say that");
    return r.status === 204 ? null : r.blob();
  }
  async function play(){
    if (pump) return; pump = true;
    while (queue.length){
      const q = queue[0]; let clip = null;
      try { clip = await q.clip; } catch (e) { note(e.message); }
      if (q.run !== speech){ queue = queue.filter(x => x !== q); continue; }
      queue.shift(); if (!clip) continue;
      const url = URL.createObjectURL(clip), a = new Audio(url);
      await new Promise(res => { a.finished = res; player = a; paint(); a.onended = a.onerror = res; a.play().catch(res); });
      URL.revokeObjectURL(url); if (player === a) player = null;
    }
    pump = false; paint();
  }

  /* ---- the reply, sentence by sentence as it's written */
  let rest = "", cutOff = false;  // cutOff: you spoke over this reply, so the rest of it stays quiet
  function feed(t){ if (!reads() || cutOff) return; rest += t; noticeLang(rest); let cut; while ((cut = sentenceEnd(rest)) > 0){ say(rest.slice(0, cut)); rest = rest.slice(cut); } }
  function sentenceEnd(t){
    const re = /[.!?…][*_"”»)\]]*(?=\s)|\n\s*\n/g; let m;
    while ((m = re.exec(t))){
      const end = m.index + m[0].length, part = t.slice(0, end);
      if ((part.match(/```/g) || []).length % 2 || (part.match(/\$/g) || []).length % 2) continue;  // inside code or a formula
      if (/^\s*\|/m.test(part) && !/\n\s*\n$/.test(part)) continue;  // inside a table
      if (part.trim().length < 25 && end < t.length - 1 && !/\n\s*\n$/.test(part)) continue;  // "Yes." goes with what follows
      return end;
    }
    return 0;
  }
  function flushRest(){ if (rest.trim() && !cutOff) say(rest); rest = ""; }
  function onEvent(ev){
    if (!reads()) return;
    if (ev.type === "text") feed(ev.text);
    else if (ev.type === "tool_start") flushRest();
    else if (ev.type === "answered" && ev.verdict){
      const ok = ev.verdict === "correct", right = ev.feedback && ev.feedback.right;
      say(ok ? line("Correct.", "נכון.", "Correcto.") : line("Not quite.", "לא בדיוק.", "Casi.") + (right ? ` ${line("The answer is", "התשובה היא", "La respuesta es")}: ${right}` : ""));
    } else if (ev.type === "error") say(line("Something went wrong. It's on the screen.", "משהו השתבש. הפרטים על המסך.", "Algo salió mal. Está en la pantalla."));
  }
  function replyDone(){
    if (!reads()) return; flushRest(); cutOff = false; const c = openCard();
    if (waiting.length || hearing) early = true;  // said before this question was there: it isn't the answer to it
    else if (c && !c._read) readCard(c);
    paint(); next();
  }
  let early = false;

  /* ---- question cards by voice */
  const openCard = () => [...document.querySelectorAll("#thread .qcard:not(.qdone)")].filter(c => c._q).pop();
  const LETTER = { en:l => l.toUpperCase(), es:l => l.toUpperCase(), he:l => ({ a:"א", b:"ב", c:"ג", d:"ד", e:"ה", f:"ו" })[l] || l };
  function readCard(c){
    const q = c._q; c._read = true; noticeLang(q.prompt || "");
    if (q.kind === "start"){ say(q.prompt); if (on) say(line("Quick check first, or a short overview? You can also tell me what to focus on.", "להתחיל בבדיקה קצרה, או בסקירה קצרה? אפשר גם להגיד לי במה להתמקד.", "¿Primero unas preguntas o un resumen corto? También puedes decirme en qué centrarnos.")); return; }
    if (!q.in_text){ if (q.about) say(q.about); say(q.prompt); }
    if (q.kind === "choice") q.options.forEach(o => say(`${LETTER[speakLang()](o.id)}: ${o.text}`));
    if (!["choice","free","number"].includes(q.kind)) say(line("This one needs the screen.", "את השאלה הזו צריך לפתור על המסך.", "Esta hay que hacerla en la pantalla."));
  }
  const plain = t => t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f\u0591-\u05c7]/g, "").replace(/[^\p{L}\p{N}\s.,-]/gu, " ").replace(/[.,](?!\d)/g, " ").replace(/\s+/g, " ").trim();
  function pickOption(text, options){
    const t = plain(text), ids = options.map(o => o.id.toLowerCase());
    const m = t.match(/(?:^|\s)(?:option|answer|letter|opcion|respuesta|letra|la|ה?תשובה|אפשרות|אות)\s+([a-fא-ו])(?=\s|$)/) || t.match(/^(?:it s |its |i think |i d say |creo que |אני חושב |אני חושבת |זה )?([a-fא-ו])(?=\s|$)/);
    if (m){ const id = "אבגדהו".includes(m[1]) ? "abcdef"["אבגדהו".indexOf(m[1])] : m[1]; if (ids.includes(id) && (m[1] !== "a" || t.split(" ").length < 4 || /option|answer|letter/.test(m[0]))) return id; }
    const nth = [["first","ראשונה","primera"],["second","שנייה","segunda"],["third","שלישית","tercera"],["fourth","רביעית","cuarta"]].findIndex(ws => ws.some(w => t.split(" ").some(x => x === w || x === "ה" + w)));
    if (nth >= 0 && ids[nth] && t.split(" ").length < 6) return ids[nth];
    const said = new Set(t.split(" ")), score = options.map(o => { const w = [...new Set(plain(o.text).split(" "))].filter(x => x.length > 2); return w.length ? w.filter(x => said.has(x)).length / w.length : 0; });
    const best = Math.max(...score); return best >= 0.6 && score.filter(x => x > best - 0.2).length === 1 ? ids[score.indexOf(best)] : null;
  }
  const NUM = { en:"zero one two three four five six seven eight nine ten eleven twelve", es:"cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce", he:"אפס אחת שתיים שלוש ארבע חמש שש שבע שמונה תשע עשר" };
  function pickNumber(text){
    const t = plain(text), d = [...t.matchAll(/(?:(minus|menos|מינוס)\s+)?(-?\d+(?:[.,]\d+)?)/g)];
    if (d.length === 1) return (d[0][1] ? "-" : "") + d[0][2].replace(/,(?=\d{3}(?:\D|$))/, "").replace(",", ".");
    if (d.length) return null;  // more than one number: don't guess which is the answer
    const w = t.split(" ").map(x => NUM[lang].split(" ").indexOf(x)).filter(i => i >= 0); return w.length === 1 ? String(w[0]) : null;
  }
  function answerCard(c, text){  // true: handled
    const q = c._q, long = text.split(/\s+/).length > 3, send = () => c.querySelector(".qsend").click();
    const reason = () => { const th = c.querySelector(".qthink"); if (th) th.value = [th.value.trim(), text].filter(Boolean).join(" "); };
    const again = msg => { reason(); if (c._asked) return false; c._asked = true; say(msg); return true; };
    if (q.kind === "start"){
      const t = plain(text), way = /overview|summary|סקירה|resumen/.test(t) ? "overview" : /check|question|ready|yes|start|בדיקה|שאלות|כן|להתחיל|pregunta|si\b|empez/.test(t) || c._asked ? "check" : null;
      if (t.split(" ").length > 3 || !way){ const own = c.querySelector(".sown"); own.value = [own.value, text].filter(Boolean).join(". "); }
      if (!way){ c._asked = true; say(line("Got it. Questions first, or a short overview?", "הבנתי. להתחיל בשאלות, או בסקירה קצרה?", "Vale. ¿Preguntas primero o un resumen corto?")); return true; }
      const b = c.querySelector(`.sway[data-id="${way}"]`) || c.querySelector(".sway"); b.click(); return true;
    }
    if (q.kind === "free"){ c.querySelector(".qtext").value = text; send(); return true; }
    if (q.kind === "choice"){
      const id = pickOption(text, q.options); if (!id) return again(line("Which one is it? Say the letter.", "איזו תשובה? אפשר להגיד את האות.", "¿Cuál es? Di la letra."));
      if (long) reason(); [...c.querySelectorAll(".qopt")].find(o => o.dataset.id.toLowerCase() === id).click(); send(); return true;
    }
    if (q.kind === "number"){
      const n = pickNumber(text); if (n == null) return again(line("What number is that?", "איזה מספר זה?", "¿Qué número es?"));
      if (long) reason(); c.querySelector(".qnum").value = n; send(); return true;
    }
    return false;
  }

  /* ---- a talk */
  async function utterance(pcm){
    hearing++; paint();
    try { const t = await hear(pcm, lang); heardAt = Date.now(); if (t && on) waiting.push(t); }
    catch (e) { note(e.message); }
    hearing--; paint(); next();
  }
  function next(){
    if (!on || state.busy || hearing || !waiting.length) return;
    const text = waiting.join(" "); waiting = [];
    const t = plain(text);
    if (/^(repeat|say (that|it) again|again|שוב|עוד פעם|תחזור|תחזרי|repite|otra vez)( please| בבקשה| por favor)?$/.test(t)){ const c = openCard(); c ? readCard(c) : readLast(); return; }
    if (/^(stop|be quiet|עצור|די|שקט|para|silencio)$/.test(t)) return;  // your voice already stopped it
    const c = openCard(), chat = early; early = false; if (!chat && c && answerCard(c, text)) return;
    send(text);
  }
  const speakBubble = b => [...b.querySelectorAll(".md")].filter(x => x._md && !x.closest(".qcard,.card")).forEach(x => { noticeLang(x._md); say(x._md); });
  function readLast(){ const b = [...document.querySelectorAll("#thread .msg.ai")].pop(); if (b) speakBubble(b); }

  const bar = document.createElement("div"); bar.id = "talkBar"; bar.hidden = true; document.querySelector(".composer").prepend(bar);
  let msg = "";
  function note(t){ if (bar.hidden) return toast(UI.t(t)); msg = t; paint(); setTimeout(() => { if (msg === t){ msg = ""; paint(); } }, 6000); }
  function paint(){
    doneReading();
    const s = bar.querySelector(".tstate"); if (!s) return;
    const st = msg ? ["bad", msg] : playing() || queue.length ? ["say", "Speaking. Talk to interrupt"] : hearing ? ["think", "Got it…"] : state.busy ? ["think", "Thinking…"] : mic && mic.muted ? ["off", "Microphone off"] : ["hear", "Listening"];
    if (s.dataset.k !== st.join()){ s.dataset.k = st.join(); s.className = "tstate " + st[0]; s.textContent = UI.t(st[1]); }
  }
  const langPick = () => `<select class="tlang" aria-label="Language you speak">${Object.entries(LANGS).map(([k, v]) => `<option value="${k}" ${k === lang ? "selected" : ""}>${v}</option>`).join("")}</select>`;
  function setLang(l){ lang = l; localStorage.setItem("uh_talk_lang", l); }
  async function start(){
    await refresh(); bar.hidden = false; document.body.classList.add("talking");
    if (!ready(lang)) return setup();
    bar.innerHTML = `<span class="tdot"></span><span class="tstate"></span><span style="flex:1"></span>${langPick()}<button class="btn tmute" aria-pressed="false">Mute</button><button class="btn tend">End</button>`;
    bar.querySelector(".tend").onclick = stop;
    bar.querySelector(".tlang").onchange = e => { setLang(e.target.value); hush(); if (!ready(lang)){ stop(); start(); } else fetch(`/api/voice/warm?lang=${lang}`, { method:"POST" }); };
    bar.querySelector(".tmute").onclick = e => { mic.muted = !mic.muted; e.target.setAttribute("aria-pressed", mic.muted); e.target.textContent = UI.t(mic.muted ? "Unmute" : "Mute"); paint(); };
    fetch(`/api/voice/warm?lang=${lang}`, { method:"POST" });
    const dot = bar.querySelector(".tdot");
    try { mic = await openMic(utterance, (e, active) => { dot.style.transform = `scale(${1 + Math.min(1.2, e * 12)})`; dot.classList.toggle("on", active); }); }
    catch (e) { bar.querySelector(".tstate").className = "tstate bad"; bar.querySelector(".tstate").textContent = UI.t(e.name === "NotAllowedError" ? "The browser blocked the microphone. Allow it next to the address, then try again." : e.name === "NotFoundError" ? "No microphone found" : e.message); return; }
    on = true; rest = ""; paint(); const c = openCard(); if (c) readCard(c);
  }
  function stop(){ on = false; hush(); waiting = []; if (mic) mic.close(); mic = null; bar.hidden = true; bar.innerHTML = ""; document.body.classList.remove("talking"); }
  let poll = 0;
  function setup(){
    const pack = lang === "he" ? "he" : "main", j = info.job || {};
    const size = mb => mb >= 1000 ? (mb / 1000).toFixed(1) + " GB" : mb + " MB";
    bar.innerHTML = `<span class="tset"></span><span style="flex:1"></span>${langPick()}<span class="tgo"></span><button class="btn tend">Close</button>`;
    const t = bar.querySelector(".tset"), go = bar.querySelector(".tgo");
    if (!info.installed) t.innerHTML = `<span>Voice needs one more install. Close UniHarness and run:</span> <code>uv sync --inexact --extra voice</code>`;
    else if (j.pack && !j.error) t.textContent = UI.t("Downloading…") + ` ${j.mb} / ${j.total || "?"} MB`;
    else { t.innerHTML = `<span>${j.error ? esc(j.error) : "Voice runs on this computer: free, and your voice stays here. It downloads once."}</span>`;
      const b = document.createElement("button"); b.className = "btn primary"; b.textContent = `${UI.t("Download")} · ${size(info.mb[pack])}`; go.appendChild(b);
      b.onclick = async () => { info = await (await fetch(`/api/voice/get/${pack}`, { method:"POST" })).json(); setup(); }; }
    bar.querySelector(".tend").onclick = () => { clearTimeout(poll); stop(); };
    bar.querySelector(".tlang").onchange = e => { clearTimeout(poll); setLang(e.target.value); start(); };
    clearTimeout(poll); if (j.pack && !j.error) poll = setTimeout(async () => { await refresh(); if (bar.hidden) return; ready(lang) ? start() : setup(); }, 1000);
  }

  /* ---- words to hear and say back */
  const words = t => plain(t).replace(/[.,-]/g, " ").split(/\s+/).filter(Boolean);
  let saying = null;
  function wordsCard(d){
    const c = document.createElement("div"); c.className = "card wordcard";
    d.words.forEach(w => {
      const r = document.createElement("div"); r.className = "wrow";
      r.innerHTML = `<button class="iconbtn" title="Listen" aria-label="Listen">🔊</button><button class="iconbtn" title="Listen slowly" aria-label="Listen slowly">🐢</button><span class="wtext"><b class="sq" dir="auto">${esc(w.text)}</b>${w.sounds ? ` <span class="muted sq" dir="auto">${esc(w.sounds)}</span>` : ""}${w.meaning ? `<br><span class="muted sq" dir="auto">${esc(w.meaning)}</span>` : ""}</span><span class="wheard" role="status"></span><button class="btn wsay">🎤 Say it</button>`;
      const [a, slow] = r.querySelectorAll(".iconbtn"), out = r.querySelector(".wheard"), btn = r.querySelector(".wsay");
      const listen = s => { hush(); say(w.text, { lang:d.lang, slow:s }); };
      a.onclick = () => listen(false); slow.onclick = () => listen(true);
      btn.onclick = async () => {
        if (saying){ saying(); return; }
        hush(); const wasOn = mic && !mic.muted; if (mic) mic.muted = true;
        let m = null, t = 0; const label = x => btn.textContent = UI.t(x);
        const end = () => { clearTimeout(t); m && m.close(); m = null; saying = null; if (wasOn && mic) mic.muted = false; label("🎤 Say it"); };
        saying = end; label("Listening"); out.textContent = "";
        try {
          m = await openMic(async pcm => { end(); out.textContent = "…";
            try { const got = await hear(pcm, d.lang), want = words(w.text), g = words(got), hit = want.filter(x => g.includes(x)).length;
              out.className = "wheard " + (hit === want.length ? "ok" : ""); out.innerHTML = hit === want.length ? `✓ ${esc(UI.t("I understood you"))}` : `${esc(UI.t("I heard:"))} <bdi class="sq">${esc(got || "…")}</bdi>`; }
            catch (e) { out.textContent = e.message; } }, null, 800);
          if (saying !== end) { m.close(); return; }
          t = setTimeout(end, 8000);
        } catch (e) { end(); out.textContent = UI.t("No microphone found"); }
      };
      c.appendChild(r);
    });
    return c;
  }

  /* ---- audio lessons */
  function podcastCard(d){
    const c = document.createElement("div"), sid = state.sid, url = `/api/sessions/${sid}/podcast/${d.n}`; c.className = "card podcard";
    c.innerHTML = `<div class="pt">🎙 <b class="sq" dir="auto">${esc(d.title)}</b></div><div class="pbody muted">…</div>`;
    const body = c.querySelector(".pbody");
    const look = async (method = "GET") => {
      const s = await (await fetch(url, { method })).json().catch(() => ({ error:"stopped" }));
      if (s.ready){
        const f = `/files/${sid}/podcast_${d.n}.mp3`;
        body.className = "pbody"; body.innerHTML = `<audio controls preload="metadata" src="${f}"></audio><div class="pact"><label>Speed <select>${[0.8, 1, 1.2, 1.5, 2].map(x => `<option ${x === 1 ? "selected" : ""}>${x}</option>`).join("")}</select></label><a class="btn" href="${f}" download="${esc(d.title.replace(/[\\/:*?"<>|]/g, " "))}.mp3">Download</a></div><details><summary>Read along</summary><div class="pscript">${s.lines.map(x => `<p dir="auto" class="sq ${x.who}">${esc(x.text)}</p>`).join("")}</div></details>`;
        const a = body.querySelector("audio"); a.onplay = hush; body.querySelector("select").onchange = e => a.playbackRate = +e.target.value;
      } else if (s.error){ body.innerHTML = `<span>The recording stopped before it was finished.</span> <button class="btn">Record it again</button>`; body.querySelector("button").onclick = () => look("POST"); }
      else { body.innerHTML = `<div>Recording on your computer…</div><progress max="${s.total || 1}" value="${s.done || 0}"></progress>`; if (c.isConnected || !c._was) setTimeout(look, 1500); c._was = c.isConnected; }
    };
    look(); return c;
  }
  const card = d => d.kind === "podcast" ? podcastCard(d) : wordsCard(d);

  /* ---- 🔊 on a reply, 🔊 on selected text, and dictation that stays on this computer */
  let reading = null;  // the button of the message being read
  function doneReading(){ if (reading && !playing() && !queue.length){ reading.classList.remove("on"); reading.textContent = UI.t("🔊 Read"); reading = null; } }
  async function readAloud(el, btn){
    if (reading === btn) return hush();
    hush(); if (!info) await refresh(); if (!ready("en") && !ready("he")) return start();
    el._q ? readCard(el) : speakBubble(el);
    if (queue.length || playing()){ reading = btn; btn.classList.add("on"); btn.textContent = UI.t("■ Stop"); }
  }
  async function sayText(t){ if (!info) await refresh(); if (!ready("en") && !ready("he")) return start(); hush(); say(t, { lang: UI.he ? "he" : "en" }); }
  function dictate(btn, target, l){  // returns false when the local voice can't do this language
    if (!ready(l)) return false;
    if (btn._mic){ btn._mic.finish(); btn._mic.close(); btn._mic = null; btn.classList.remove("on"); return true; }
    btn.classList.add("on");
    openMic(async pcm => { try { const t = await hear(pcm, l); if (t){ target.value = (target.value ? target.value.replace(/\s*$/, " ") : "") + t; target.dispatchEvent(new Event("input")); } } catch (e) { toast(e.message); } })
      .then(m => { if (btn.classList.contains("on")) btn._mic = m; else m.close(); }, () => { btn.classList.remove("on"); toast(UI.t("No microphone found")); });
    return true;
  }
  /* 🔊 Read to me: every new reply and question is read out, while you type and click as usual */
  const readBtn = document.querySelector("#readBtn");
  const paintRead = () => { readBtn.classList.toggle("on", auto); readBtn.setAttribute("aria-pressed", auto); };
  function setAuto(v){ auto = v; localStorage.setItem("uh_read", v ? "1" : "0"); paintRead(); }
  readBtn.onclick = async () => {
    if (auto){ setAuto(false); if (!on) hush(); rest = ""; return; }
    await refresh(); if (!ready("en") && !ready("he")) return start();  // offers the download
    setAuto(true); if (state.busy || on) return;
    readLast(); const c = openCard(); if (c) readCard(c);  // start with what's in front of you
  };
  paintRead();
  document.querySelector("#talkBtn").onclick = () => bar.hidden ? start() : stop();
  refresh().catch(() => {});
  return { onEvent, replyDone, card, readAloud, sayText, dictate, stop, hush, get voice(){ return on ? lang : ""; }, _: { pickOption, pickNumber, sentenceEnd, setLang } };
})();
