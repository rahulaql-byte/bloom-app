// Lifecycle test: ageing must be deterministic, finite, leave growth untouched, and fade a flower to nothing.
//   node scripts/lifecycle.mjs
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPage } from './load-page.mjs';

const T = loadPage(join(dirname(fileURLToPath(import.meta.url)), '..', 'flower-prototype.html'));
const make = (emotion, life) => { const f = new T.Flower({ emotion, intensity: .6, seed: 4242, x: 720, baseY: 882, H: 774, scale: 1, density: .6 }); f.life = life; return f; };
const step = (f, age, t = 40) => { const b = { n: 0, d: new Float32Array(7 * 80000), z: new Float32Array(80000), o: new Uint32Array(80000) }; f.step(t, 0, b, 1, age); return b; };
const same = (a, b) => a.n === b.n && Buffer.compare(Buffer.from(a.d.buffer, 0, a.n * 28), Buffer.from(b.d.buffer, 0, b.n * 28)) === 0;
const alpha = b => { let s = 0; for (let i = 0; i < b.n; i++) s += b.d[i * 7 + 5]; return s; };

let bad = 0;
const check = (ok, msg) => { if (!ok) { bad++; console.error('FAIL ' + msg); } };
for (const e of Object.keys(T.EMOTIONS)) for (const life of [60, 86400]) {
  const f = make(e, life), name = `${e} life=${life}s`, base = step(f, undefined);
  for (const a of [0, .3, .6]) check(same(base, step(f, a)), `${name}: age ${a} should look exactly like a mature flower`);
  check(same(step(f, .75), step(make(e, life), .75)), `${name}: age .75 is not the same after a reload`);
  check(!same(base, step(f, .75)), `${name}: age .75 shows no ageing`);
  let last = alpha(base);
  for (let a = .6; a <= 1.0001; a += .01) {
    const b = step(f, Math.min(1, a)), s = alpha(b);
    for (let i = 0; i < b.n * 7; i++) if (!Number.isFinite(b.d[i])) { check(false, `${name}: non-finite output at age ${a.toFixed(2)}`); break; }
    check(s <= last + .5, `${name}: gets more visible at age ${a.toFixed(2)} (${last.toFixed(1)} -> ${s.toFixed(1)})`);
    last = s;
  }
  const start = alpha(base);
  check(alpha(step(f, .9)) < start * .95 && alpha(step(f, .9)) > start * .15, `${name}: should be partly gone at .9`);
  check(alpha(step(f, .995)) < start * .05, `${name}: should be nearly gone at .995`);
  check(step(f, 1).n === 0, `${name}: should be empty at 1`);
}
console.log(bad ? `LIFECYCLE FAIL: ${bad}` : 'LIFECYCLE PASS: 8 emotions x 2 lifetimes');
process.exit(bad ? 1 : 0);
