// Golden test: proves the renderer's per-particle output is bit-identical across refactors.
// Runs the page's inline script in a stubbed DOM (no browser), builds flowers, steps them at fixed times,
// and hashes the particle buffers.
//   node scripts/golden.mjs --write     record scripts/golden.json from the current page
//   node scripts/golden.mjs             compare the current page against scripts/golden.json
//   node scripts/golden.mjs --file x.html [--write]   test another file (e.g. a git-show of an older version)
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import crypto from 'node:crypto';

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const fileArg = args.includes('--file') ? args[args.indexOf('--file') + 1] : join(here, '..', 'flower-prototype.html');
const goldenPath = join(here, 'golden.json');

const html = readFileSync(fileArg, 'utf8');
const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)];
let code = scripts[scripts.length - 1][1];
const tail = /requestAnimationFrame\(draw\);\s*\}\)\(\);\s*$/;
if (!tail.test(code)) throw new Error('could not find the end of the page script');
code = code.replace(tail, `globalThis.__T = { Flower, EMOTIONS, SPECIES, PH,
  presetToSpec: typeof presetToSpec !== 'undefined' ? presetToSpec : null,
  resolveSpec: typeof resolveSpec !== 'undefined' ? resolveSpec : null };
})();`);

// a permissive fake DOM: every property is another callable proxy
function fake() {
  const f = function () { return fake(); };
  return new Proxy(f, {
    get: (t, k) => (k === Symbol.toPrimitive ? () => 0 : k === 'length' ? 0 : k in t ? t[k] : (t[k] = fake())),
    set: (t, k, v) => { t[k] = v; return true; },
    apply: () => fake(),
    construct: () => fake()
  });
}
const sandbox = {
  document: fake(), location: { search: '' }, innerWidth: 1440, innerHeight: 900, devicePixelRatio: 1,
  matchMedia: () => ({ matches: false }), requestAnimationFrame: () => 0, addEventListener() {}, setTimeout, clearTimeout,
  URLSearchParams, console, Math, Float32Array, Float64Array, Uint32Array, Uint8ClampedArray, Map, Array, Object, JSON
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox, { filename: 'flower-prototype.html' });
const T = sandbox.__T;

const hash = (out) => {
  const n = out.n, h = crypto.createHash('sha1');
  h.update(String(n));
  h.update(Buffer.from(out.d.buffer, 0, n * 7 * 4));
  h.update(Buffer.from(out.z.buffer, 0, n * 4));
  return h.digest('hex').slice(0, 16);
};
const makeBuf = () => ({ n: 0, d: new Float32Array(7 * 120000), z: new Float32Array(120000), o: new Uint32Array(120000) });

const emotions = Object.keys(T.EMOTIONS);
const intensities = [0.6, 0.2, 0.95];
const times = [0.5, 3, 7, 11, 15, 19, 24, 40];
const results = {};
for (const e of emotions) for (const it of intensities) {
  for (const [label, o] of [['single', { x: 720, baseY: 882, H: 774, scale: 1.125, seed: 4242, density: 1 }],
                            ['small', { x: 300, baseY: 800, H: 600, scale: 0.55, seed: 137, density: 0.6 }]]) {
    const f = new T.Flower({ emotion: e, intensity: it, ...o });
    const key = `${e}|${it}|${label}`;
    results[key] = {};
    for (const t of times) { const b = makeBuf(); f.step(t, 0, b, 1); results[key][t] = hash(b); }
  }
}

if (args.includes('--write')) {
  writeFileSync(goldenPath, JSON.stringify(results, null, 1));
  console.log(`golden recorded: ${Object.keys(results).length} flowers x ${times.length} times -> scripts/golden.json`);
} else {
  if (!existsSync(goldenPath)) { console.error('no golden.json; run with --write first'); process.exit(2); }
  const gold = JSON.parse(readFileSync(goldenPath, 'utf8'));
  let bad = 0, total = 0;
  for (const k of Object.keys(gold)) for (const t of Object.keys(gold[k])) {
    total++;
    if (!results[k] || results[k][t] !== gold[k][t]) { bad++; if (bad <= 8) console.error(`MISMATCH ${k} t=${t}`); }
  }
  // the spec path must match the legacy path exactly
  if (T.presetToSpec) {
    let specBad = 0;
    for (const e of emotions) for (const it of intensities) {
      const o = { x: 720, baseY: 882, H: 774, scale: 1.125, seed: 4242, density: 1 };
      const f = new T.Flower({ spec: T.resolveSpec(T.presetToSpec(e, it, 4242)).spec, ...o });
      for (const t of times) { const b = makeBuf(); f.step(t, 0, b, 1); if (hash(b) !== gold[`${e}|${it}|single`][t]) specBad++; }
    }
    console.log(specBad ? `SPEC PATH MISMATCHES: ${specBad}` : 'spec path == legacy path: identical');
    bad += specBad;
  }
  console.log(bad ? `GOLDEN FAIL: ${bad}/${total}` : `GOLDEN PASS: ${total} hashes identical`);
  globalThis.__goldenBad = bad;

}

// ---- validator contract: hostile / broken specs must never throw and must still render finite particles ----
if (!args.includes('--write') && T.resolveSpec) {
  const hostile = [null, undefined, 42, 'not json', '{"flower":null}', [], {},
    { seed: 'oops', flower: { species: 'orchid', intensity: 7, palette: { primary: 'red', secondary: '#12345', stem: 5 },
      anatomyOverrides: { layers: [{ n: 999, len: 5000, wid: -3, open: 9, profile: 'zigzag' }, null, 7], disc: { r: 1e9 }, tilt: 'x' } } },
    { flower: { species: 'lotus', anatomyOverrides: { layers: Array.from({ length: 50 }, () => ({ n: 40, len: 200, wid: 140 })) } } }];
  let bad2 = 0;
  hostile.forEach((h, i) => {
    try {
      const r = T.resolveSpec(h);
      const f = new T.Flower({ spec: r.spec, x: 720, baseY: 882, H: 774, scale: 1, density: 1 });
      const b = makeBuf(); f.step(24, 0, b, 1);
      let finite = b.n > 0; for (let j = 0; j < b.n * 7 && finite; j++) if (!Number.isFinite(b.d[j])) finite = false;
      if (!finite) { bad2++; console.error(`hostile[${i}]: non-finite or empty output`); }
      if (i === 7 && r.warnings.length < 8) { bad2++; console.error(`hostile[7]: expected many warnings, got ${r.warnings.length}`); }
    } catch (e) { bad2++; console.error(`hostile[${i}] threw: ${e.message}`); }
  });
  console.log(bad2 ? `VALIDATOR FAIL: ${bad2}` : `validator contract: ${hostile.length} hostile specs handled`);
  if (bad2) process.exit(1);
}
if (!args.includes('--write')) process.exit(globalThis.__goldenBad ? 1 : 0);
