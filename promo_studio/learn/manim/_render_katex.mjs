import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', '..', '..');
const katex = require(path.join(ROOT, 'node_modules', 'katex'));
const puppeteer = require(path.join(ROOT, 'node_modules', 'puppeteer-core'));

function findChrome() {
  if (process.env.CHROME_PATH && fs.existsSync(process.env.CHROME_PATH)) return process.env.CHROME_PATH;
  const cacheDir = path.join(os.homedir(), '.cache', 'puppeteer', 'chrome');
  if (fs.existsSync(cacheDir)) {
    for (const ver of fs.readdirSync(cacheDir).sort().reverse()) {
      for (const sub of ['chrome-win64/chrome.exe', 'chrome-linux64/chrome', 'chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing', 'chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing']) {
        const p = path.join(cacheDir, ver, sub);
        if (fs.existsSync(p)) return p;
      }
    }
  }
  const sysPaths = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ];
  return sysPaths.find((p) => fs.existsSync(p)) || null;
}

const payloadPath = process.argv[2];
if (!payloadPath) {
  console.error('Usage: node _render_katex.mjs <jobs.json>');
  process.exit(1);
}
const jobs = JSON.parse(fs.readFileSync(payloadPath, 'utf8'));
if (!jobs.length) process.exit(0);

const chromePath = findChrome();
if (!chromePath) {
  console.error('Could not find Chromium binary for KaTeX fallback.');
  process.exit(2);
}

const katexCssPath = path.join(ROOT, 'node_modules', 'katex', 'dist', 'katex.min.css');
const fontsAbsDir = path.join(ROOT, 'node_modules', 'katex', 'dist', 'fonts');
let css = fs.readFileSync(katexCssPath, 'utf8').replace(/url\(fonts\/([^)]+)\)/g, (m, fn) => {
  const fp = path.join(fontsAbsDir, fn);
  if (!fs.existsSync(fp) || !fn.endsWith('.woff2')) return m;
  return `url(data:font/woff2;base64,${fs.readFileSync(fp).toString('base64')})`;
});

const browser = await puppeteer.launch({
  executablePath: chromePath,
  headless: 'new',
  args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'],
});

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1200, height: 600, deviceScaleFactor: 3 });
  await page.setContent(`<!doctype html><html><head><meta charset="utf-8"><style>
    ${css}
    html, body { margin: 0; padding: 0; background: transparent; }
    #box { display: inline-block; padding: 4px 6px; font-size: 64px; line-height: 1.20; white-space: nowrap; }
    .katex { font-size: 1em; }
  </style></head><body><div id="box"></div></body></html>`);

  for (const job of jobs) {
    const html = katex.renderToString(job.latex, {
      displayMode: job.display !== false,
      throwOnError: false,
      strict: false,
    });
    await page.evaluate(({ html, color }) => {
      const box = document.getElementById('box');
      box.style.color = color || '#F4F7FA';
      box.innerHTML = html;
    }, { html, color: job.color });
    await page.evaluate(() => document.fonts.ready);
    const el = await page.$('#box');
    fs.mkdirSync(path.dirname(job.out), { recursive: true });
    await el.screenshot({ path: job.out, omitBackground: true });
  }
} finally {
  await browser.close();
}
