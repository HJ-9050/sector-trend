// Inlegstrategie - dezelfde regel als dca.py (de referentie).
// check_shift.mjs controleert in elke run dat beide hetzelfde uitkomen.

const EPS = 1e-12;
export const TOB = 0.0012;
export const SPREAD = 0.0005;
const col = (m, i) => m.map((series) => series[i]);
const sum = (v) => v.reduce((s, x) => s + x, 0);

// Makelaarsloon per order bij Bolero (tarieven vanaf januari 2026, incl. btw).
export function boleroFee(order, market) {
  if (market === "geen" || order <= 0) return 0;
  if (order <= 250) return 2.5;
  if (order <= 1000) return 5;
  if (order <= 2500) return market === "euronext" ? 7.5 : 15;
  const [per, cap] = market === "euronext" ? [15, 50] : [30, 60];
  return Math.min(cap, per * Math.ceil(order / 10000));
}

export function chooseBuys(rel, values, total, order, m, cap, allowed) {
  const idx = rel.map((_, i) => i).sort((a, b) => (rel[b] - rel[a]) || (a - b));
  const part = order / m;
  const out = [];
  for (const i of idx) {
    if (out.length >= m || rel[i] <= 0) break;
    if (allowed && !allowed[i]) continue;
    if ((values[i] + part) / total <= cap + EPS) out.push(i);
  }
  return out;
}

function buy(order, market, tob, spread) {
  const cost = boleroFee(order, market) + order * (tob + spread);
  return [order - cost, cost];
}

export function runDca(data, { n, m, cap, amount, every, market, tob = TOB, spread = SPREAD, noBuy = [] }) {
  const { prices, bench, start } = data;
  const T = data.dates.length, S = prices.length;
  const allowed = data.sectors.map((s) => !noBuy.includes(s));
  const units = new Array(S).fill(0);
  let benchUnits = 0, cash = 0, costs = 0, invested = 0, twr = 1, orders = 0, prevAfter = null;
  const value = [], twrs = [], inv = [], buys = [];
  let secVals = new Array(S).fill(0);
  for (let i = start; i < T; i++) {
    const pi = col(prices, i);
    const values = units.map((u, j) => u * pi[j]);
    let total = sum(values) + benchUnits * bench[i] + cash;
    if (prevAfter !== null && prevAfter > 0) twr *= total / prevAfter;
    cash += amount;
    invested += amount;
    total += amount;
    let b = [];
    if ((i - start) % every === 0) {
      const order = cash;
      const br = bench[i] / bench[i - n];
      const rel = pi.map((p, j) => (p / prices[j][i - n]) / br - 1);
      b = chooseBuys(rel, values, total, order, m, cap, allowed);
      const part = order / m;
      for (const s of b) {
        const [net, cost] = buy(part, market, tob, spread);
        units[s] += net / pi[s];
        costs += cost;
        orders++;
      }
      const rest = order - part * b.length;
      if (rest > EPS) {
        const [net, cost] = buy(rest, market, tob, spread);
        benchUnits += net / bench[i];
        costs += cost;
        orders++;
      }
      cash = 0;
    }
    secVals = units.map((u, j) => u * pi[j]);
    const after = sum(secVals) + benchUnits * bench[i] + cash;
    prevAfter = after;
    value.push(after); twrs.push(twr); inv.push(invested);
    buys.push(b.map((s) => data.sectors[s]));
  }
  const acwiNow = benchUnits * bench[T - 1];
  return { value, twr: twrs, invested: inv, buys, costsPaid: costs, orders,
           sectorValuesNow: secVals, acwiValueNow: acwiNow, cashNow: cash };
}

export function benchDca(data, { amount, every, market, tob = TOB, spread = SPREAD }) {
  const { bench, start } = data;
  let units = 0, cash = 0, invested = 0, twr = 1, costs = 0, orders = 0, prevAfter = null;
  const value = [], twrs = [], inv = [];
  for (let i = start; i < bench.length; i++) {
    const total = units * bench[i] + cash;
    if (prevAfter !== null && prevAfter > 0) twr *= total / prevAfter;
    cash += amount;
    invested += amount;
    if ((i - start) % every === 0) {
      const [net, cost] = buy(cash, market, tob, spread);
      units += net / bench[i];
      costs += cost;
      orders++;
      cash = 0;
    }
    prevAfter = units * bench[i] + cash;
    value.push(prevAfter); twrs.push(twr); inv.push(invested);
  }
  return { value, twr: twrs, invested: inv, costsPaid: costs, orders };
}
