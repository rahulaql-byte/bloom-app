// Loads index.html's inline script in a stubbed DOM (no browser) and returns its internals,
// so Node tools can call the renderer's real resolveSpec / Flower instead of re-implementing them.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

export function loadPage(file) {
  const html = readFileSync(file, 'utf8');
  const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)];
  let code = scripts[scripts.length - 1][1];
  const tail = /\}\)\(\);\s*$/;   // the page script is one IIFE; expose its internals just before it closes
  if (!tail.test(code)) throw new Error('could not find the end of the page script');
  code = code.replace(tail, `globalThis.__T = { Flower, EMOTIONS, SPECIES, PH, prof,
    presetToSpec: typeof presetToSpec !== 'undefined' ? presetToSpec : null,
    SKIES: typeof SKIES !== 'undefined' ? SKIES : null, skyAt: typeof skyAt !== 'undefined' ? skyAt : null,
    placeGarden: typeof placeGarden !== 'undefined' ? placeGarden : null,
    resolveSpec: typeof resolveSpec !== 'undefined' ? resolveSpec : null };
  })();`);

  // a permissive fake DOM: every property is another callable proxy
  const fake = () => {
    const f = function () { return fake(); };
    return new Proxy(f, {
      get: (t, k) => (k === Symbol.toPrimitive ? () => 0 : k === 'length' ? 0 : k in t ? t[k] : (t[k] = fake())),
      set: (t, k, v) => { t[k] = v; return true; },
      apply: () => fake(),
      construct: () => fake()
    });
  };
  const sandbox = {
    document: fake(), location: { search: process.env.LOOK ? `?look=${process.env.LOOK}` : '' }, innerWidth: 1440, innerHeight: 900, devicePixelRatio: 1,
    matchMedia: () => ({ matches: false }), requestAnimationFrame: () => 0, getComputedStyle: () => fake(), setInterval: () => 0, addEventListener() {}, setTimeout, clearTimeout,
    URLSearchParams, console, Math, Float32Array, Float64Array, Uint32Array, Uint8ClampedArray, Map, Array, Object, JSON
  };
  sandbox.window = sandbox; sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: 'index.html' });
  return sandbox.__T;
}
