// Schuifstrategie - dezelfde regel als shift.py (de referentie).
// check_shift.mjs controleert in elke run dat beide hetzelfde uitkomen.

const EPS = 1e-12;

export function applySwaps(w, a, rel, k, floor) {
  w = w.slice();
  const order = rel.map((_, i) => i).sort((x, y) => (rel[x] - rel[y]) || (x - y));
  const sellers = order.filter((i) => rel[i] < 0 && w[i] > floor * a[i] + EPS);
  const buyers = order.slice().reverse().filter((i) => rel[i] > 0);
  let traded = 0;
  const pairs = Math.min(k, sellers.length, buyers.length);
  for (let j = 0; j < pairs; j++) {
    const s = sellers[j], b = buyers[j];
    const target = w[s] > a[s] + EPS ? a[s] : floor * a[s];
    const amount = w[s] - target;
    w[s] = target;
    w[b] += amount;
    traded += 2 * amount;
  }
  return { w, traded };
}

const col = (m, i) => m.map((series) => series[i]);
const sum = (v) => v.reduce((s, x) => s + x, 0);

export function runShift(data, { k, n, step, floor, costRate }) {
  const { prices, bench, acwi } = data;
  const start = data.start;
  const T = data.dates.length;
  let w = col(acwi, start);
  let value = 1, costs = 0;
  const equity = [1], weights = [w.slice()], trades = [];
  for (let i = start + 1; i < T; i++) {
    const pi = col(prices, i), pp = col(prices, i - 1);
    const growth = w.map((x, j) => x * (pi[j] / pp[j]));
    const g = sum(growth);
    value *= g;
    w = growth.map((x) => x / g);
    if ((i - start) % step === 0) {
      const pn = col(prices, i - n);
      const br = bench[i] / bench[i - n];
      const rel = pi.map((p, j) => (p / pn[j]) / br - 1);
      const r = applySwaps(w, col(acwi, i), rel, k, floor);
      w = r.w;
      if (r.traded > 0) {
        const cost = value * r.traded * costRate;
        costs += cost;
        value -= cost;
        trades.push(i);
      }
    }
    equity.push(value);
    weights.push(w.slice());
  }
  return { equity, weights, costsPaid: costs, tradeMonths: trades };
}

export function benchEquity(data) {
  const b0 = data.bench[data.start];
  return data.bench.slice(data.start).map((x) => x / b0);
}

// Kerncijfers van een maandreeks (start = eerste element).
export function metrics(eq) {
  const years = (eq.length - 1) / 12;
  const rets = eq.slice(1).map((x, i) => x / eq[i] - 1);
  const mean = sum(rets) / rets.length;
  const sd = Math.sqrt(sum(rets.map((r) => (r - mean) ** 2)) / rets.length);
  let peak = -Infinity, mdd = 0;
  for (const x of eq) { peak = Math.max(peak, x); mdd = Math.min(mdd, x / peak - 1); }
  return { cagr: (eq[eq.length - 1] / eq[0]) ** (1 / years) - 1, vol: sd * Math.sqrt(12), maxDrawdown: mdd };
}
