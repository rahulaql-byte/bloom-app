#!/usr/bin/env node
// Spec Lab: tests whether an LLM can turn a person's words (+ the poem made from them) into a good Bloom flower spec.
// It does NOT touch the backend, database or routes. It calls the same Replicate Llama model the backend already uses,
// validates every result with the renderer's own resolveSpec, and writes a gallery you can look at.
//
//   node scripts/spec-lab.mjs --dry-run                  exercise the whole pipeline with canned model replies (no token, no cost)
//   node scripts/spec-lab.mjs                            run the 10 built-in feelings through the real model
//   node scripts/spec-lab.mjs --n 3 --shots              first 3 feelings, plus a screenshot of each flower (needs Chrome)
//   node scripts/spec-lab.mjs --text "I miss the sea"    one custom feeling
//   options: --no-poem (skip stage 1, use no poem)  --temperature 0.8  --out <dir>  --model <replicate model>
//
// Token: REPLICATE_API_TOKEN from the environment, or from bloom-backend/.env. It is never printed or written anywhere.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import { loadPage } from './load-page.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const pagePath = join(root, 'flower-prototype.html');
const args = process.argv.slice(2);
const flag = n => args.includes(n);
const opt = (n, d) => (args.includes(n) ? args[args.indexOf(n) + 1] : d);

const DRY = flag('--dry-run');
const MODEL = opt('--model', 'meta/meta-llama-3-70b-instruct');
const TEMP = parseFloat(opt('--temperature', '0.8'));
const N = parseInt(opt('--n', '999'), 10);
const NO_POEM = flag('--no-poem');
const SHOTS = flag('--shots');

const T = loadPage(pagePath);                       // the renderer's real resolveSpec + species table
// hydrangea is held back from the model until the renderer draws real floret clusters (today it is a small fluffy 5-petal flower).
const HOLD_BACK = flag('--with-hydrangea') ? [] : ['hydrangea'];
const SPECIES = Object.keys(T.SPECIES).filter(s => !HOLD_BACK.includes(s));

/* ───────────────────────── inputs ───────────────────────── */
const CASES = [
  'I got the job I wanted, but my best friend didn\'t, and I can\'t tell if I\'m allowed to be happy.',
  'My grandmother\'s house is being sold. I stood in the empty kitchen and it still smelled like her.',
  'I\'m so tired of being angry at someone who has already apologised.',
  'First morning of spring, and for the first time in months I didn\'t dread getting out of bed.',
  'I miss the person I was before I became careful.',
  'I\'m terrified and excited at once. Tomorrow I move to a city where I know nobody.',
  'Nothing is wrong. It\'s just very quiet, and I keep waiting for something to happen.',
  'I watched my daughter sleep and felt a love so large it scared me.',
  'ok',
  'I\'m furious at the injustice, and under it is so much grief I can\'t touch it.'
];

/* ───────────────────────── the prompts ───────────────────────── */
// Stage 1 is the backend's own haiku prompt, read straight from ai_pipeline.py so the two can never drift apart.
function haikuPrompt(text) {
  const src = readFileSync(resolve(root, '..', 'bloom-backend', 'ai_pipeline.py'), 'utf8');
  const m = src.match(/_HAIKU_PROMPT = '''\\\n([\s\S]*?)'''/);
  if (!m) throw new Error('could not find _HAIKU_PROMPT in ai_pipeline.py');
  return m[1].replace('{emotion_text}', text);
}

const SPECIES_NOTES = {
  sunflower: 'wide open, many narrow rays, a dark seeded centre. Radiant, outward, hopeful, resilient, turning toward light, sometimes brash.',
  peony: 'lush, heavily layered, rounded petals. Love, abundance, devotion, a feeling so full it is almost too much, many layers held close.',
  hydrangea: 'soft clustered mass, no single centre. Gathered, muted, communal, wistful.',
  poppy: 'four broad papery petals around a dark eye. Anger, defiance, rawness, a feeling that is loud and will not last, something burning.',
  cherry: 'five notched petals, delicate. Fleeting, tender, bittersweet, nostalgic, beauty that is already leaving.',
  lotus: 'layered pointed petals that rise and cup. Calm after struggle, emerging, being held, awe, stillness with depth.',
  anemone: 'open cup of broad petals around a dark centre. Grief, exposure, vulnerability, loneliness, something dark and unspoken at the centre.',
  jasmine: 'small narrow-petalled star. ONLY for fear, anxiety, dread or vigilance, a feeling on alert. Not for mere quietness, tiredness or flatness.'
};

