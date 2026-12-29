/* 🕸 The memory map: one big circle in the middle, a coloured circle for each subject around it, and its ideas as dots.
   Everything → a subject in the middle with its own ideas around it. Uses helpers from index.html. */
const HUB = { hues:[265, 174, 45, 95, 322, 22, 205, 290, 150, 65], open:new Set(), els:new Map(), zoom:null, max:8 };

/* the graph with what both drawings need: how well each idea is held, how connected it is, and which subject it sits in */
function prepareMap(d){
  const nodes = d.nodes.map(n => ({ ...n })), byId = new Map(nodes.map(n => [n.id, n]));
  const links = d.edges.filter(e => byId.has(e.from) && byId.has(e.to)).map(e => ({ source:e.from, target:e.to, kind:e.kind }));
  const nb = new Map(nodes.map(n => [n.id, []])); links.forEach(l => { nb.get(l.source).push(l.target); nb.get(l.target).push(l.source); });
  const deg = new Map(nodes.map(n => [n.id, nb.get(n.id).length]));
  // a fact's colour = best mastery of the concepts it's about
  nodes.forEach(n => { if (n.type === "concept") n.mastery = bestStatus(n.per_course); });
  links.filter(l => l.kind === "about").forEach(l => { const f = byId.get(l.source), m = byId.get(l.target).mastery; if (m && (!f.mastery || RANK[m] > RANK[f.mastery])) f.mastery = m; });
  // nodes without a course of their own (web sources, untested concepts) join the subject of their neighbours
  nodes.forEach(n => { const c = rawClusterOf(n); n._c = (c === "shared" || c === "web" || c.endsWith(":")) ? null : c; });
  for (let pass = 0; pass < 3; pass++) nodes.forEach(n => { if (n._c) return; const votes = {};
    nb.get(n.id).forEach(m => { const c = byId.get(m)._c; if (c) votes[c] = (votes[c] || 0) + 1; });
    const best = Object.entries(votes).sort((a, b) => b[1] - a[1])[0]; if (best) n._c = best[0]; });
  nodes.forEach(n => n._c = n._c || "shared");
  return { nodes, byId, links, nb, deg };
}

/* every subject keeps its colour, in the map and in 3D */
const hubSlugs = nodes => [...new Set([...realSubjects().map(c => c.slug), ...nodes.map(n => n._c)])].filter(c => c && c !== "shared").sort();
const hubHue = (c, slugs) => c === "shared" ? 215 : HUB.hues[Math.max(0, slugs.indexOf(c)) % HUB.hues.length];

