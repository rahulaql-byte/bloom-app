// Garden test: places are stable, never shared, and a new flower does not move the ones already there.
//   node scripts/garden.mjs
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPage } from './load-page.mjs';
const { placeGarden } = loadPage(join(dirname(fileURLToPath(import.meta.url)), '..', 'flower-prototype.html'));
let bad = 0;
const check = (ok, msg) => { if (!ok) { bad++; if (bad < 9) console.error('FAIL ' + msg); } };
for (let run = 0; run < 300; run++) for (const slots of [4, 6, 9]) {
  const ids = Array.from({ length: 1 + run % 14 }, (_, i) => `${run}-${i}-${(run * 7919 + i * 104729).toString(16)}`);
  const a = placeGarden(ids, slots), kept = Object.keys(a), used = kept.map(k => a[k].slot);
  check(JSON.stringify(a) === JSON.stringify(placeGarden(ids, slots)), 'places differ on reload');
  check(kept.length === Math.min(ids.length, slots), 'wrong number placed');
  check(new Set(used).size === used.length && used.every(s => s >= 0 && s < slots), 'shared or invalid slot');
  check(ids.slice(0, slots).every(id => a[id]), 'did not keep the newest flowers');
  if (ids.length < slots) { const b = placeGarden(['new-' + run, ...ids], slots); check(ids.every(id => JSON.stringify(a[id]) === JSON.stringify(b[id])), 'a new flower moved an old one'); }
  const c = placeGarden(['late-' + run, ...ids], slots, a);
  check(Object.keys(c).filter(id => a[id]).every(id => c[id].slot === a[id].slot) && new Set(Object.values(c).map(p => p.slot)).size === Object.keys(c).length, 'planting in a full garden moved a flower');
}
console.log(bad ? `GARDEN FAIL: ${bad}` : 'GARDEN PASS: 900 gardens placed');
process.exit(bad ? 1 : 0);