const SYSTEM_PROMPT = `You are the botanical interpreter for Bloom, a quiet digital garden where one person's feeling grows into one flower.
You do not write poems. You read what the person wrote and the poem already made from it, and you describe the flower that should grow, as JSON.

How to think:
- Feelings are rarely single. Name 2 to 4 emotions, precisely (for example "relief", "guilt", "tenderness", "dread"), with weights that sum to 1. Do not fall back on only joy, sadness, anger or fear.
- Choose the species by how the feeling HOLDS ITSELF, using the guide below. Every species is equally available. Over many different people the choices must be spread across ALL the species; never choose the same one for most people. Quiet, tired or flat feelings are not automatically the gentlest flower: ask what is actually held underneath.
- Never map one emotion to one colour. Colour comes from the concrete imagery and light in what the PERSON wrote. The poem was written by a different writer who tends to reach for snow and winter; treat its season as decoration. Take the season from the person's own words (spring, grandmother's kitchen, night) and only if they gave none, choose by the feeling's temperature: closeness, love and being held run warm; isolation, numbness and dread run cool; anger runs hot; grief runs deep and dark. Winter is not the default.
- Give the colours jobs. primary = the colour of the DOMINANT emotion. secondary = the second emotion, as the petal's inner colour, clearly different from primary in hue or depth so the petal visibly shades from inside to out. surreal = the third or hidden emotion, made visible as a faint impossible rim. stem = a dusty, quiet green or grey-green with a mood tint (never bright). centre = the heart of the feeling.
- Write every colour as "#rrggbb". Do not reach for stock web or Material colours (#3e8e41, #455a64, #87a2b5, #663300, #ffab77). Start from the earthy, specific anchors below and shift them toward the real imagery (change hue by 10 degrees or more, or lightness by 8 points or more) so no two people share a colour: wine #7b3f4d, burnt amber #c4742f, deep teal #2f5d62, dusk orchid #9a6aa8, dry gold #b8963e, rust #a24b3b, ink blue #3a4a7a, faded rose #d98c9a, plum smoke #5d4660, oxblood #5e2a2e, river grey-green #6f8a85, saffron #d9a02e, lichen #8fa07a, charcoal blue #3b4658, clay #b86a4b. Invent others too.
- A very short or flat input is still a feeling. Read what is absent. Do not invent a story that is not there.

Which species holds which feeling (choose by how it is held, not by the emotion's name):
Species you may choose from (pick exactly one id). Match the way the feeling is held to the species:
${SPECIES.map(s => `- ${s}: ${SPECIES_NOTES[s] || ''}`).join('\n')}

Palette roles (all "#rrggbb"):
- secondary: petal colour near the centre of the flower
- primary: petal colour toward the tips
- surreal: a faint rim tint at the petal edge, slightly impossible and emotionally loaded
- stem: the stem and leaf green (it may lean toward the mood: grey-green, blue-green, olive)
- centre: the colour of the flower's heart

Traits, each from 0 to 1:
- openness: 0 guarded and closed in, 1 flung wide open
- fragility: 0 sturdy, 1 thin and easily bruised
- tension: 0 relaxed and curling, 1 held rigid
- intensity (on the flower): how strong the feeling is overall

Reply with ONE JSON object and nothing else: no prose, no code fence.
{
  "interpretation": {
    "summary": "one plain sentence naming the mix of feelings",
    "emotions": [{"name": "string", "weight": 0.0}],
    "valence": -1 to 1,
    "arousal": 0 to 1,
    "imagery": ["two or three concrete images"],
    "season": "string",
    "timeOfDay": "string"
  },
  "flower": {
    "species": "one of the ids above",
    "intensity": 0 to 1,
    "traits": {"openness": 0.0, "fragility": 0.0, "tension": 0.0},
    "palette": {"secondary": "#rrggbb", "primary": "#rrggbb", "surreal": "#rrggbb", "stem": "#rrggbb", "centre": "#rrggbb"}
  },
  "rationale": "at most 40 words: why this species, why these colours, what the contrast is"
}

Example of the format only. Do not copy its values or its species.
Person wrote: "Ten years since the wedding, and tonight we danced in the kitchen like nothing had ever gone wrong."
Poem:
steam on the window
two shadows keep slow time
the kettle forgets
Reply:
{"interpretation":{"summary":"Tender gratitude with a thread of relief and a little ache for the years that were hard.","emotions":[{"name":"gratitude","weight":0.4},{"name":"tenderness","weight":0.3},{"name":"relief","weight":0.2},{"name":"ache","weight":0.1}],"valence":0.55,"arousal":0.3,"imagery":["steam on glass","kitchen light","slow dancing"],"season":"late winter","timeOfDay":"night"},"flower":{"species":"peony","intensity":0.55,"traits":{"openness":0.7,"fragility":0.35,"tension":0.2},"palette":{"secondary":"#f1d5c4","primary":"#d98c8f","surreal":"#8fa8c8","stem":"#6a7a5c","centre":"#e6b86a"}},"rationale":"A peony holds many layers of years close together and is open without being showy. Warm kitchen blush fades to a cool window-blue rim, the ache seen through the steam."}`;

