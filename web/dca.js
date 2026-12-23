// Inlegstrategie - dezelfde regel als dca.py (de referentie).
// check_shift.mjs controleert in elke run dat beide hetzelfde uitkomen.

const EPS = 1e-12;
const col = (m, i) => m.map((series) => series[i]);

export function chooseBuys(rel, values, total, contribution, m, cap) {
  const order = rel.map((_, i) => i).sort((a, b) => (rel[b] - rel[a]) || (a - b));
  const part = contribution / m;
  const out = [];
  for (const i of order) {
    if (out.length >= m || rel[i] <= 0) break;
    if ((values[i] + part) / (total + contribution) <= cap + EPS) out.push(i);
  }
  return out;
}

export function runDca(data, { n, m, cap, costRate }) {
  const { prices, bench, start } = data;
  const T = data.dates.length, S = prices.length;
  const units = new Array(S).fill(0);
  let benchUnits = 0, costs = 0, invested = 0, twr = 1, prevAfter = null;
  const value = [], twrs = [], inv = [], buys = [], sectorValues = [];
  for (let i = start; i < T; i++) {
    const pi = col(prices, i);
    const values = units.map((u, j) => u * pi[j]);
    const total = values.reduce((s, x) => s + x, 0) + benchUnits * bench[i];
    if (prevAfter !== null && prevAfter > 0) twr *= total / prevAfter;
    const br = bench[i] / bench[i - n];
    const rel = pi.map((p, j) => (p / prices[j][i - n]) / br - 1);
    const b = chooseBuys(rel, values, total, 1, m, cap);
    const net = 1 - costRate;
    for (const s of b) units[s] += (net / m) / pi[s];
    benchUnits += (net * (m - b.length) / m) / bench[i];
    costs += costRate;
    invested += 1;
    const secVals = units.map((u, j) => u * pi[j]);
    const after = secVals.reduce((s, x) => s + x, 0) + benchUnits * bench[i];
    prevAfter = after;
    value.push(after); twrs.push(twr); inv.push(invested);
    buys.push(b.map((s) => data.sectors[s]));
    sectorValues.push(secVals);
  }
  const last = sectorValues.at(-1);
  return { value, twr: twrs, invested: inv, buys, costsPaid: costs,
           sectorValuesNow: last, acwiValueNow: value.at(-1) - last.reduce((s, x) => s + x, 0) };
}

export function benchDca(data, { costRate }) {
  const { bench, start } = data;
  let units = 0, invested = 0, twr = 1, prevAfter = null;
  const value = [], twrs = [], inv = [];
  for (let i = start; i < bench.length; i++) {
    const total = units * bench[i];
    if (prevAfter !== null && prevAfter > 0) twr *= total / prevAfter;
    units += (1 - costRate) / bench[i];
    invested += 1;
    prevAfter = units * bench[i];
    value.push(prevAfter); twrs.push(twr); inv.push(invested);
  }
  return { value, twr: twrs, invested: inv };
}
