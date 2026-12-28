// Screenshot a page after waiting REAL time (headless Chrome's --screenshot fires right after load, which is too early
// for pages that fetch from an API and then animate). Uses Chrome's DevTools protocol over the built-in WebSocket.
//   node scripts/shoot-wait.mjs --url http://127.0.0.1:4173/flower-prototype.html?feel=... --wait 45000 --out shot.png [--size 1440x900]
import { spawn } from 'node:child_process';
import { writeFileSync, existsSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const args = process.argv.slice(2);
const opt = (n, d) => (args.includes(n) ? args[args.indexOf(n) + 1] : d);
const url = opt('--url'), out = opt('--out'), wait = parseInt(opt('--wait', '30000'), 10);
const [W, H] = opt('--size', '1440x900').split('x').map(Number);
const port = parseInt(opt('--port', '9333'), 10);
if (!url || !out) { console.error('usage: --url <url> --out <png> [--wait ms] [--size WxH]'); process.exit(2); }

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const chrome = [process.env.CHROME_PATH, 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  '/usr/bin/google-chrome', '/usr/bin/chromium'].filter(Boolean).find(p => existsSync(p));
if (!chrome) { console.error('no Chrome/Edge found (set CHROME_PATH)'); process.exit(2); }

const proc = spawn(chrome, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--remote-debugging-port=${port}`,
  `--user-data-dir=${join(root, '.taste-skill', 'chrome-wait')}`, `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
try {
  let target;
  for (let i = 0; i < 40 && !target; i++) { try { target = await (await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`, { method: 'PUT' })).json(); } catch { await sleep(250); } }
  if (!target) throw new Error('Chrome did not start');
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const pending = new Map();
  ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
  const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: W < 600 });
  await send('Page.enable');
  await send('Page.navigate', { url });
  await sleep(wait);
  const r = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync(out, Buffer.from(r.result.data, 'base64'));
  console.log('saved', out);
  ws.close();
} finally { proc.kill(); }
