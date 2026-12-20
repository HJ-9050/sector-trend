// Controleert dat shift.js (pagina) hetzelfde uitkomt als shift.py (referentie).
// Gebruik: node check_shift.mjs site/data.json site/reference.json
import { readFileSync } from "node:fs";
import { runShift } from "./web/shift.js";

const [dataPath, refPath] = process.argv.slice(2);
const data = JSON.parse(readFileSync(dataPath, "utf8"));
const refs = JSON.parse(readFileSync(refPath, "utf8"));
let worst = 0;
for (const r of refs) {
  const js = runShift(data, { k: r.k, n: r.n, step: r.step, floor: r.floor, costRate: r.cost_rate });
  if (js.equity.length !== r.equity.length) {
    console.error(`Lengte verschilt voor`, r);
    process.exit(1);
  }
  r.equity.forEach((v, i) => { worst = Math.max(worst, Math.abs(js.equity[i] / v - 1)); });
  worst = Math.max(worst, Math.abs(js.costsPaid - r.costs_paid));
}
console.log(`JS tegenover Python: grootste afwijking ${worst.toExponential(2)} over ${refs.length} combinaties`);
if (worst > 1e-9) {
  console.error("shift.js en shift.py rekenen niet hetzelfde - run gestopt");
  process.exit(1);
}
