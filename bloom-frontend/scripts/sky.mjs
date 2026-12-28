// Sky test: every hour has a sky, and text stays readable (WCAG AA, 4.5:1) on every part of it.
//   node scripts/sky.mjs
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPage } from './load-page.mjs';
const { SKIES, skyAt } = loadPage(join(dirname(fileURLToPath(import.meta.url)), '..', 'flower-prototype.html'));
const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
let bad = 0;
for (let h = 0; h < 24; h++) if (!SKIES[skyAt(h)]) { bad++; console.error(`FAIL no sky at ${h}:00`); }
for (const [name, s] of Object.entries(SKIES)) for (const text of ['ink', 'mist', 'note']) for (const part of ['top', 'mid', 'warm', 'haze', 'glass']) {
  const back = part === 'haze' ? s.haze : part === 'glass' ? rgb(s.warm).map(v => v + (255 - v) * (s.night ? .09 : .22)) : rgb(s[part]);     // glass: the text box over the horizon
  if (text !== 'ink' && (part === 'top' || part === 'glass')) continue;      // labels and notes only sit low on the page, outside the box
  const c = contrast(rgb(s[text]), back);
  if (c < 4.5) { bad++; console.error(`FAIL ${name}: ${text} on ${part} is ${c.toFixed(2)}:1`); }
}
console.log(bad ? `SKY FAIL: ${bad}` : 'SKY PASS: 4 skies readable');
process.exit(bad ? 1 : 0);
