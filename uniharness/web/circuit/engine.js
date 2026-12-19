/* UniHarness circuit engine: modified nodal analysis (MNA), like Falstad/SPICE.
 *
 * - transient: trapezoidal companion models for C and L, Newton-Raphson for nonlinear parts
 * - DC operating point: C open, L short, Newton with source stepping if needed
 * - AC sweep: small-signal linearisation at the operating point, complex MNA per frequency
 *
 * Elements (all coordinates in grid units; two-terminal parts go from (x1,y1) to (x2,y2)):
 *   wire, resistor{r}, capacitor{c}, inductor{l}, vsource{v} (DC), acsource{amp,freq,offset,phase,wave:"sine"|"square"|"triangle"},
 *   isource{i}, ground (one point), switch{closed}, diode{is,n}, led{is,n,color}, npn/pnp{beta,is}, nmos/pmos{vt,k,lambda},
 *   opamp{gain,vmax,vmin}, probe (a labelled voltmeter, two-terminal, draws nothing in the circuit)
 * Three-terminal parts (npn, pnp, nmos, pmos, opamp) sit at (x1,y1) with rot (0..3) and flip.
 */
(function (root) {
  "use strict";
  const VT = 0.025852; // thermal voltage at 300 K
  const GMIN = 1e-12;

  // ------------------------------------------------------------------ values with SI prefixes
  const PREFIX = { f: 1e-15, p: 1e-12, n: 1e-9, u: 1e-6, "µ": 1e-6, "μ": 1e-6, m: 1e-3, k: 1e3, K: 1e3, M: 1e6, G: 1e9, T: 1e12 };
  function parseValue(s) {
    if (typeof s === "number") return s;
    s = String(s).trim().replace(/\s*(ohms?|Ohms?|Ω|Hz|[VAFHs])$/, "");
    const meg = /^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*meg/i.exec(s);
    if (meg) return parseFloat(meg[1]) * 1e6;
    const m = /^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*([fpnuµμmkKMGT]?)/.exec(s);
    if (!m) return NaN;
    return parseFloat(m[1]) * (m[2] ? PREFIX[m[2]] : 1);
  }
  function fmt(v, unit = "", sig = 3) {
    if (!isFinite(v)) return "—";
    const a = Math.abs(v);
    if (a < 1e-15) return "0 " + unit;
    const P = [[1e12, "T"], [1e9, "G"], [1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "µ"], [1e-9, "n"], [1e-12, "p"], [1e-15, "f"]];
    for (const [f, p] of P) if (a >= f * 0.9995) return `${+(v / f).toPrecision(sig)} ${p}${unit}`;
    return `${v.toExponential(2)} ${unit}`;
  }

  // ------------------------------------------------------------------ geometry: terminals of each element
  const THREE = { npn: [[0, 0], [2, -2], [2, 2]], pnp: [[0, 0], [2, -2], [2, 2]], nmos: [[0, 0], [2, -2], [2, 2]], pmos: [[0, 0], [2, -2], [2, 2]],
                  opamp: [[0, -1], [0, 1], [4, 0]] }; // bjt: B C E · mos: G D S · opamp: in−, in+, out
  function rotPt(dx, dy, rot, flip) {
    if (flip) dy = -dy;
    for (let i = 0; i < (rot || 0) % 4; i++) [dx, dy] = [-dy, dx];
    return [dx, dy];
  }
  function terminals(e) {
    if (e.type === "ground") return [[e.x1, e.y1]];
    if (THREE[e.type]) return THREE[e.type].map(([dx, dy]) => { const [a, b] = rotPt(dx, dy, e.rot, e.flip); return [e.x1 + a, e.y1 + b]; });
    return [[e.x1, e.y1], [e.x2, e.y2]];
  }

  // ------------------------------------------------------------------ connectivity
  function buildNodes(elements) {
    const key = (p) => p[0] + "," + p[1];
    const parent = new Map();
    const find = (k) => { while (parent.get(k) !== k) { parent.set(k, parent.get(parent.get(k))); k = parent.get(k); } return k; };
    const add = (k) => { if (!parent.has(k)) parent.set(k, k); };
    const union = (a, b) => { add(a); add(b); const ra = find(a), rb = find(b); if (ra !== rb) parent.set(ra, rb); };
    const pts = [];
    for (const e of elements) for (const p of terminals(e)) { add(key(p)); pts.push(p); }
    for (const e of elements) {
      if (e.type === "wire" || (e.type === "switch" && false)) union(key([e.x1, e.y1]), key([e.x2, e.y2]));
    }
    // a terminal landing in the middle of a wire connects to it (T-junctions)
    for (const e of elements) {
      if (e.type !== "wire") continue;
      for (const p of pts) {
        if (onSegment(p, [e.x1, e.y1], [e.x2, e.y2])) union(key(p), key([e.x1, e.y1]));
      }
    }
    const groundKeys = elements.filter((e) => e.type === "ground").map((e) => find(key([e.x1, e.y1])));
    const ids = new Map();
    let n = 1;
    for (const k of parent.keys()) {
      const r = find(k);
      if (!ids.has(r)) ids.set(r, groundKeys.includes(r) ? 0 : n++);
    }
    let hasGround = groundKeys.length > 0;
    let N = n;
    // no ground drawn: use the negative terminal of the first source (or the first node) as reference
    if (!hasGround && ids.size) {
      const src = elements.find((e) => e.type === "vsource" || e.type === "acsource");
      const ref = src ? find(key([src.x1, src.y1])) : [...ids.keys()][0];
      const old = ids.get(ref);
      for (const [k, v] of ids) { if (v === old) ids.set(k, 0); else if (v > old) ids.set(k, v - 1); }
      N = n - 1;
    }
    const nodeOf = (p) => ids.get(find(key(p)));
    return { nodeOf, N, hasGround, count: N };
  }
  function onSegment(p, a, b) {
    const [px, py] = p, [ax, ay] = a, [bx, by] = b;
    if ((px === ax && py === ay) || (px === bx && py === by)) return false;
    const cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax);
    if (Math.abs(cross) > 1e-9) return false;
    const dot = (px - ax) * (bx - ax) + (py - ay) * (by - ay);
    return dot > 0 && dot < (bx - ax) ** 2 + (by - ay) ** 2;
  }

  // ------------------------------------------------------------------ dense LU (real and complex)
  function luSolve(A, b, n) {
    // in place on copies; partial pivoting. Returns x or null if singular.
    const M = A.map((r) => r.slice()), x = b.slice();
    for (let k = 0; k < n; k++) {
      let p = k, mx = Math.abs(M[k][k]);
      for (let i = k + 1; i < n; i++) if (Math.abs(M[i][k]) > mx) { mx = Math.abs(M[i][k]); p = i; }
      if (mx < 1e-300) return null;
      if (p !== k) { [M[p], M[k]] = [M[k], M[p]]; [x[p], x[k]] = [x[k], x[p]]; }
      const piv = M[k][k];
      for (let i = k + 1; i < n; i++) {
        const f = M[i][k] / piv;
        if (f === 0) continue;
        const Mi = M[i], Mk = M[k];
        for (let j = k; j < n; j++) Mi[j] -= f * Mk[j];
        x[i] -= f * x[k];
      }
    }
    for (let i = n - 1; i >= 0; i--) {
      let s = x[i];
      for (let j = i + 1; j < n; j++) s -= M[i][j] * x[j];
      x[i] = s / M[i][i];
    }
    return x;
  }
  function luSolveC(Ar, Ai, br, bi, n) {
    const R = Ar.map((r) => r.slice()), I = Ai.map((r) => r.slice()), xr = br.slice(), xi = bi.slice();
    for (let k = 0; k < n; k++) {
      let p = k, mx = Math.hypot(R[k][k], I[k][k]);
      for (let i = k + 1; i < n; i++) { const m = Math.hypot(R[i][k], I[i][k]); if (m > mx) { mx = m; p = i; } }
      if (mx < 1e-300) return null;
      if (p !== k) { [R[p], R[k]] = [R[k], R[p]]; [I[p], I[k]] = [I[k], I[p]]; [xr[p], xr[k]] = [xr[k], xr[p]]; [xi[p], xi[k]] = [xi[k], xi[p]]; }
      const pr = R[k][k], pi = I[k][k], pd = pr * pr + pi * pi;
      for (let i = k + 1; i < n; i++) {
        const ar = R[i][k], ai = I[i][k];
        if (ar === 0 && ai === 0) continue;
        const fr = (ar * pr + ai * pi) / pd, fi = (ai * pr - ar * pi) / pd;
        for (let j = k; j < n; j++) {
          R[i][j] -= fr * R[k][j] - fi * I[k][j];
          I[i][j] -= fr * I[k][j] + fi * R[k][j];
        }
        xr[i] -= fr * xr[k] - fi * xi[k];
        xi[i] -= fr * xi[k] + fi * xr[k];
      }
    }
    for (let i = n - 1; i >= 0; i--) {
      let sr = xr[i], si = xi[i];
      for (let j = i + 1; j < n; j++) { sr -= R[i][j] * xr[j] - I[i][j] * xi[j]; si -= R[i][j] * xi[j] + I[i][j] * xr[j]; }
      const dr = R[i][i], di = I[i][i], dd = dr * dr + di * di;
      xr[i] = (sr * dr + si * di) / dd; xi[i] = (si * dr - sr * di) / dd;
    }
    return [xr, xi];
  }

  // ------------------------------------------------------------------ device models
  function pnjlim(vnew, vold, vt, vcrit) {
    // SPICE junction voltage limiting: keeps exp() from exploding between Newton steps
    if (vnew > vcrit && Math.abs(vnew - vold) > 2 * vt) {
      if (vold > 0) {
        const arg = 1 + (vnew - vold) / vt;
        vnew = arg > 0 ? vold + vt * Math.log(arg) : vcrit;
      } else vnew = vt * Math.log(vnew / vt);
    }
    return vnew;
  }
  function diodeIV(v, is, n) {
    const nvt = n * VT;
    if (v > 40 * nvt) { // linear continuation past 40 nVt keeps numbers finite
      const e = Math.exp(40), i0 = is * (e - 1), g0 = is * e / nvt;
      return [i0 + g0 * (v - 40 * nvt), g0];
    }
    const e = Math.exp(v / nvt);
    return [is * (e - 1), is * e / nvt];
  }
  function bjt(vbe, vbc, P) { // NPN Ebers-Moll transport model; currents INTO the device at B, C, E
    const [ife, gfe] = diodeIV(vbe, P.is, 1), [ifc, gfc] = diodeIV(vbc, P.is, 1);
    const bf = P.beta, br = P.br || 1;
    const ic = ife - ifc - ifc / br, ib = ife / bf + ifc / br;
    // derivatives wrt vbe, vbc
    const dic_dvbe = gfe, dic_dvbc = -gfc - gfc / br, dib_dvbe = gfe / bf, dib_dvbc = gfc / br;
    return { ib, ic, dib_dvbe, dib_dvbc, dic_dvbe, dic_dvbc };
  }
  function mosfet(vgs, vds, P) { // NMOS level 1, vds >= 0; returns id (drain→source) and gm, gds
    const vt = P.vt, k = P.k, lam = P.lambda || 0;
    const vov = vgs - vt;
    if (vov <= 0) return { id: 0, gm: 0, gds: 0 };
    if (vds < vov) {
      const id = k * (vov * vds - vds * vds / 2) * (1 + lam * vds);
      const gm = k * vds * (1 + lam * vds);
      const gds = k * (vov - vds) * (1 + lam * vds) + k * (vov * vds - vds * vds / 2) * lam;
      return { id, gm, gds };
    }
    const id = k / 2 * vov * vov * (1 + lam * vds);
    return { id, gm: k * vov * (1 + lam * vds), gds: k / 2 * vov * vov * lam };
  }

  const DEFAULTS = {
    resistor: { r: 1000 }, capacitor: { c: 1e-6 }, inductor: { l: 1e-3 }, vsource: { v: 5 }, isource: { i: 1e-3 },
    acsource: { amp: 1, freq: 1000, offset: 0, phase: 0, wave: "sine" }, switch: { closed: true },
    diode: { is: 2.52e-9, n: 1.752 }, led: { is: 1e-18, n: 2, color: "red" },
    npn: { beta: 100, is: 1e-14 }, pnp: { beta: 100, is: 1e-14 }, nmos: { vt: 1.5, k: 0.02, lambda: 0.01 }, pmos: { vt: 1.5, k: 0.02, lambda: 0.01 },
    opamp: { gain: 1e5, vmax: 15, vmin: -15 }, wire: {}, ground: {}, probe: {},
  };
  const NONLINEAR = new Set(["diode", "led", "npn", "pnp", "nmos", "pmos", "opamp"]);

  // ------------------------------------------------------------------ the simulator
  class Circuit {
    constructor(elements) {
      this.load(elements);
    }
    load(elements) {
      this.elements = elements.map((e, i) => ({ ...e, id: e.id ?? i, p: { ...(DEFAULTS[e.type] || {}), ...(e.p || {}) } }));
      for (const e of this.elements) for (const k of Object.keys(e.p)) {
        if (typeof e.p[k] === "string" && !["wave", "color", "label"].includes(k)) e.p[k] = parseValue(e.p[k]);
      }
      const nodes = buildNodes(this.elements);
      this.nodeCount = nodes.N;
      this.hasGround = nodes.hasGround;
      this.extra = 0;
      for (const e of this.elements) {
        e.nodes = terminals(e).map((p) => nodes.nodeOf(p));
        if (e.type === "vsource" || e.type === "acsource" || e.type === "opamp") e.branch = this.nodeCount - 1 + this.extra++;
        e.state = { v: 0, i: 0 };
      }
      this.size = this.nodeCount - 1 + this.extra;
      this.nonlinear = this.elements.some((e) => NONLINEAR.has(e.type));
      this.t = 0;
      this.x = new Array(this.size).fill(0);
      this.lastLU = null;
      this.warnings = this.checks();
      return this;
    }
    checks() {
      const w = [];
      if (!this.hasGround && this.elements.length) w.push("No ground: using a source's − terminal as 0 V.");
      // terminals that touch nothing else
      const count = new Map();
      for (const e of this.elements) for (const n of e.nodes) count.set(n, (count.get(n) || 0) + 1);
      for (const e of this.elements) {
        if (e.type === "ground" || e.type === "probe") continue;
        e.nodes.forEach((n, k) => { if (n !== 0 && count.get(n) < 2) w.push(`${label(e)} terminal ${k + 1} isn't connected to anything.`); });
      }
      return [...new Set(w)];
    }
    V(n, x = this.x) { return n === 0 ? 0 : x[n - 1]; }

    srcValue(e, t, scale = 1) {
      if (e.type === "vsource") return e.p.v * scale;
      const p = e.p, ph = 2 * Math.PI * p.freq * t + (p.phase || 0) * Math.PI / 180;
      let w = Math.sin(ph);
      if (p.wave === "square") w = Math.sin(ph) >= 0 ? 1 : -1;
      else if (p.wave === "triangle") w = 2 / Math.PI * Math.asin(Math.sin(ph));
      return ((p.offset || 0) + p.amp * w) * scale;
    }

    /* stamp everything for one Newton iteration. mode: "tran" | "dc" */
    assemble(x, mode, dt, scale = 1) {
      const n = this.size, G = Array.from({ length: n }, () => new Float64Array(n)), b = new Float64Array(n);
      const g = (a, c, val) => { if (a > 0 && c > 0) G[a - 1][c - 1] += val; };
      const stampG = (a, c, val) => { g(a, a, val); g(c, c, val); g(a, c, -val); g(c, a, -val); };
      const stampI = (a, c, cur) => { if (a > 0) b[a - 1] -= cur; if (c > 0) b[c - 1] += cur; }; // current cur flows a→c through the element
      for (let i = 1; i < this.nodeCount; i++) G[i - 1][i - 1] += GMIN;
      const V = (k) => (k === 0 ? 0 : x[k - 1]);
      for (const e of this.elements) {
        const [a, c] = e.nodes;
        switch (e.type) {
          case "resistor": stampG(a, c, 1 / Math.max(e.p.r, 1e-9)); break;
          case "switch": stampG(a, c, e.p.closed ? 1e3 : 1e-12); break;
          case "capacitor":
            if (mode === "dc") stampG(a, c, 1e-12);
            else { const geq = 2 * e.p.c / dt; stampG(a, c, geq); stampI(a, c, -(geq * e.state.v + e.state.i)); }
            break;
          case "inductor":
            if (mode === "dc") stampG(a, c, 1e6);
            else { const geq = dt / (2 * e.p.l); stampG(a, c, geq); stampI(a, c, e.state.i + geq * e.state.v); }
            break;
          case "isource": stampI(a, c, e.p.i * scale); break; // current flows from terminal 1 through the source to terminal 2
          case "vsource": case "acsource": {
            // terminal 1 is −, terminal 2 is + : V(+) − V(−) = value
            const k = e.branch;
            if (c > 0) { G[c - 1][k] += 1; G[k][c - 1] += 1; }
            if (a > 0) { G[a - 1][k] -= 1; G[k][a - 1] -= 1; }
            b[k] = this.srcValue(e, this.t + (mode === "tran" ? dt : 0), scale);
            break;
          }
          case "diode": case "led": {
            const vd = V(a) - V(c);
            const [id, gd] = diodeIV(vd, e.p.is, e.p.n);
            stampG(a, c, gd + GMIN);
            stampI(a, c, id - gd * vd);
            break;
          }
          case "npn": case "pnp": {
            const s = e.type === "npn" ? 1 : -1, [B, C, E] = e.nodes;
            const vbe = s * (V(B) - V(E)), vbc = s * (V(B) - V(C));
            const m = bjt(vbe, vbc, e.p);
            // terminal currents into device (npn frame): ib, ic, ie = -(ib+ic); in real frame multiply by s
            const cur = [s * m.ib, s * m.ic, -s * (m.ib + m.ic)];
            // d(current)/d(node voltage): vbe = s(VB-VE), vbc = s(VB-VC) → s factors cancel (s*s=1)
            const dI = (dvbe, dvbc) => [dvbe + dvbc, -dvbc, -dvbe]; // wrt VB, VC, VE
            const J = [dI(m.dib_dvbe, m.dib_dvbc), dI(m.dic_dvbe, m.dic_dvbc)];
            J.push(J[0].map((v, j) => -(v + J[1][j])));
            this.stampNonlinear(G, b, [B, C, E], cur, J, V);
            for (const [p, q] of [[B, E], [B, C]]) stampG(p, q, GMIN);
            break;
          }
          case "nmos": case "pmos": {
            const s = e.type === "nmos" ? 1 : -1, [Gt, D, S] = e.nodes;
            let vgs = s * (V(Gt) - V(S)), vds = s * (V(D) - V(S));
            let swap = false;
            if (vds < 0) { swap = true; vgs = s * (V(Gt) - V(D)); vds = -vds; } // symmetric device: drain and source trade places
            const m = mosfet(vgs, vds, e.p);
            const [dN, sN] = swap ? [S, D] : [D, S];
            // id flows dN → sN (in the device's own frame, times s)
            const id = s * m.id;
            // derivatives wrt (VG, VdN, VsN): vgs' = s(VG - VsN), vds' = s(VdN - VsN)
            const row = [m.gm, m.gds, -(m.gm + m.gds)];
            const cur = [0, id, -id];
            const J = [[0, 0, 0], row, row.map((v) => -v)];
            this.stampNonlinear(G, b, [Gt, dN, sN], cur, J, V);
            stampG(dN, sN, GMIN * 10);
            break;
          }
          case "opamp": {
            const [im, ip, out] = e.nodes, k = e.branch;
            const vd = V(ip) - V(im), A = e.p.gain, hi = e.p.vmax, lo = e.p.vmin;
            const mid = (hi + lo) / 2, half = (hi - lo) / 2;
            const u = A * vd / half, th = Math.tanh(u);
            const f = mid + half * th, fp = A * (1 - th * th);
            // row k: V(out) - fp*(V(ip)-V(im)) = f - fp*vd ; output current enters node out
            if (out > 0) { G[out - 1][k] += 1; G[k][out - 1] += 1; }
            if (ip > 0) G[k][ip - 1] -= fp;
            if (im > 0) G[k][im - 1] += fp;
            b[k] = f - fp * vd;
            break;
          }
        }
      }
      return [G, b];
    }
    stampNonlinear(G, b, nodes, cur, J, V) {
      // currents INTO the device at each terminal (= current leaving the node); KCL: sum_leaving = 0
      const v0 = nodes.map((n) => V(n));
      nodes.forEach((nk, k) => {
        if (nk === 0) return;
        let lin = cur[k];
        nodes.forEach((nj, j) => { lin -= J[k][j] * v0[j]; if (nj > 0) G[nk - 1][nj - 1] += J[k][j]; });
        b[nk - 1] -= lin;
      });
    }

    newton(mode, dt, scale = 1, maxIter = 60) {
      let x = this.x.slice();
      for (let it = 0; it < maxIter; it++) {
        const [G, b] = this.assemble(x, mode, dt, scale);
        const xn = luSolve(G.map((r) => Array.from(r)), Array.from(b), this.size);
        if (!xn) return { ok: false, x, why: "singular" };
        // limit junction swings for convergence
        let maxd = 0;
        for (let i = 0; i < xn.length; i++) {
          let d = xn[i] - x[i];
          if (this.nonlinear && i < this.nodeCount - 1) d = Math.max(-2, Math.min(2, d)); // ≤ 2 V per iteration on node voltages
          const nv = x[i] + d;
          maxd = Math.max(maxd, Math.abs(nv - x[i]) / (1 + Math.abs(nv)));
          x[i] = nv;
        }
        if (!this.nonlinear) return { ok: true, x, it };
        if (maxd < 1e-9) return { ok: true, x, it };
      }
      return { ok: false, x, why: "no convergence" };
    }

    /* ---------- analyses ---------- */
    operatingPoint() {
      const save = this.x;
      this.x = new Array(this.size).fill(0);
      let r = this.newton("dc", 1);
      if (!r.ok) { // source stepping
        this.x = new Array(this.size).fill(0);
        for (let s = 0.1; s <= 1.0001; s += 0.1) { this.x = this.newton("dc", 1, s, 120).x; }
        r = this.newton("dc", 1, 1, 200);
      }
      const op = r.x;
      this.x = save;
      return { ok: r.ok, x: op, voltages: this.nodeVoltages(op), currents: this.currents(op, "dc"), why: r.why };
    }
    /* transient from the present state; call reset() first for a fresh start (capacitors discharged) */
    reset(fromOP = false) {
      this.t = 0;
      const op = fromOP ? this.operatingPoint() : null;
      this.x = op ? op.x : new Array(this.size).fill(0);
      for (const e of this.elements) {
        e.state = { v: 0, i: 0 };
        if (op && (e.type === "capacitor" || e.type === "inductor")) {
          const v = this.V(e.nodes[0]) - this.V(e.nodes[1]);
          e.state = { v: e.type === "capacitor" ? v : 0, i: e.type === "inductor" ? op.currents[e.id] : 0 };
        }
      }
    }
    step(dt) {
      const r = this.newton("tran", dt);
      if (!r.ok && this.nonlinear) { // retry with smaller steps
        for (let k = 0; k < 4; k++) this.step(dt / 4);
        return;
      }
      this.x = r.x;
      for (const e of this.elements) { // update companion-model state
        const v = this.V(e.nodes[0]) - this.V(e.nodes[1]);
        if (e.type === "capacitor") { const geq = 2 * e.p.c / dt; e.state.i = geq * v - (geq * e.state.v + e.state.i); e.state.v = v; }
        else if (e.type === "inductor") { const geq = dt / (2 * e.p.l); e.state.i = e.state.i + geq * (v + e.state.v); e.state.v = v; }
      }
      this.t += dt;
    }
    nodeVoltages(x = this.x) { const out = [0]; for (let i = 1; i < this.nodeCount; i++) out.push(x[i - 1]); return out; }
    /* current through each element: from terminal 1 to terminal 2 (two-terminal), or per terminal for 3-terminal parts */
    currents(x = this.x, mode = "tran") {
      const V = (n) => (n === 0 ? 0 : x[n - 1]);
      const out = {};
      for (const e of this.elements) {
        const [a, c] = e.nodes, v = V(a) - V(c);
        let i = 0;
        switch (e.type) {
          case "resistor": i = v / e.p.r; break;
          case "switch": i = e.p.closed ? v * 1e3 : 0; break;
          case "capacitor": i = mode === "dc" ? 0 : e.state.i; break;
          case "inductor": i = mode === "dc" ? v * 1e6 : e.state.i; break;
          case "isource": i = e.p.i; break;
          case "vsource": case "acsource": i = -x[e.branch]; break; // through the source from − to + (positive when it delivers power)
          case "diode": case "led": i = diodeIV(v, e.p.is, e.p.n)[0]; break;
          case "npn": case "pnp": {
            const s = e.type === "npn" ? 1 : -1, [B, C, E] = e.nodes;
            const m = bjt(s * (V(B) - V(E)), s * (V(B) - V(C)), e.p);
            out[e.id] = { ib: s * m.ib, ic: s * m.ic, ie: -s * (m.ib + m.ic) };
            continue;
          }
          case "nmos": case "pmos": {
            const s = e.type === "nmos" ? 1 : -1, [Gt, D, S] = e.nodes;
            let vgs = s * (V(Gt) - V(S)), vds = s * (V(D) - V(S)), sign = 1;
            if (vds < 0) { vgs = s * (V(Gt) - V(D)); vds = -vds; sign = -1; }
            out[e.id] = { id: s * sign * mosfet(vgs, vds, e.p).id };
            continue;
          }
          case "opamp": out[e.id] = { iout: -x[e.branch] }; continue;
          case "wire": i = NaN; break;
        }
        out[e.id] = i;
      }
      return out;
    }

    /* AC sweep: small-signal around the operating point. The AC input is every acsource (amplitude = its amp, phase 0). */
    acSweep(probeNode, fstart = 10, fstop = 1e6, perDecade = 20, refNode = 0) {
      const op = this.operatingPoint();
      const x0 = op.x, V0 = (n) => (n === 0 ? 0 : x0[n - 1]);
      const n = this.size, freqs = [], mag = [], phase = [];
      const dec = Math.log10(fstop / fstart), N = Math.max(2, Math.round(dec * perDecade) + 1);
      for (let k = 0; k < N; k++) freqs.push(fstart * Math.pow(10, dec * k / (N - 1)));
      for (const f of freqs) {
        const w = 2 * Math.PI * f;
        const Gr = Array.from({ length: n }, () => new Array(n).fill(0)), Gi = Array.from({ length: n }, () => new Array(n).fill(0));
        const br = new Array(n).fill(0), bi = new Array(n).fill(0);
        const add = (M, a, c, v) => { if (a > 0 && c > 0) M[a - 1][c - 1] += v; };
        const adm = (a, c, re, im) => { for (const [p, q, s] of [[a, a, 1], [c, c, 1], [a, c, -1], [c, a, -1]]) { add(Gr, p, q, s * re); add(Gi, p, q, s * im); } };
        for (let i = 1; i < this.nodeCount; i++) Gr[i - 1][i - 1] += GMIN;
        for (const e of this.elements) {
          const [a, c] = e.nodes;
          switch (e.type) {
            case "resistor": adm(a, c, 1 / e.p.r, 0); break;
            case "switch": adm(a, c, e.p.closed ? 1e3 : 1e-12, 0); break;
            case "capacitor": adm(a, c, 0, w * e.p.c); break;
            case "inductor": adm(a, c, 0, -1 / (w * e.p.l)); break;
            case "diode": case "led": adm(a, c, diodeIV(V0(a) - V0(c), e.p.is, e.p.n)[1] + GMIN, 0); break;
            case "vsource": case "acsource": {
              const k = e.branch;
              if (c > 0) { Gr[c - 1][k] += 1; Gr[k][c - 1] += 1; }
              if (a > 0) { Gr[a - 1][k] -= 1; Gr[k][a - 1] -= 1; }
              br[k] = e.type === "acsource" ? e.p.amp : 0;
              break;
            }
            case "npn": case "pnp": {
              const s = e.type === "npn" ? 1 : -1, [B, C, E] = e.nodes;
              const m = bjt(s * (V0(B) - V0(E)), s * (V0(B) - V0(C)), e.p);
              const dI = (dvbe, dvbc) => [dvbe + dvbc, -dvbc, -dvbe];
              const J = [dI(m.dib_dvbe, m.dib_dvbc), dI(m.dic_dvbe, m.dic_dvbc)];
              J.push(J[0].map((v, j) => -(v + J[1][j])));
              [B, C, E].forEach((nk, kk) => [B, C, E].forEach((nj, j) => add(Gr, nk, nj, J[kk][j])));
              break;
            }
            case "nmos": case "pmos": {
              const s = e.type === "nmos" ? 1 : -1, [Gt, D, S] = e.nodes;
              let vgs = s * (V0(Gt) - V0(S)), vds = s * (V0(D) - V0(S)), dN = D, sN = S;
              if (vds < 0) { vgs = s * (V0(Gt) - V0(D)); vds = -vds; dN = S; sN = D; }
              const m = mosfet(vgs, vds, e.p), row = [m.gm, m.gds, -(m.gm + m.gds)];
              const nodes = [Gt, dN, sN], J = [[0, 0, 0], row, row.map((v) => -v)];
              nodes.forEach((nk, kk) => nodes.forEach((nj, j) => add(Gr, nk, nj, J[kk][j])));
              adm(dN, sN, GMIN * 10, 0);
              break;
            }
            case "opamp": {
              const [im, ip, out] = e.nodes, k = e.branch, half = (e.p.vmax - e.p.vmin) / 2, mid = (e.p.vmax + e.p.vmin) / 2;
              const th = Math.tanh(e.p.gain * (V0(ip) - V0(im)) / half), fp = e.p.gain * (1 - th * th);
              void mid;
              if (out > 0) { Gr[out - 1][k] += 1; Gr[k][out - 1] += 1; }
              if (ip > 0) Gr[k][ip - 1] -= fp;
              if (im > 0) Gr[k][im - 1] += fp;
              break;
            }
          }
        }
        const sol = luSolveC(Gr, Gi, br, bi, n);
        if (!sol) { mag.push(NaN); phase.push(NaN); continue; }
        const vr = (probeNode ? sol[0][probeNode - 1] : 0) - (refNode ? sol[0][refNode - 1] : 0);
        const vi = (probeNode ? sol[1][probeNode - 1] : 0) - (refNode ? sol[1][refNode - 1] : 0);
        const amp = this.elements.filter((e) => e.type === "acsource").reduce((s, e) => Math.max(s, e.p.amp), 0) || 1;
        mag.push(20 * Math.log10(Math.hypot(vr, vi) / amp + 1e-300));
        phase.push(Math.atan2(vi, vr) * 180 / Math.PI);
      }
      // unwrap phase for a readable plot
      for (let k = 1; k < phase.length; k++) { while (phase[k] - phase[k - 1] > 180) phase[k] -= 360; while (phase[k] - phase[k - 1] < -180) phase[k] += 360; }
      return { freqs, mag, phase, op };
    }

    /* a SPICE-style netlist with node names, for the tutor (and for ngspice later) */
    netlist(names) {
      const nn = (k) => (k === 0 ? "0" : (names && names[k]) || `n${k}`);
      const L = [];
      const cnt = {};
      const nm = (e, pre) => (e.p.label || `${pre}${(cnt[pre] = (cnt[pre] || 0) + 1)}`);
      for (const e of this.elements) {
        const [a, c] = e.nodes;
        switch (e.type) {
          case "resistor": L.push(`${nm(e, "R")} ${nn(a)} ${nn(c)} ${fmt(e.p.r, "").replace(" ", "").replace("µ", "u")}`); break;
          case "capacitor": L.push(`${nm(e, "C")} ${nn(a)} ${nn(c)} ${fmt(e.p.c, "").replace(" ", "").replace("µ", "u")}`); break;
          case "inductor": L.push(`${nm(e, "L")} ${nn(a)} ${nn(c)} ${fmt(e.p.l, "").replace(" ", "").replace("µ", "u")}`); break;
          case "vsource": L.push(`${nm(e, "V")} ${nn(c)} ${nn(a)} DC ${e.p.v}`); break;
          case "acsource": L.push(`${nm(e, "V")} ${nn(c)} ${nn(a)} ${e.p.wave.toUpperCase()}(offset=${e.p.offset} amp=${e.p.amp} f=${e.p.freq}) AC ${e.p.amp}`); break;
          case "isource": L.push(`${nm(e, "I")} ${nn(a)} ${nn(c)} DC ${e.p.i}`); break;
          case "switch": L.push(`${nm(e, "S")} ${nn(a)} ${nn(c)} ${e.p.closed ? "closed" : "open"}`); break;
          case "diode": L.push(`${nm(e, "D")} ${nn(a)} ${nn(c)} D(Is=${e.p.is} n=${e.p.n})`); break;
          case "led": L.push(`${nm(e, "D")} ${nn(a)} ${nn(c)} LED(${e.p.color})`); break;
          case "npn": case "pnp": L.push(`${nm(e, "Q")} C=${nn(e.nodes[1])} B=${nn(e.nodes[0])} E=${nn(e.nodes[2])} ${e.type.toUpperCase()}(β=${e.p.beta})`); break;
          case "nmos": case "pmos": L.push(`${nm(e, "M")} D=${nn(e.nodes[1])} G=${nn(e.nodes[0])} S=${nn(e.nodes[2])} ${e.type.toUpperCase()}(Vt=${e.p.vt} k=${e.p.k})`); break;
          case "opamp": L.push(`${nm(e, "U")} in-=${nn(e.nodes[0])} in+=${nn(e.nodes[1])} out=${nn(e.nodes[2])} OPAMP(A=${e.p.gain}, rails ${e.p.vmin}..${e.p.vmax} V)`); break;
        }
      }
      return L.join("\n");
    }
  }
  function label(e) {
    const names = { resistor: "Resistor", capacitor: "Capacitor", inductor: "Inductor", vsource: "Voltage source", acsource: "AC source",
                    isource: "Current source", switch: "Switch", diode: "Diode", led: "LED", npn: "NPN transistor", pnp: "PNP transistor",
                    nmos: "NMOS", pmos: "PMOS", opamp: "Op-amp", wire: "Wire", ground: "Ground", probe: "Probe" };
    return (e.p && e.p.label) || names[e.type] || e.type;
  }

  const api = { Circuit, parseValue, fmt, terminals, buildNodes, DEFAULTS, label, rotPt, THREE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.CircuitEngine = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
