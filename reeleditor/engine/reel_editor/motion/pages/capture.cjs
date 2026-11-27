// Captures layer.html's see-through 1080x1920 layer frame by frame: a see-through page, a ready promise, seek(t),
// and a capture straight from the browser. The page is served from this folder to this computer only.
//   node capture.cjs frames <dir> <from> <to> [fps]     PNG frames f00000.png ... (CLIP_H=rows to keep)
//   node capture.cjs stills <dir> t1 t2 ...            one PNG per time, to look at
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = __dirname;
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.json': 'application/json', '.png': 'image/png' };
const srv = http.createServer((q, r) => {
  const p = path.join(ROOT, decodeURIComponent(q.url.split('?')[0]));
  if (!p.startsWith(ROOT) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'Content-Type': TYPES[path.extname(p)] || 'application/octet-stream' }); fs.createReadStream(p).pipe(r);
});
(async () => {
  const [mode, dir, ...rest] = process.argv.slice(2);
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const br = await chromium.launch();
  const page = await br.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  const errs = []; page.on('pageerror', e => errs.push(e.message)); page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await page.goto(`http://127.0.0.1:${srv.address().port}/layer.html`);
  await page.evaluate(() => window.READY);
  if (errs.length) throw new Error(errs.join('\n'));
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } });
  // CLIP_H: capture only the top rows the layer ever paints (the composite overlays it at 0,0); the last row is checked for ink
  const H = +(process.env.CLIP_H || 1920), clip = { x: 0, y: 0, width: 1080, height: H, scale: 1 };
  const shot = async file => fs.writeFileSync(file, Buffer.from((await cdp.send('Page.captureScreenshot', { format: 'png', clip, captureBeyondViewport: false })).data, 'base64'));
  fs.mkdirSync(dir, { recursive: true });
  const t0 = Date.now();
  if (mode === 'stills') {
    for (const t of rest.map(Number)) { await page.evaluate(t => window.seek(t), t); await shot(path.join(dir, `t${t.toFixed(2)}.png`)); }
  } else {
    const fps = +(rest[2] || 30), n0 = Math.round(+rest[0] * fps), n1 = Math.round(+rest[1] * fps);
    for (let i = n0; i < n1; i++) { await page.evaluate(t => window.seek(t), i / fps); await shot(path.join(dir, `f${String(i - n0).padStart(5, '0')}.png`)); }
    process.stderr.write(`${n1 - n0} frames in ${((Date.now() - t0) / 1000).toFixed(1)} s\n`);
  }
  if (errs.length) throw new Error(errs.join('\n'));
  await br.close(); srv.close();
})().catch(e => { process.stderr.write(String(e.stack || e) + '\n'); process.exit(1); });
