// Production build: validates every page's inline scripts parse, then copies the site to dist/.
import { readFileSync, writeFileSync, mkdirSync, rmSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const out = join(root, 'dist');
const pages = readdirSync(root).filter(f => f.endsWith('.html'));
if (!pages.includes('index.html')) throw new Error('index.html missing');

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

let failed = false;
for (const page of pages) {
  const html = readFileSync(join(root, page), 'utf8');
  const all = [...html.matchAll(/<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/g)];
  const scripts = all.filter(m => !/type=["'](module|importmap)/.test(m[1])).map(m => [m[0], m[2]]);
  scripts.forEach((m, i) => {
    try { new vm.Script(m[1], { filename: `${page}#script${i}` }); }
    catch (e) { failed = true; console.error(`SYNTAX ERROR in ${page} script ${i}: ${e.message}`); }
  });
  writeFileSync(join(out, page), html);
  console.log(`built ${page} (${(statSync(join(out, page)).size / 1024).toFixed(1)} KB, ${scripts.length} inline script(s))`);
}
if (failed) process.exit(1);
console.log('build ok -> dist/');
