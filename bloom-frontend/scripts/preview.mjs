// Local preview of dist/ on http://127.0.0.1:4173 (mirrors the vercel.json rewrite to index.html).
import { createServer } from 'node:http';
import { readFileSync, existsSync } from 'node:fs';
import { join, dirname, extname } from 'node:path';
import { fileURLToPath } from 'node:url';
const dist = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
const port = Number(process.env.PORT) || 4173;
const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' };
createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  let f = join(dist, p === '/' ? 'index.html' : p);
  if (!existsSync(f) || !extname(f)) f = join(dist, 'index.html');
  res.writeHead(200, { 'content-type': types[extname(f)] || 'application/octet-stream' });
  res.end(readFileSync(f));
}).listen(port, '127.0.0.1', () => console.log(`preview on http://127.0.0.1:${port}  (/flower-prototype.html)`));
