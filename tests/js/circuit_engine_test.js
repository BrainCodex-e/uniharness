// Engine checks against hand-derived answers. Run: node tests/js/circuit_engine_test.js
const E = require("../../uniharness/web/circuit/engine.js");
let fails = 0, passes = 0;
function near(name, got, want, tol) {
  const ok = Math.abs(got - want) <= tol * Math.max(1, Math.abs(want));
  if (ok) passes++; else { fails++; console.log(`FAIL ${name}: got ${got}, want ${want}`); }
}
const W = (x1, y1, x2, y2) => ({ type: "wire", x1, y1, x2, y2 });
const P = (type, x1, y1, x2, y2, p = {}) => ({ type, x1, y1, x2, y2, p });
const G = (x, y) => ({ type: "ground", x1: x, y1: y });

// values
near("parse 4.7k", E.parseValue("4.7k"), 4700, 1e-12); near("parse 10u", E.parseValue("10uF"), 1e-5, 1e-12);
near("parse 1meg", E.parseValue("1meg"), 1e6, 1e-12); near("parse 2.2mH", E.parseValue("2.2mH"), 2.2e-3, 1e-12);
near("parse 1f", E.parseValue("1f"), 1e-15, 1e-12); near("parse 5V", E.parseValue("5V"), 5, 1e-12);

// 1) divider: 10 V, 1k over 2k -> 6.667 V; source delivers 3.333 mA
let c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 10 }), P("resistor", 0, 0, 4, 0, { r: "1k" }), P("resistor", 4, 0, 4, 4, { r: "2k" }), W(4, 4, 0, 4), G(0, 4)]);
let op = c.operatingPoint();
near("divider node", op.voltages[c.elements[2].nodes[0]], 20 / 3, 1e-6);
near("divider source current", op.currents[0], 10 / 3000, 1e-6);

// 2) RC charging: after one tau, v = 5(1-1/e)
c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 5 }), P("resistor", 0, 0, 4, 0, { r: 1000 }), P("capacitor", 4, 0, 4, 4, { c: 1e-6 }), W(4, 4, 0, 4), G(0, 4)]);
c.reset();
const dt = 1e-6;
for (let k = 0; k < 1000; k++) c.step(dt);
near("RC at tau", c.V(c.elements[2].nodes[0]), 5 * (1 - Math.exp(-1)), 2e-3);

// 3) series RLC ringing: period 2π√(LC)
c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 1 }), P("resistor", 0, 0, 2, 0, { r: 1 }), P("inductor", 2, 0, 4, 0, { l: 1e-3 }), P("capacitor", 4, 0, 4, 4, { c: 1e-6 }), W(4, 4, 0, 4), G(0, 4)]);
c.reset();
let prev = 0, crossings = [];
const h = 1e-7;
for (let k = 0; k < 20000; k++) {
  c.step(h);
  const v = c.V(c.elements[3].nodes[0]) - 1;
  if (prev < 0 && v >= 0) crossings.push(c.t);
  prev = v;
}
near("RLC period", crossings[2] - crossings[1], 2 * Math.PI * Math.sqrt(1e-9), 2e-3);

// 4) diode + resistor: 5 V, 1k → Vd ≈ 0.6-0.75 and I = (5-Vd)/1k (Shockley consistency)
c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 5 }), P("resistor", 0, 0, 4, 0, { r: 1000 }), P("diode", 4, 0, 4, 4), W(4, 4, 0, 4), G(0, 4)]);
op = c.operatingPoint();
const vd = op.voltages[c.elements[2].nodes[0]];
const id = 2.52e-9 * (Math.exp(vd / (1.752 * 0.025852)) - 1);
near("diode KCL", id, (5 - vd) / 1000, 1e-4);
if (!(vd > 0.55 && vd < 0.8)) { fails++; console.log("FAIL diode drop", vd); } else passes++;

// 5) NPN common emitter bias: VCC 12, RB 100k from VCC to base, RC 1k, beta 100
//    IB ≈ (12-0.65)/100k ≈ 113 µA → IC ≈ 11.3 mA would saturate with RC=1k (VC would go below 0.2) → use RC=470: VCE ≈ 12-5.3 = 6.7
c = new E.Circuit([
  P("vsource", 0, 10, 0, 0, { v: 12 }),
  W(0, 0, 10, 0), P("resistor", 10, 0, 10, 4, { r: 470 }),       // RC: VCC → collector (10,4)
  P("resistor", 0, 0, 6, 6, { r: "100k" }),                       // RB: VCC → base (6,6)
  { type: "npn", x1: 6, y1: 6, rot: 0, p: { beta: 100 } },        // B(6,6) C(8,4) E(8,8)
  W(8, 4, 10, 4), W(8, 8, 8, 10), W(8, 10, 0, 10), G(0, 10)]);
