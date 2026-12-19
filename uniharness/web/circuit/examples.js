/* Example circuits (grid units). Each is checked by tests/js/circuit_examples_test.js. */
(function (root) {
  const W = (x1, y1, x2, y2) => ({ type: "wire", x1, y1, x2, y2 });
  const P = (type, x1, y1, x2, y2, p = {}) => ({ type, x1, y1, x2, y2, p });
  const G = (x, y) => ({ type: "ground", x1: x, y1: y });
  const T = (type, x, y, p = {}, rot = 0, flip = false) => ({ type, x1: x, y1: y, rot, flip, p });
  const EX = {
    divider: {
      title: "Voltage divider", run: true,
      elements: [P("vsource", 2, 10, 2, 2, { v: 10 }), W(2, 2, 10, 2), P("resistor", 10, 2, 10, 6, { r: "1k" }), P("resistor", 10, 6, 10, 10, { r: "2k" }),
                 W(10, 10, 2, 10), G(2, 10), P("probe", 10, 6, 14, 6, { label: "Vout" }), W(14, 6, 14, 10), W(14, 10, 10, 10)],
      scope: [{ node: [10, 6] }],
    },
    rc: {
      title: "RC charging (flip the switch)", run: true,
      elements: [P("vsource", 2, 10, 2, 2, { v: 5 }), P("switch", 2, 2, 6, 2, { closed: true }), P("resistor", 6, 2, 12, 2, { r: "1k" }),
                 P("capacitor", 12, 2, 12, 10, { c: "100u" }), W(12, 10, 2, 10), G(2, 10)],
      scope: [{ node: [12, 2] }, { element: 2 }], speed: 40,
    },
    rlc: {
      title: "Series RLC ringing", run: true,
      elements: [P("acsource", 2, 10, 2, 2, { amp: 2.5, offset: 2.5, freq: 50, wave: "square" }), P("resistor", 2, 2, 6, 2, { r: "10" }),
                 P("inductor", 6, 2, 12, 2, { l: "10m" }), P("capacitor", 12, 2, 12, 10, { c: "10u" }), W(12, 10, 2, 10), G(2, 10)],
      scope: [{ node: [12, 2] }, { node: [2, 2] }], dt: 2e-6, speed: 60,
    },
    rectifier: {
      title: "Half-wave rectifier + smoothing", run: true,
      elements: [P("acsource", 2, 10, 2, 2, { amp: 10, freq: 50 }), P("diode", 2, 2, 8, 2), P("capacitor", 8, 2, 8, 10, { c: "100u" }),
                 W(8, 2, 12, 2), P("resistor", 12, 2, 12, 10, { r: "1k" }), W(12, 10, 2, 10), G(2, 10)],
      scope: [{ node: [2, 2] }, { node: [8, 2] }], dt: 2e-5, speed: 40,
    },
    led: {
      title: "LED with a current-limiting resistor", run: true,
      elements: [P("vsource", 2, 10, 2, 2, { v: 9 }), P("resistor", 2, 2, 10, 2, { r: "330", label: "R" }), P("led", 10, 2, 10, 10, { color: "red" }),
                 W(10, 10, 2, 10), G(2, 10)],
      scope: [],
    },
    ce_amp: {
      title: "Common-emitter amplifier (NPN)", run: true,
      elements: [
        P("vsource", 22, 16, 22, 2, { v: 12, label: "VCC" }), W(22, 2, 16, 2), W(16, 2, 10, 2),
        P("resistor", 10, 2, 10, 8, { r: "47k", label: "R1" }), P("resistor", 10, 8, 10, 16, { r: "10k", label: "R2" }),
        P("resistor", 16, 2, 16, 6, { r: "2.2k", label: "RC" }), T("npn", 14, 8, { beta: 150 }),
        W(10, 8, 14, 8), P("resistor", 16, 10, 16, 16, { r: "470", label: "RE" }), P("capacitor", 18, 10, 18, 16, { c: "100u", label: "CE" }), W(16, 10, 18, 10),
        P("capacitor", 4, 8, 10, 8, { c: "10u", label: "Cin" }), P("acsource", 4, 16, 4, 8, { amp: 0.01, freq: 1000, label: "vin" }),
        W(4, 16, 10, 16), W(10, 16, 16, 16), W(16, 16, 18, 16), W(18, 16, 22, 16), G(10, 16),
      ],
      scope: [{ node: [16, 6] }, { node: [4, 8] }], dt: 1e-5, speed: 20, start: "op", ac: { probe: [16, 6], fstart: 10, fstop: 1e6 },
    },
    inverting: {
      title: "Inverting op-amp (gain −10)", run: true,
      elements: [P("acsource", 2, 10, 2, 2, { amp: 0.5, freq: 200 }), P("resistor", 2, 2, 8, 2, { r: "1k", label: "Rin" }), W(8, 2, 8, 4),
                 T("opamp", 8, 5), P("resistor", 8, 2, 12, 2, { r: "10k", label: "Rf" }), W(12, 2, 12, 5), W(8, 6, 8, 10), W(8, 10, 2, 10), G(2, 10),
                 W(12, 5, 14, 5), P("resistor", 14, 5, 14, 10, { r: "10k", label: "RL" }), W(14, 10, 8, 10)],
      scope: [{ node: [2, 2] }, { node: [14, 5] }], dt: 2e-5, speed: 20,
    },
    lowpass: {
      title: "RC low-pass filter (try the AC sweep)", run: true,
      elements: [P("acsource", 2, 10, 2, 2, { amp: 1, freq: 1000 }), P("resistor", 2, 2, 8, 2, { r: "1k" }), P("capacitor", 8, 2, 8, 10, { c: "159n" }),
                 W(8, 10, 2, 10), G(2, 10)],
      scope: [{ node: [2, 2] }, { node: [8, 2] }], dt: 1e-5, speed: 10, ac: { probe: [8, 2], fstart: 10, fstop: 1e6 },
    },
  };
  root.CircuitExamples = EX;
  if (typeof module !== "undefined" && module.exports) module.exports = EX;
})(typeof globalThis !== "undefined" ? globalThis : this);