/* line icons on a 24×24 grid, picked by words in the subject's name */
const HICON = {
  brain:"M12 5a3 3 0 0 0-5.6-1.3A3 3 0 0 0 4 8a3.5 3.5 0 0 0-.5 6A3.5 3.5 0 0 0 7 19a3 3 0 0 0 5 .5zM12 5a3 3 0 0 1 5.6-1.3A3 3 0 0 1 20 8a3.5 3.5 0 0 1 .5 6A3.5 3.5 0 0 1 17 19a3 3 0 0 1-5 .5M8 9.5c1.5 0 2 1 2 2.5M16 9.5c-1.5 0-2 1-2 2.5",
  lens:"M12 3c3.5 5 3.5 13 0 18c-3.5-5-3.5-13 0-18zM2 7l10 1l10 4M2 17l10-1l10-4",
  chip:"M7 7h10v10H7zM10 10h4v4h-4zM9 7V3M15 7V3M9 21v-4M15 21v-4M7 9H3M7 15H3M21 9h-4M21 15h-4",
  dna:"M7 2c0 7 10 6 10 13v7M17 2c0 7-10 6-10 13v7M8 5h8M8 19h8M9.5 8h5M9.5 16h5",
  net:"M5 6a2 2 0 1 0 .01 0M5 14a2 2 0 1 0 .01 0M12 3a2 2 0 1 0 .01 0M12 10a2 2 0 1 0 .01 0M12 17a2 2 0 1 0 .01 0M19 10a2 2 0 1 0 .01 0M7 7.5l3.2-2M7 8.5l3.3 2.8M7 15.5l3.3-2.8M7 16.5l3.2 2M14 6l3.4 4.6M14 12h3M14 18l3.4-4.6",
  sum:"M18 5H6l6 7l-6 7h12", bolt:"M13 2L5 13.5h6L10 22l9-12h-6z", atom:"M12 11a1 1 0 1 0 .01 0M12 7c6 0 10 2.2 10 5s-4 5-10 5s-10-2.2-10-5s4-5 10-5zM7.7 9.5c3-5.2 6.9-7.6 9.3-6.2s2.3 6-.7 11.2s-6.9 7.6-9.3 6.2s-2.3-6 .7-11.2z",
  flask:"M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3M7.5 15h9", code:"M8 7l-5 5l5 5M16 7l5 5l-5 5M14 4l-4 16", scale:"M12 3v18M7 21h10M5 6h14M5 6l-3 7h6zM19 6l-3 7h6z",
  book:"M12 6c-2-1.7-5-2-9-2v14c4 0 7 .3 9 2c2-1.7 5-2 9-2V4c-4 0-7 .3-9 2zM12 6v14", idea:"M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
  dots:"M6 11a1.3 1.3 0 1 0 .01 0M12 11a1.3 1.3 0 1 0 .01 0M18 11a1.3 1.3 0 1 0 .01 0", chat:"M4 5h16v11H11l-5 4v-4H4z", cross:"M6 6l12 12M18 6L6 18", flag:"M6 21V4h12l-3 4l3 4H6", page:"M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6", search:"M10.5 4a6.5 6.5 0 1 0 .01 0M15.5 15.5L21 21" };
const HWORDS = [["dna", /genom|gene|dna|rna|biolog|גנ[ומט]|ביולוג/i], ["brain", /brain|neur|eeg|psych|cogn|מוח|נוירו|פסיכ/i], ["lens", /optic|light|laser|photon|camera|אופטי|לייזר|מצלמ/i],
  ["net", /learning|\bai\b|\bml\b|network|data|למידה|נתונים|רשת/i], ["chip", /embedded|circuit|electron|hardware|digital|מעגל|אלקטרונ|חומרה|ספרתי/i], ["code", /rust|python|program|software|code|algorithm|תכנות|תוכנה|אלגורית/i],
  ["bolt", /signal|electric|power|control|אותות|חשמל|בקרה/i], ["flask", /chem|enzyme|lab|כימ|מעבדה/i], ["atom", /physic|quantum|mechanic|פיזיק|קוונט|מכניק/i], ["sum", /math|calcul|algebra|statist|probab|מתמטי|חדו|אלגבר|הסתבר|סטטיסט/i], ["scale", /law|legal|contract|econom|משפט|דיני|כלכל/i]];
const iconFor = name => (HWORDS.find(([, re]) => re.test(name)) || ["book"])[0];