op = c.operatingPoint();
const vb = op.voltages[c.elements[4].nodes[0]], vc = op.voltages[c.elements[4].nodes[1]];
const ib = (12 - vb) / 100e3, ic = (12 - vc) / 470;
near("BJT beta", ic / ib, 100 * (1 - 0) , 0.05);
if (!(vb > 0.55 && vb < 0.8)) { fails++; console.log("FAIL vbe", vb); } else passes++;

// 6) inverting op-amp: Rin 1k, Rf 10k, vin 0.5 → -5 V
c = new E.Circuit([
  P("vsource", 0, 6, 0, 0, { v: 0.5 }), P("resistor", 0, 0, 4, 0, { r: 1000 }), W(4, 0, 4, 1),   // in- of opamp at (4,1)? opamp at (4,2): in-(4,1) in+(4,3) out(8,2)
  { type: "opamp", x1: 4, y1: 2, rot: 0, p: {} },
  P("resistor", 4, 0, 8, 0, { r: 10000 }), W(8, 0, 8, 2), W(4, 3, 4, 6), W(4, 6, 0, 6), G(0, 6)]);
op = c.operatingPoint();
near("inverting amp", op.voltages[c.elements[3].nodes[2]], -5, 1e-3);

// 7) op-amp saturates at the rail
c.elements[0].p.v = 3; c.load(c.elements.map(({ nodes, state, branch, ...e }) => e));
c.elements[0].p.v = 3;
op = c.operatingPoint();
near("opamp rail", op.voltages[c.elements[3].nodes[2]], -15, 0.02);

// 8) AC: RC low-pass, -3 dB at fc = 1/(2πRC) = 159.15 Hz, phase -45°
c = new E.Circuit([P("acsource", 0, 4, 0, 0, { amp: 1, freq: 100 }), P("resistor", 0, 0, 4, 0, { r: 1000 }), P("capacitor", 4, 0, 4, 4, { c: 1e-6 }), W(4, 4, 0, 4), G(0, 4)]);
const fc = 1 / (2 * Math.PI * 1e-3);
const ac = c.acSweep(c.elements[2].nodes[0], fc, fc, 1);
near("RC -3dB", ac.mag[0], -10 * Math.log10(2), 1e-3);
near("RC phase", ac.phase[0], -45, 1e-3);

// 9) NMOS switch: gate 5 V, drain via 1k from 5 V: triode, VDS small
c = new E.Circuit([P("vsource", 0, 8, 0, 0, { v: 5 }), W(0, 0, 8, 0), P("resistor", 8, 0, 8, 2, { r: 1000 }),
  { type: "nmos", x1: 6, y1: 4, rot: 0, p: { vt: 1.5, k: 0.02 } }, W(0, 0, 0, 4), W(0, 4, 6, 4), W(8, 2, 8, 2), W(8, 6, 8, 8), W(8, 8, 0, 8), G(0, 8)]);
op = c.operatingPoint();
const vds = op.voltages[c.elements[3].nodes[1]];
// triode: (5-vds)/1k = k((3.5)vds - vds²/2)(1+λvds) → solve numerically
let lo = 0, hi = 5;
for (let k = 0; k < 100; k++) { const m = (lo + hi) / 2; const f = (5 - m) / 1000 - 0.02 * (3.5 * m - m * m / 2) * (1 + 0.01 * m); f > 0 ? (lo = m) : (hi = m); }
near("NMOS triode vds", vds, lo, 1e-3);

// 10) no ground → warning, still solves
c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 5 }), P("resistor", 0, 0, 0, 4, { r: 100 })]);
if (!c.warnings.some((w) => /No ground/.test(w))) { fails++; console.log("FAIL no-ground warning"); } else passes++;
// dangling terminal warning
c = new E.Circuit([P("vsource", 0, 4, 0, 0, { v: 5 }), P("resistor", 0, 0, 4, 0, { r: 100 }), G(0, 4)]);
if (!c.warnings.some((w) => /isn't connected/.test(w))) { fails++; console.log("FAIL dangling warning", c.warnings); } else passes++;

// 11) half-wave rectifier with smoothing cap: output ≈ peak - diode drop, ripple small
c = new E.Circuit([P("acsource", 0, 4, 0, 0, { amp: 10, freq: 50 }), P("diode", 0, 0, 4, 0), P("capacitor", 4, 0, 4, 4, { c: 470e-6 }),
  P("resistor", 6, 0, 6, 4, { r: 1000 }), W(4, 0, 6, 0), W(4, 4, 6, 4), W(4, 4, 0, 4), G(0, 4)]);
c.reset();
for (let k = 0; k < 4000; k++) c.step(1e-5); // 2 periods
let vmin = 1e9, vmax = -1e9;
for (let k = 0; k < 2000; k++) { c.step(1e-5); const v = c.V(c.elements[2].nodes[0]); vmin = Math.min(vmin, v); vmax = Math.max(vmax, v); }
if (!(vmax > 9 && vmax < 9.6 && vmax - vmin < 0.6)) { fails++; console.log("FAIL rectifier", vmin, vmax); } else passes++;

console.log(`${passes} passed, ${fails} failed`);
process.exit(fails ? 1 : 0);
