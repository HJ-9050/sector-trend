// Controleert dat de pagina's (JavaScript) hetzelfde uitkomen als de Python-referentie.
// Gebruik: node check_shift.mjs site/data.json site/reference.json [site/reference_dca.json]
import { readFileSync } from "node:fs";
import { runShift } from "./web/shift.js";
import { runDca, benchDca } from "./web/dca.js";

const [dataPath, refPath, dcaPath] = process.argv.slice(2);
const read = (p) => JSON.parse(readFileSync(p, "utf8"));
const data = read(dataPath);
let worst = 0, count = 0;

function compare(js, py, label) {
  if (js.length !== py.length) {
    console.error(`Lengte verschilt: ${label}`);
    process.exit(1);
  }
  py.forEach((v, i) => { worst = Math.max(worst, Math.abs(js[i] / v - 1)); });
}

for (const r of read(refPath)) {
  const js = runShift(data, { k: r.k, n: r.n, step: r.step, floor: r.floor, costRate: r.cost_rate });
  compare(js.equity, r.equity, `schuif ${JSON.stringify(r).slice(0, 60)}`);
  worst = Math.max(worst, Math.abs(js.costsPaid - r.costs_paid));
  count++;
}

if (dcaPath) {
  for (const r of read(dcaPath)) {
    const p = { n: r.n, m: r.m, cap: r.cap, amount: r.amount, every: r.every, market: r.market,
                noBuy: data.no_buy || [] };
    const js = runDca(data, p);
    compare(js.value, r.value, "inleg waarde");
    compare(js.twr, r.twr, "inleg rendement");
    worst = Math.max(worst, Math.abs(js.costsPaid / r.costs_paid - 1));
    const b = benchDca(data, p);
    compare(b.value, r.bench_value, "ACWI-inleg waarde");
    compare(b.twr, r.bench_twr, "ACWI-inleg rendement");
    count++;
  }
}

console.log(`JavaScript tegenover Python: grootste afwijking ${worst.toExponential(2)} over ${count} combinaties`);
if (worst > 1e-9) {
  console.error("De pagina's en de Python-referentie rekenen niet hetzelfde - run gestopt");
  process.exit(1);
}