function userPrompt(text, poemLines) {
  return `Person wrote: "${text}"\n` + (poemLines && poemLines.length ? `Poem:\n${poemLines.join('\n')}\n` : 'Poem: (none)\n') + 'Reply:';
}

/* ───────────────────────── Replicate (plain HTTPS, no packages) ───────────────────────── */
function loadToken() {
  if (process.env.REPLICATE_API_TOKEN) return process.env.REPLICATE_API_TOKEN.trim();
  const envFile = resolve(root, '..', 'bloom-backend', '.env');
  if (existsSync(envFile)) {
    const m = readFileSync(envFile, 'utf8').match(/^\s*REPLICATE_API_TOKEN\s*=\s*(.+?)\s*$/m);
    if (m) return m[1].replace(/^['"]|['"]$/g, '');
  }
  return null;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function replicateRun(token, model, input) {
  const auth = { Authorization: `Bearer ${token}` };
  const r = await fetch(`https://api.replicate.com/v1/models/${model}/predictions`, {
    method: 'POST', headers: { ...auth, 'Content-Type': 'application/json', Prefer: 'wait=60' }, body: JSON.stringify({ input })
  });
  if (!r.ok) throw new Error(`Replicate HTTP ${r.status}: ${(await r.text()).slice(0, 240)}`);
  let p = await r.json();
  const t0 = Date.now();
  while (!['succeeded', 'failed', 'canceled'].includes(p.status)) {
    if (Date.now() - t0 > 180000) throw new Error('Replicate prediction timed out');
    await sleep(1500);
    p = await (await fetch(p.urls.get, { headers: auth })).json();
  }
  if (p.status !== 'succeeded') throw new Error(`Replicate prediction ${p.status}: ${String(p.error || '').slice(0, 200)}`);
  return Array.isArray(p.output) ? p.output.join('') : String(p.output);
}

/* ───────────────────────── canned replies for --dry-run ───────────────────────── */
// These are hand-written test inputs for the parser/validator/report. They are NOT AI output.
const GOOD = '{"interpretation":{"summary":"Relief and guilt held in the same hand.","emotions":[{"name":"relief","weight":0.4},{"name":"guilt","weight":0.35},{"name":"hope","weight":0.25}],"valence":0.1,"arousal":0.5,"imagery":["open door","a friend\'s empty chair"],"season":"early autumn","timeOfDay":"late afternoon"},"flower":{"species":"cherry","intensity":0.6,"traits":{"openness":0.45,"fragility":0.7,"tension":0.55},"palette":{"secondary":"#e6b8a2","primary":"#b9788a","surreal":"#7aa0b8","stem":"#5d6b4f","centre":"#c9a05a"}},"rationale":"Cherry blossom is lovely and brief, and it feels guilty about being lovely. Warm blush with a cold blue rim."}';
const CANNED = [
  GOOD,
  'Here is the flower:\n```json\n' + GOOD.replace('cherry', 'anemone').replace('#b9788a', '#6f7fa6') + '\n```\nI hope this helps!',
  '{"interpretation":{"summary":"broken","emotions":[{"name":"x","weight":1,}],"flower":{"species":"lotus"',     // malformed on purpose; triggers the repair retry
  GOOD.replace('"cherry"', '"orchid"').replace('"#b9788a"', '"salmon"').replace('"intensity":0.6', '"intensity":4').replace('"fragility":0.7', '"fragility":-2'),   // hostile values
  GOOD.replace('cherry', 'poppy').replace('#b9788a', '#e8e0d4').replace('#e6b8a2', '#ece4d8')       // petals nearly the colour of the background
];

/* ───────────────────────── helpers ───────────────────────── */
function extractJson(raw) {
  let s = String(raw).replace(/```(?:json)?/gi, '');
  const start = s.indexOf('{'); if (start < 0) throw new Error('no JSON object in reply');
  let depth = 0, inStr = false, esc = false;
  for (let i = start; i < s.length; i++) {
    const c = s[i];
    if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') inStr = false; continue; }
    if (c === '"') inStr = true; else if (c === '{') depth++; else if (c === '}' && --depth === 0) {
      const body = s.slice(start, i + 1).replace(/,\s*([}\]])/g, '$1');                 // forgive trailing commas
      return JSON.parse(body);
    }
  }
  // truncated reply: close any open string / brackets and see whether it still parses
  let t = s.slice(start).replace(/,\s*$/, '');
  const stack = []; inStr = false; esc = false;
  for (const c of t) { if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') inStr = false; continue; } if (c === '"') inStr = true; else if (c === '{') stack.push('}'); else if (c === '[') stack.push(']'); else if (c === '}' || c === ']') stack.pop(); }
  try { return JSON.parse((inStr ? t + '"' : t).replace(/,\s*$/, '') + stack.reverse().join('')); } catch (e) { throw new Error('unterminated JSON object'); }
}
const hex2rgb = h => { const n = parseInt(h.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
const contrast = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + .05) / (Math.min(la, lb) + .05); };
function hueOf([r, g, b]) { r /= 255; g /= 255; b /= 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn; if (!d) return 0; let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h = Math.round(h * 60); return (h + 360) % 360; }
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const BG = hex2rgb('#E0D4CC');
function hsl2rgb255({ h, s, l }) { h = (((h % 360) + 360) % 360) / 360; s = Math.min(1, Math.max(0, s / 100)); l = Math.min(1, Math.max(0, l / 100)); const q = l < .5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q, f = t => { if (t < 0) t += 1; if (t > 1) t -= 1; return t < 1 / 6 ? p + (q - p) * 6 * t : t < .5 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p; }; return s === 0 ? [l * 255, l * 255, l * 255] : [f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255]; }

function judge(spec, warnings) {
  const flags = [];
  const fl = spec.flower, pal = fl.palette;
  const cp = contrast(hex2rgb(pal.primary), BG), cs = contrast(hex2rgb(pal.secondary), BG);
  if (Math.min(cp, cs) < 1.12) flags.push(`petals nearly the colour of the background (contrast ${Math.min(cp, cs).toFixed(2)})`);
  const em = (spec.interpretation && spec.interpretation.emotions) || [];
  if (!Array.isArray(em) || em.length < 2) flags.push('fewer than two emotions: no mixed feeling');
  else { const sum = em.reduce((a, e) => a + (+e.weight || 0), 0); if (Math.abs(sum - 1) > .15) flags.push(`emotion weights sum to ${sum.toFixed(2)}, not 1`); }
  const ent = Array.isArray(em) && em.length ? -em.reduce((a, e) => { const w = (+e.weight || 0); return a + (w > 0 ? w * Math.log2(w) : 0); }, 0) : 0;
  const real = warnings.filter(w => !/deepened to|calmed to/.test(w));
  if (real.length) flags.push(`${real.length} validator warning(s)`);
  return { flags, contrast: +Math.min(cp, cs).toFixed(2), hue: hueOf(hex2rgb(pal.primary)), entropy: +ent.toFixed(2) };
}

function chromePath() {
  return [process.env.CHROME_PATH, 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', 'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', '/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    .filter(Boolean).find(p => existsSync(p));
}

/* ───────────────────────── main ───────────────────────── */
const token = DRY ? null : loadToken();
if (!DRY && !token) {
  console.error('No REPLICATE_API_TOKEN found.\n  Set it for this shell:   $env:REPLICATE_API_TOKEN = "r8_..."   (PowerShell)\n  or put it in bloom-backend/.env\nTo test the pipeline without a token: node scripts/spec-lab.mjs --dry-run');
  process.exit(2);
}
const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
const outDir = resolve(opt('--out', join(root, 'lab-out', (DRY ? 'dry-' : '') + stamp)));
mkdirSync(join(outDir, 'specs'), { recursive: true }); mkdirSync(join(outDir, 'raw'), { recursive: true });

const inputs = opt('--text', null) ? [opt('--text')] : CASES.slice(0, N);
const rows = [];
let cannedIdx = 0;
async function callModel(prompt, system, label) {
  if (DRY) return label === 'repair' ? GOOD : CANNED[cannedIdx++ % CANNED.length];
  return replicateRun(token, MODEL, { prompt, system_prompt: system, temperature: TEMP, top_p: 0.9, max_tokens: 1500 });
}

for (let i = 0; i < inputs.length; i++) {
  const text = inputs[i], row = { n: i + 1, text, poem: [], raw: '', retried: false, error: null };
  process.stdout.write(`[${i + 1}/${inputs.length}] ${text.slice(0, 60)}${text.length > 60 ? '…' : ''}\n`);
  try {
    if (!NO_POEM) {
      if (DRY) row.poem = ['(dry run: no poem)', 'the real haiku comes from', 'the stage 1 prompt'];
      else row.poem = (await replicateRun(token, MODEL, { prompt: haikuPrompt(text), temperature: 0.7, max_tokens: 80, top_p: 0.9 })).trim().split('\n').map(s => s.trim()).filter(Boolean).slice(0, 3);
    }
    const base = userPrompt(text, row.poem);
    row.raw = await callModel(base, SYSTEM_PROMPT, 'spec');
    let parsed;
    try { parsed = extractJson(row.raw); }
    catch (e1) {
      row.retried = true;
      row.raw2 = await callModel(`${base}\n\nYour previous reply could not be read as JSON (${e1.message}). Reply again with ONLY the JSON object.`, SYSTEM_PROMPT, 'repair');
      parsed = extractJson(row.raw2);
    }
    const draft = { schema: 'bloom.flower/1', seed: 1 + Math.floor(Math.random() * 2e9),
      interpretation: parsed.interpretation, flower: parsed.flower, rationale: parsed.rationale,
      poem: row.poem.length ? { form: 'haiku', lines: row.poem } : undefined };
    const rawPal = (draft.flower && draft.flower.palette) || {};
    const asRgb = v => (v && typeof v === 'object' && isFinite(v.h) && isFinite(v.s) && isFinite(v.l)) ? hsl2rgb255(v) : (/^#[0-9a-f]{6}$/i.test(v || '') ? hex2rgb(v) : null);
    const rawC = ['primary', 'secondary'].map(k => { const c = asRgb(rawPal[k]); return c ? contrast(c, BG) : 9; });
    const { spec, warnings } = T.resolveSpec(draft, { legibility: true });
    spec.rationale = draft.rationale; spec.interpretation = draft.interpretation;
    row.draft = draft; row.spec = spec; row.warnings = warnings; row.verdict = judge(spec, warnings); row.verdict.rawContrast = +Math.min(...rawC).toFixed(2);
    if (row.verdict.rawContrast < 1.12) row.verdict.flags.unshift(`model gave petals the colour of the sky (raw contrast ${row.verdict.rawContrast}); the legibility guard deepened them`);
    if (!row.verdict.flags.length) { /* ok */ }
    writeFileSync(join(outDir, 'raw', `raw-${String(i + 1).padStart(2, '0')}.txt`), row.raw + (row.raw2 ? '\n\n--- RETRY ---\n' + row.raw2 : ''));
    writeFileSync(join(outDir, 'specs', `${String(i + 1).padStart(2, '0')}.json`), JSON.stringify(spec, null, 2));
  } catch (e) { row.error = e.message; console.error('   failed: ' + e.message); try { writeFileSync(join(outDir, 'raw', `raw-${String(i + 1).padStart(2, '0')}-FAILED.txt`), String(row.raw) + (row.raw2 ? '\n\n--- RETRY ---\n' + row.raw2 : '')); } catch (_) {} }
  rows.push(row);
}

/* ───────────────────────── screenshots (optional) ───────────────────────── */
if (SHOTS) {
  const chrome = chromePath();
  if (!chrome) console.error('--shots: no Chrome/Edge found (set CHROME_PATH)');
  else for (const r of rows.filter(r => r.spec)) {
    const png = join(outDir, `${String(r.n).padStart(2, '0')}.png`);
    const url = pathToFileURL(pagePath).href + '?t=30&spec=' + encodeURIComponent(JSON.stringify({ ...r.draft, rationale: undefined }));
    spawnSync(chrome, ['--headless', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${join(root, '.taste-skill', 'chrome-lab')}`,
      '--window-size=1100,780', '--timeout=5000', `--screenshot=${png}`, url], { stdio: 'ignore' });
    if (existsSync(png)) r.png = `${String(r.n).padStart(2, '0')}.png`;
  }
}

/* ───────────────────────── report ───────────────────────── */
const ok = rows.filter(r => r.spec);
const speciesCount = {}; ok.forEach(r => { speciesCount[r.spec.flower.species] = (speciesCount[r.spec.flower.species] || 0) + 1; });
const hueBins = Array(12).fill(0); ok.forEach(r => { hueBins[Math.floor(r.verdict.hue / 30) % 12]++; });
const summary = {
  mode: DRY ? 'DRY RUN (canned replies, not AI)' : `live: ${MODEL}, temperature ${TEMP}`,
  cases: rows.length, produced: ok.length, failed: rows.length - ok.length, retried: rows.filter(r => r.retried).length,
  withWarnings: ok.filter(r => r.warnings.length).length, flagged: ok.filter(r => r.verdict.flags.length).length,
  distinctSpecies: Object.keys(speciesCount).length, species: speciesCount, primaryHueBins30deg: hueBins,
  meanEmotionEntropy: ok.length ? +(ok.reduce((a, r) => a + r.verdict.entropy, 0) / ok.length).toFixed(2) : 0
};
writeFileSync(join(outDir, 'summary.json'), JSON.stringify(summary, null, 2));

const sw = c => `<span class="sw" style="background:${c}" title="${c}"></span>`;
const card = r => {
  if (r.error) return `<section class="c bad"><h3>${r.n}. ${esc(r.text)}</h3><p>failed: ${esc(r.error)}</p></section>`;
  const f = r.spec.flower, p = f.palette, em = (r.spec.interpretation && r.spec.interpretation.emotions) || [];
  return `<section class="c">
  <div class="l"><h3>${r.n}. ${esc(r.text)}</h3>
  ${r.poem.length ? `<p class="poem">${r.poem.map(esc).join('<br>')}</p>` : ''}
  <p><b>${esc(f.species)}</b> · intensity ${(+f.intensity).toFixed(2)}${f.traits ? ` · open ${(+f.traits.openness).toFixed(2)} · fragile ${(+f.traits.fragility).toFixed(2)} · tense ${(+f.traits.tension).toFixed(2)}` : ''}</p>
  <p>${['secondary', 'primary', 'surreal', 'stem', 'centre'].map(k => sw(p[k]) + `<small>${k}</small>`).join(' ')}</p>
  <p>${em.map(e => `${esc(e.name)} ${Math.round((+e.weight || 0) * 100)}%`).join(' · ')}</p>
  <p class="why">${esc(r.spec.rationale || '')}</p>
  ${r.verdict.flags.length ? `<p class="flag">${r.verdict.flags.map(esc).join('<br>')}</p>` : '<p class="okk">no flags</p>'}
  ${r.warnings.length ? `<details><summary>validator warnings</summary><pre>${esc(r.warnings.join('\n'))}</pre></details>` : ''}
  ${r.retried ? '<p class="flag">needed a repair retry</p>' : ''}</div>
  <div class="r">${r.png ? `<img src="${r.png}" alt="flower for case ${r.n}">` : `<p><a href="${pathToFileURL(pagePath).href}?t=30&spec=${encodeURIComponent(JSON.stringify({ ...r.draft, rationale: undefined }))}">open this flower</a></p>`}</div>
</section>`;
};
writeFileSync(join(outDir, 'gallery.html'), `<!doctype html><meta charset="utf-8"><title>Bloom spec lab</title>
<style>body{font:15px/1.5 Georgia,serif;background:#efe6dc;color:#4d4238;max-width:1100px;margin:24px auto;padding:0 16px}
.c{display:grid;grid-template-columns:1fr 420px;gap:20px;background:#fff8;border-radius:14px;padding:16px;margin:14px 0}
.c.bad{background:#fdd8}.sw{display:inline-block;width:22px;height:22px;border-radius:50%;vertical-align:middle;border:1px solid #0002}
small{margin:0 8px 0 4px;color:#8a7d70}.poem{font-style:italic}.why{color:#7a6d60}.flag{color:#a4452c}.okk{color:#4b7a4b}
img{width:100%;border-radius:10px}pre{white-space:pre-wrap;font-size:12px}h3{font-weight:500}</style>
<h1>Bloom spec lab</h1><p>${esc(summary.mode)} · ${summary.produced}/${summary.cases} produced · ${summary.distinctSpecies} species · ${summary.flagged} flagged</p>
${rows.map(card).join('\n')}`);

const md = [`# Bloom spec lab: ${stamp}`, '', '```json', JSON.stringify(summary, null, 2), '```', '',
  ...rows.map(r => r.error ? `## ${r.n}. ${r.text}\nFAILED: ${r.error}\n` :
    `## ${r.n}. ${r.text}\n- species **${r.spec.flower.species}**, intensity ${r.spec.flower.intensity}\n- emotions: ${((r.spec.interpretation && r.spec.interpretation.emotions) || []).map(e => `${e.name} ${e.weight}`).join(', ')}\n- palette: ${JSON.stringify(r.spec.flower.palette)}\n- flags: ${r.verdict.flags.join('; ') || 'none'}\n- rationale: ${r.spec.rationale || ''}\n`)].join('\n');
writeFileSync(join(outDir, 'report.md'), md);

console.log('\n' + '─'.repeat(60));
console.log(`${summary.mode}`);
console.log(`produced ${summary.produced}/${summary.cases}  failed ${summary.failed}  retried ${summary.retried}  flagged ${summary.flagged}  species ${summary.distinctSpecies}`);
console.log('species:', JSON.stringify(summary.species));
console.log('primary hue bins (30deg):', hueBins.join(' '));
for (const r of ok) console.log(` ${String(r.n).padStart(2)}. ${r.spec.flower.species.padEnd(9)} contrast ${String(r.verdict.contrast).padEnd(5)} H${String(r.verdict.hue).padStart(3)}  ${r.verdict.flags.join(' | ') || 'ok'}`);
console.log(`\ngallery: ${join(outDir, 'gallery.html')}`);