const hubInk = document.createElement("canvas").getContext("2d");
const hubText = new Map();
function hubWrap(...a){ const k = a.join("\u0001"); if (!hubText.has(k)) hubText.set(k, wrapNow(...a)); return hubText.get(k); }
function wrapNow(text, width, lines, font){  // the text in up to `lines` rows; the last one ends in … when it doesn't fit
  hubInk.font = font; const w = t => hubInk.measureText(t).width, out = [];
  const words = String(text).replace(/\$|\*\*|`/g, "").replace(/([\u0590-\u05ff])(?=[A-Za-z])|([A-Za-z])(?=[\u0590-\u05ff])/g, "$& ").replace(/\s+/g, " ").trim().split(" ");
  const cut = t => { while (t.length > 1 && w(t + "…") > width) t = t.slice(0, -1); return t.trim() + "…"; };
  for (let i = 0; i < words.length; i++){
    const last = out[out.length - 1];
    if (last !== undefined && w(last + " " + words[i]) <= width) out[out.length - 1] += " " + words[i];
    else if (out.length < lines) out.push(words[i]);
    else { out[out.length - 1] = cut(last + " " + words[i]); break; }
  }
  return { rows: out.map(t => w(t) > width ? cut(t) : t), w: Math.min(width, Math.max(0, ...out.map(w))) };
}

/* what goes where: the middle, the circles round it, and each circle's dots */
function mapPlan(m, scope, query){
  const names = Object.fromEntries(((state.st || {}).courses || []).map(c => [c.slug, c.name])), T = s => UI.t(s);
  const all = m.nodes.filter(n => n.type !== "course");
  const need = n => (n.mastery === "shaky" ? 100 : 0) + (n.type === "misconception" ? 40 : 0) + (n.type === "concept" ? 20 : 0) + m.deg.get(n.id);
  const rank = (a, b) => need(b) - need(a) || a.id.localeCompare(b.id);
  const slugs = hubSlugs(all), hue = c => hubHue(c, slugs);
  if (scope === "all"){
    const hubs = [...slugs, "shared"].map(c => {
      const mine = all.filter(n => n._c === c), ideas = mine.filter(n => n.type === "concept");
      const kids = (query || !ideas.length ? mine : ideas).sort(rank);
      return { key:c, label:c === "shared" ? T("Not tied to a subject") : names[c] || c, hue:hue(c), icon:c === "shared" ? "dots" : iconFor(names[c] || c), kids, count:mine.length,
        subject:c !== "shared", path:query ? [] : mine.filter(n => n.type === "session").sort((a, b) => String(b.date).localeCompare(String(a.date))).slice(0, 3) };
    }).filter(h => h.count || (h.subject && !query));
    return { centre:{ label:query ? `“${query}”` : T("My memory"), icon:query ? "search" : "brain", hue:212 }, hubs, facts:!!query };
  }
  // one subject (or one lesson): its best-connected ideas become circles, and everything else gathers round the idea it belongs to
  const slug = scope.startsWith("c:") ? scope.slice(2) : null, lesson = slug === null && all.find(n => n.id === "session:" + state.sid);
  const inside = slug !== null && !query ? all.filter(n => n._c === slug || (n.courses || []).includes(slug)) : all.filter(n => n !== lesson);
  const has = new Set(inside.map(n => n.id)), near = n => m.nb.get(n.id).filter(x => has.has(x)).map(x => m.byId.get(x));
  const home = new Map(), hubs = [], base = slug !== null ? hue(slug) : 212;
  const free = n => near(n).filter(x => !home.has(x.id) && ["concept", "fact", "misconception"].includes(x.type));
  const ideas = inside.filter(n => n.type === "concept");
  while (hubs.length < 6){
    const [best, kids] = ideas.filter(n => !home.has(n.id)).map(n => [n, free(n)]).sort((a, b) => b[1].length - a[1].length || rank(a[0], b[0]))[0] || [];
    if (!best || kids.length < 3) break;
    home.set(best.id, best.id); kids.forEach(k => home.set(k.id, best.id)); hubs.push({ key:best.id, node:best, label:best.label, hue:base, kids });
  }
  const mainOf = new Map(hubs.map(h => [h.key, h]));
  for (let pass = 0; pass < 2; pass++) inside.forEach(n => { if (home.has(n.id) || !["concept", "fact", "misconception"].includes(n.type)) return;
    const h = near(n).map(x => home.get(x.id)).find(Boolean); if (h){ home.set(n.id, h); mainOf.get(h).kids.push(n); } });
  for (const [type, label, icon, h] of [["concept", hubs.length ? "More ideas" : "Ideas", "idea", base], ["fact", "Facts", "book", base], ["misconception", "Mistakes", "cross", 355], ["session", "Lessons", "chat", 268], ["unit", "Units", "book", 170], ["source", "Sources", "page", 215], ["exam", "Deadlines", "flag", 40]]){
    const kids = inside.filter(n => n.type === type && !home.has(n.id)); if (kids.length) hubs.push({ key:"type:" + type, label:T(label), icon, hue:h, kids });
  }
  hubs.forEach(h => h.kids.sort(rank));
  const label = slug !== null ? names[slug] || slug : lesson ? lesson.label : T("This session");
  return { centre:{ label, icon:slug !== null ? iconFor(label) : "chat", hue:base, back:true, node:lesson || null }, hubs, facts:!!query || inside.filter(n => n.type === "fact").length <= 10 };
}

const HFONT = "12px ui-sans-serif, system-ui, sans-serif";
function fanOut(h, facts){  // a circle's dots, spread round it with a gap on the side that faces the middle
  const cap = HUB.open.has(h.key) ? Infinity : h.limit || HUB.max, rest = h.kids.length - cap;
  const kids = h.kids.slice(0, rest > 1 ? cap : undefined).map(n => ({ n, text:n.type !== "fact" || facts || h.key === "type:fact" ? n.label : "" }));
  if (rest > 1) kids.push({ more:rest, text:UI.t(`+${rest} more`) });
  const out = Math.atan2(h.y, h.x), n = kids.length, step = Math.min(1.1, (2 * Math.PI - 1.4) / Math.max(1, n - 1)), R = Math.max(h.r + 42, 38 / step), boxes = [];
  h.dots = kids.map((k, i) => {
    const a = out + (i - (n - 1) / 2) * step, c = Math.cos(a), s = Math.sin(a), t = k.text ? hubWrap(k.text, 108, 2, HFONT) : { rows:[], w:0 };
    const r = k.more ? 5 : k.n.type === "concept" ? 6.5 : k.n.type === "fact" ? 4 : 5.5, side = Math.abs(c) < .3 ? 0 : Math.sign(c), th = t.rows.length * 14;
    let q = R * (n > 5 && i % 2 ? 1.2 : 1), box;
    for (let go = 0; go < 9; go++, q += 13){  // move further out until the label is clear of the ones before it
      const x = c * q, y = s * q, lx = side ? x + side * (r + 6) : x, top = side ? y - th / 2 : s < 0 ? y - r - 5 - th : y + r + 5;
      box = { x, y, lx, top, side, l:Math.min(x - r, side < 0 ? lx - t.w : side ? x : x - t.w / 2), r:Math.max(x + r, side > 0 ? lx + t.w : side ? x : x + t.w / 2), t:Math.min(y - r, top), b:Math.max(y + r, top + th) };
      if (!boxes.some(b => box.l < b.r + 3 && box.r > b.l - 3 && box.t < b.b + 2 && box.b > b.t - 2)) break;
    }
    boxes.push(box); return { ...k, ...box, rad:r, rows:t.rows };
  });
  const e = h.r + 6; h.box = { l:Math.min(-e, ...boxes.map(b => b.l)), r:Math.max(e, ...boxes.map(b => b.r)), t:Math.min(-e, ...boxes.map(b => b.t)), b:Math.max(e, ...boxes.map(b => b.b)) };
}
const spread = hubs => [Math.min(-90, ...hubs.map(h => h.x + h.box.l)), Math.max(90, ...hubs.map(h => h.x + h.box.r)), Math.min(-90, ...hubs.map(h => h.y + h.box.t)), Math.max(90, ...hubs.map(h => h.y + h.box.b))];
function placeHubs(plan, W, H){  // try the circles in several orders; keep the one that shows biggest with the fewest lines running through other circles
  let best = null; const n = plan.hubs.length, first = plan.hubs, steps = [1, 2, 3, 5, 7].filter(s => { let a = s, b = n; while (b) [a, b] = [b, a % b]; return a === 1; });
  for (const step of n > 2 ? steps : [1]) for (let turn = 0; turn < Math.min(n, 5); turn++){
    const hubs = first.map((_, i) => first[(turn + i * step) % n]); settle(hubs, plan, W / Math.max(1, H));
    const [x0, x1, y0, y1] = spread(hubs), size = Math.min(1.3, (W - 36) / (x1 - x0), (H - 36) / (y1 - y0));
    const through = hubs.reduce((t, h) => t + hubs.filter(o => o !== h && [.25, .4, .55, .7, .85].some(q => h.x * q > o.x + o.box.l && h.x * q < o.x + o.box.r && h.y * q > o.y + o.box.t && h.y * q < o.y + o.box.b)).length, 0);
    const score = size * (1 - .06 * through); if (!best || score > best.score + 1e-6) best = { score, at:hubs.map(h => [h, { x:h.x, y:h.y, box:h.box, dots:h.dots }]) };
  }
  best.at.forEach(([h, v]) => Object.assign(h, v));
}
function settle(hubs, plan, aspect){  // circles start on a ring and are pulled in until they touch; the same memory always gives the same picture
  const { centre } = plan, n = hubs.length, wide = Math.min(1.8, Math.max(.7, aspect)), pad = 16;
  hubs.forEach((h, i) => { const a = -Math.PI / 2 + (i + (n % 2 ? 0 : .5)) * 2 * Math.PI / Math.max(1, n), far = 330 + n * 26 + (n > 8 && i % 2 ? 260 : 0); h.x = Math.cos(a) * far * wide; h.y = Math.sin(a) * far; });
  const apart = (a, b, fixed) => {
    const dx = Math.min(a.x + a.box.r, b.x + b.box.r) - Math.max(a.x + a.box.l, b.x + b.box.l) + pad, dy = Math.min(a.y + a.box.b, b.y + b.box.b) - Math.max(a.y + a.box.t, b.y + b.box.t) + pad;
    if (dx <= 0 || dy <= 0) return false;
    const k = fixed ? 1 : .5, ax = dx < dy ? "x" : "y", by = Math.min(dx, dy) * k * ((ax === "x" ? b.x - a.x : b.y - a.y) < 0 ? -1 : 1);
    b[ax] += by; if (!fixed) a[ax] -= by; return true; };
  const c = centre.r + 34, mid = { x:0, y:0, box:{ l:-c, r:c, t:-c, b:c } };
  for (let round = 0; round < 3; round++){
    hubs.forEach(h => fanOut(h, plan.facts));
    for (let i = 0; i < 420; i++){
      if (i < 220) hubs.forEach(h => { h.x *= .988; h.y *= 1 - .012 * wide; });
      let moved = false; for (let a = 0; a < n; a++){ moved = apart(mid, hubs[a], true) || moved; for (let b = a + 1; b < n; b++) moved = apart(hubs[a], hubs[b]) || moved; }
      if (i >= 220 && !moved) break;
    }
  }
}

function drawHubMap(d){
  const m = prepareMap(d), v = $("#bScope").value, scope = v === "session" || v.startsWith("c:") ? v : "all", query = $("#bQuery").value.trim();
  const plan = mapPlan(m, scope, query), svg = d3.select("#bsvg"), el = svg.node(), W = el.clientWidth, H = el.clientHeight, empty = $("#bEmpty");
  svg.selectAll("*").remove(); HUB.els.clear(); HUB.tip(null); renderHubKey(plan, scope);
  empty.hidden = !!plan.hubs.length; $("#bUp").hidden = scope === "all"; $("#bCourse").hidden = !scope.startsWith("c:") || scope === "c:general";
  if (!plan.hubs.length){
    empty.innerHTML = query ? "Nothing matches that search." : "Nothing here yet.<br><br>Your memory fills up as you learn: facts that land in lessons, how well you hold each concept, mistakes caught, lessons, and sources, all linked in one graph.<br>You can also <b>import course files</b> to seed it.";
    return;
  }
  if (B.focus) plan.hubs.forEach(h => { if (h.kids.findIndex(n => n.id === B.focus) >= HUB.max && scope !== "all") HUB.open.add(h.key); });
  plan.centre.r = 74; plan.hubs.forEach(h => { h.r = h.node ? 42 : 46; h.limit = h.node ? 10 : HUB.max; });
  placeHubs(plan, W, H);
  const g = svg.append("g"), back = g.append("g"), front = g.append("g"), col = (h, s, l, a = 1) => `hsla(${h},${s}%,${l}%,${a})`;
  const [x0, x1, y0, y1] = spread(plan.hubs);
  HUB.zoom = d3.zoom().scaleExtent([.15, 4]).on("zoom", e => g.attr("transform", e.transform));
  const k = Math.min(1.3, (W - 36) / (x1 - x0), (H - 36) / (y1 - y0));
  svg.call(HUB.zoom).on("dblclick.zoom", null).call(HUB.zoom.transform, d3.zoomIdentity.translate(W / 2 - k * (x0 + x1) / 2, H / 2 - k * (y0 + y1) / 2).scale(k));
  const press = (s, name, go) => s.attr("class", (s.attr("class") || "") + " tap").attr("tabindex", 0).attr("role", "button").attr("aria-label", name).on("click", go).on("keydown", e => { if (e.key === "Enter" || e.key === " "){ e.preventDefault(); go(); } });
  const rows = (s, list, x, y, anchor, size, fill, gap) => list.forEach((t, i) => s.append("text").attr("x", x).attr("y", y + i * gap).attr("text-anchor", anchor).style("font-size", size + "px").attr("fill", fill).text(t));
  const icon = (s, name, y, size, stroke) => s.append("path").attr("d", HICON[name]).attr("transform", `translate(${-size / 2},${y - size / 2}) scale(${size / 24})`).attr("fill", "none").attr("stroke", stroke).attr("stroke-width", 1.4 * 24 / size).attr("stroke-linecap", "round").attr("stroke-linejoin", "round");
  const dotLook = (s, n, r, h) => {  // filled = how well it's held; a red ring = needs work
    const hh = { misconception:355, session:268, source:215, exam:40, unit:170 }[n.type] ?? h, held = n.type === "concept" || n.type === "fact" ? n.mastery : "learning";
    if (held === "shaky") s.append("circle").attr("r", r + 3.5).attr("fill", "none").attr("stroke", "hsl(355,90%,64%)").attr("stroke-width", 1.6);
    s.append("circle").attr("class", "core").attr("r", r).attr("fill", held === "solid" ? col(hh, 90, 78) : held ? col(hh, 65, 52) : col(hh, 45, 24)).attr("stroke", col(hh, 65, 62)).attr("stroke-width", 1.4);
  };
  const remember = (id, s) => HUB.els.set(id, s.node());
  const watch = (s, n) => { s.on("mouseenter.tip focus.tip", e => HUB.tip(n, s.node())).on("mouseleave.tip blur.tip", () => HUB.tip(null)); return s; };

  // faint curves between circles whose ideas are linked
  const at = new Map(); plan.hubs.forEach(h => { if (h.node) at.set(h.node.id, h); h.kids.forEach(n => at.has(n.id) || at.set(n.id, h)); });
  const bridges = new Set(); m.links.forEach(l => { const a = at.get(l.source), b = at.get(l.target); if (a && b && a !== b) bridges.add([a, b].map(h => plan.hubs.indexOf(h)).sort((p, q) => p - q).join()); });
  bridges.forEach(key => { const [a, b] = key.split(",").map(i => plan.hubs[i]), mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    back.append("path").attr("d", `M${a.x},${a.y}Q${mx * 1.12},${my * 1.12} ${b.x},${b.y}`).attr("fill", "none").attr("stroke", "hsla(212,30%,65%,.16)").attr("stroke-width", 1); });

  plan.hubs.forEach((h, i) => {
    const D = Math.hypot(h.x, h.y) || 1, ux = h.x / D, uy = h.y / D, a = plan.centre.r, b = D - h.r;
    const grad = svg.append("linearGradient").attr("id", "hubline" + i).attr("gradientUnits", "userSpaceOnUse").attr("x1", ux * a).attr("y1", uy * a).attr("x2", ux * b).attr("y2", uy * b);
    grad.append("stop").attr("offset", 0).attr("stop-color", col(plan.centre.hue, 85, 62)); grad.append("stop").attr("offset", 1).attr("stop-color", col(h.hue, 70, 55));
    back.append("line").attr("x1", ux * a).attr("y1", uy * a).attr("x2", ux * b).attr("y2", uy * b).attr("stroke", `url(#hubline${i})`).attr("stroke-width", 1.3).attr("stroke-opacity", .75);
    (h.path || []).forEach((n, j, p) => { const q = a + (b - a) * (j + 1) / (p.length + 1), s = front.append("g").attr("transform", `translate(${ux * q},${uy * q})`);
      s.append("circle").attr("class", "core").attr("r", 5.5).attr("fill", col(212, 70, 52)).attr("stroke", col(212, 85, 74)).attr("stroke-width", 1.3); press(s, n.label, () => showNode(n.id)); watch(s, n); remember(n.id, s); });
    const s = front.append("g").attr("class", "hub").attr("transform", `translate(${h.x},${h.y})`);
    h.dots.forEach(k => {
      const L = Math.hypot(k.x, k.y);
      s.append("line").attr("x1", k.x / L * h.r).attr("y1", k.y / L * h.r).attr("x2", k.x - k.x / L * k.rad).attr("y2", k.y - k.y / L * k.rad).attr("stroke", col(h.hue, 55, 55, .55));
      const t = s.append("g"), dot = t.append("g").attr("transform", `translate(${k.x},${k.y})`);
      rows(t, k.rows, k.lx, k.top + 11, k.side > 0 ? "start" : k.side ? "end" : "middle", 12, k.more ? col(h.hue, 60, 75) : "#b9c1cc", 14);
      if (k.more){ dot.append("circle").attr("class", "core").attr("r", k.rad).attr("fill", "#05070c").attr("stroke", col(h.hue, 55, 60)).attr("stroke-dasharray", "2 2");
        press(t, k.text, () => h.subject ? openScope(h.key) : (HUB.open.add(h.key), drawHubMap(d))); }
      else { dotLook(dot, k.n, k.rad, h.hue); press(t, k.n.label, () => showNode(k.n.id)); watch(t, k.n); remember(k.n.id, t); }
    });
    const c = s.append("g"), name = hubWrap(h.label, h.icon ? 80 : 76, h.icon ? 2 : 3, "600 " + HFONT);
    c.append("circle").attr("class", "core ring").attr("r", h.r).attr("fill", col(h.hue, 55, 8)).attr("stroke", h.node && h.node.mastery === "shaky" ? "hsl(355,90%,64%)" : col(h.hue, 70, 58)).attr("stroke-width", 2).style("--glow", col(h.hue, 85, 55, .55));
    if (h.icon) icon(c, h.icon, -14, 26, col(h.hue, 75, 70));
    rows(c, name.rows, 0, h.icon ? 14 : 4 - (name.rows.length - 1) * 7, "middle", 12, "#e6ebf2", 14); c.selectAll("text").style("font-weight", 600);
    if (h.subject) press(c, h.label, () => openScope(h.key)); else if (h.node){ press(c, h.label, () => showNode(h.node.id)); watch(c, h.node); remember(h.node.id, c); }
  });

  const c = front.append("g").attr("class", "mid"), name = hubWrap(plan.centre.label, 122, 2, "600 17px ui-sans-serif, system-ui, sans-serif");
  c.append("circle").attr("class", "core ring big").attr("r", plan.centre.r).attr("fill", col(plan.centre.hue, 70, 10)).attr("stroke", col(plan.centre.hue, 90, 62)).attr("stroke-width", 3).style("--glow", col(plan.centre.hue, 95, 55, .8));
  icon(c, plan.centre.icon, -20, 40, col(plan.centre.hue, 90, 74));
  rows(c, name.rows, 0, name.rows.length > 1 ? 20 : 26, "middle", name.rows.length > 1 ? 15 : 17, "#f1f5fa", 18); c.selectAll("text").style("font-weight", 600);
  if (plan.centre.node) remember(plan.centre.node.id, c);
  if (plan.centre.back) press(c, UI.t("Back to all subjects"), () => openScope("")).append("title").text(UI.t("Back to all subjects"));
  markNode(B.focus);
  if (G3.pendingFire){ const f = G3.pendingFire; G3.pendingFire = null; setTimeout(() => fireHubs(f), 500); }
}
function openScope(slug){  // one subject in the middle, or everything again
  HUB.open.clear(); B.focus = null; $("#bScope").value = slug ? "c:" + slug : "all"; loadBrain();
}
function markNode(id){ $("#bsvg").querySelectorAll(".sel").forEach(e => e.classList.remove("sel")); const e = HUB.els.get(id); if (e) e.classList.add("sel"); }
HUB.tip = (n, el) => {  // the whole sentence, next to the dot you point at
  const box = $("#hubTip"); if (!n){ box.hidden = true; return; }
  const kind = { concept:"Concept", fact:"Fact", misconception:"Mistake", session:"Lesson", source:"Source", exam:"Deadline", unit:"Unit" }[n.type];
  box.innerHTML = `<b>${esc(kind)}</b><div>${["session", "unit"].includes(n.type) ? own(n.label) : renderMd(n.type === "concept" ? n.label : n.text || n.label)}</div>`; box.hidden = false;
  const r = (el.querySelector(".core") || el).getBoundingClientRect(), w = $(".bwrap").getBoundingClientRect(), b = box.getBoundingClientRect();
  const x = r.right - w.left + 10, y = r.top - w.top - b.height / 2 + r.height / 2;
  box.style.left = (x + b.width > w.width - 6 ? Math.max(6, r.left - w.left - b.width - 10) : x) + "px"; box.style.top = Math.max(6, Math.min(w.height - b.height - 6, y)) + "px";
};
function fireHubs(rec){  // what the tutor just recalled lights up
  rec.nodes.forEach((x, i) => { const e = HUB.els.get(x.id); if (!e) return; setTimeout(() => { e.classList.remove("fired"); void e.getBoundingClientRect(); e.classList.add("fired"); }, x.seed ? 0 : 300 + i * 45); });
  recallNote(rec);
}
function renderHubKey(plan, scope){
  const h = plan.centre.hue, dot = (fill, line, ring) => `<svg width="20" height="20" viewBox="-10 -10 20 20" style="flex:none">${ring ? `<circle r="8.5" fill="none" stroke="hsl(355,90%,64%)" stroke-width="1.6"/>` : ""}<circle r="5.5" fill="${fill}" stroke="${line}" stroke-width="1.4"/></svg>`;
  const line = `hsl(${h},65%,62%)`, subs = plan.hubs.filter(x => x.subject || x.key === "shared");
  $("#bKeyBody").innerHTML = `${scope === "all" && subs.length ? `<h4>Subjects</h4>${subs.map(x => `<div class="row${x.subject ? " cl" : ""}" data-c="${esc(x.key)}"><span class="dot" style="color:hsl(${x.hue},70%,58%)"></span>${x.subject ? own(x.label) : esc(x.label)}<span class="n">${x.count}</span><button class="mg" data-mg="${x.subject ? esc(x.key) : ""}" title="see and fix what's filed here">manage</button></div>`).join("")}` : ""}
    <h4>How well you know it</h4>
    <div class="row">${dot(`hsl(${h},90%,78%)`, line)}<span>Solid</span></div><div class="row">${dot(`hsl(${h},65%,52%)`, line)}<span>Learning</span></div>
    <div class="row">${dot(`hsl(${h},65%,52%)`, line, true)}<span>Needs work</span></div><div class="row">${dot(`hsl(${h},45%,24%)`, line)}<span>Not tested yet</span></div>
    ${scope === "all" ? `<div class="note">Blue dots on the way to a subject are your latest lessons.</div>` : `<div class="note">Small dots are facts. Point at one to read it.</div>`}`;
  $("#bKey").hidden = false;
  $("#bKeyBody").querySelectorAll(".row.cl").forEach(r => r.onclick = e => { if (!e.target.closest(".mg")) openScope(r.dataset.c); });
  $("#bKeyBody").querySelectorAll(".mg").forEach(b => b.onclick = () => manageCourse(b.dataset.mg));
}
$("#bUp").onclick = () => openScope("");
window.addEventListener("uilang", () => { if (document.body.classList.contains("brain") && !document.body.classList.contains("bmis") && !document.body.classList.contains("b3d") && B.data) drawHubMap(B.data); });
