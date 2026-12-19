// Every example must load without warnings, find an operating point, and run 2000 steps with finite values.
const E = require("../../uniharness/web/circuit/engine.js");
const EX = require("../../uniharness/web/circuit/examples.js");
let fails = 0;
for (const [name, ex] of Object.entries(EX)) {
  const c = new E.Circuit(ex.elements);
  if (c.warnings.length) { fails++; console.log("FAIL", name, "warnings:", c.warnings); }
  const op = c.operatingPoint();
  if (!op.ok) { fails++; console.log("FAIL", name, "no operating point", op.why); }
  c.reset();
  const t0 = Date.now();
  for (let k = 0; k < 2000; k++) c.step(ex.dt || 1e-5);
  const bad = c.x.some((v) => !isFinite(v));
  if (bad) { fails++; console.log("FAIL", name, "non-finite"); }
  const nodeOf = (p) => E.buildNodes(c.elements).nodeOf(p);
  const sc = (ex.scope || []).map((s) => (s.node ? `${s.node} → ${c.V(nodeOf(s.node)).toFixed(3)} V` : `el${s.element}`)).join(", ");
  console.log(`${name}: ${c.nodeCount} nodes, op ok=${op.ok}, 2000 steps in ${Date.now() - t0} ms, t=${E.fmt(c.t, "s")} ${sc}`);
  if (name === "ce_amp") {
    const vc = op.voltages[nodeOf([16, 6])], vb = op.voltages[nodeOf([14, 8])], ve = op.voltages[nodeOf([16, 10])];
    console.log(`  CE bias: VB=${vb.toFixed(2)} VE=${ve.toFixed(2)} VC=${vc.toFixed(2)}`);
    const ac = c.acSweep(nodeOf([16, 6]), 1000, 1000, 1);
    console.log(`  gain at 1 kHz: ${ac.mag[0].toFixed(1)} dB`);
    if (!(vc > 3 && vc < 11)) { fails++; console.log("FAIL CE bias out of active region"); }
    if (!(ac.mag[0] > 30)) { fails++; console.log("FAIL CE gain too small"); }
  }
  if (name === "led") {
    const i = op.currents[1];
    console.log(`  LED current ${E.fmt(i, "A")}`);
    if (!(i > 0.015 && i < 0.025)) { fails++; console.log("FAIL LED current"); }
  }
}
console.log(fails ? `${fails} failed` : "all examples ok");
process.exit(fails ? 1 : 0);
