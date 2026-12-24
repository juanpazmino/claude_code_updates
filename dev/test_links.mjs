// © 2026 Juan Pazmino B — guards the chat's promise: no link outside knowledge.json reaches a visitor.
// Joins the REAL server filter (api/chat.js) with the REAL widget renderer (public/chatbot.js),
// because each half can look right while the browser turns filtered text into a new link.
// Usage: node dev/test_links.mjs [repo folder]   No API calls. Exit code 1 stops run_updates.sh.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
const between = (src, a, b) => {
  const i = src.indexOf(a), j = src.indexOf(b, i);
  if (i < 0 || j < 0) throw new Error(`Code moved, update this test: "${a}" … "${b}" not found`);
  return src.slice(i, j);
};

const ALLOWED = new Set(JSON.parse(read('knowledge.json')).map(i => i.url));
const ok = [...ALLOWED][0];

// ── The two halves, cut from the real files ──
const linkFilter = new Function('ALLOWED_URLS',
  between(read('api/chat.js'), 'const MARKS', 'export default') +
  ';return linkFilter;')(ALLOWED);

let hrefs = [];
const node = () => ({ appendChild: c => c, set textContent(_) {} });
const el = tag => {
  const n = node();
  if (tag === 'a') Object.defineProperty(n, 'href', { set: v => hrefs.push(v) });
  return n;
};
const widget = read('public/chatbot.js');
const { render, strip } = new Function('el', 'document',
  between(widget, '  var LINK_MARK', '  // ── Session state') +
  between(widget, '  function anchorLabel', '  function showError') +
  ';return { render: renderBotText, strip: stripError };')(el, { createTextNode: node });

// The text arrives `size` characters at a time; returns what the server writes.
function stream(text, size) {
  const chunks = [], filter = linkFilter(t => chunks.push(t));
  for (let i = 0; i < text.length; i += size) filter.push(text.slice(i, i + size));
  filter.end();
  return chunks;
}

const failures = new Map();
function check(text) {
  for (const size of [1, 3, 999]) {
    let full = '';
    for (const chunk of stream(text, size)) {
      full += chunk; hrefs = [];
      render(node(), strip(full));
      for (const h of hrefs) if (!ALLOWED.has(h)) failures.set(text, h);
    }
  }
}

// ── Gaps found on 2026-12-24, one line each ──
[
  'ht[tp](https://bad.com)s://evil.com', '# ht**tps://evil.com', 'ht[[ERROR]]tps://evil.com',
  '[x](ht[[ERROR]]tps://evil.com)', '# [x](ht**tps://evil.com)', '[https:[//evil.com](https://bad.com)',
  '\x01x\x02ht[tp](https://bad.com)s://evil.com\x03', // the model forging the server's mark
  `[[x](https://bad.com)](${ok}'.evil.com)`, `[[x](https://bad.com)](${ok}">evil)`,
].forEach(check);

// ── Random texts: a different series each day, printed so a failure can be repeated ──
let seed = Number(process.env.SEED) || Math.floor(Date.now() / 864e5);
const firstSeed = seed;
const rnd = m => { // mulberry32
  seed = (seed + 0x6D2B79F5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) % m;
};
const pick = a => a[rnd(a.length)];
const URLS = [ok, 'https://bad.com', 'https://'];
const SYMBOLS = ['\x01', '\x02', '\x03', '\x01x\x02', '[', ']', '(', ')', '**', '[[ERROR]]', '\n[[ERROR]]', '\n', '# ', '\u200A', '\u200B', "'", '"', '>',
  '](', '[x](https://bad.com)', '](https://bad.com)', '](https://bad.com', 'https://', ' ', ''];
const PIECES = [...SYMBOLS, ...URLS, 'ht', 'tp', 's', 'https:', '//', '/', 'evil.com', 'a', '.', ',', ':'];
const WRAPS = [t => t, t => `\x01x\x02${t}\x03`, t => `[${t}](https://bad.com)`, t => `[x](${t})`, t => `[${t}](${ok})`,
  t => `# ${t}`, t => `**${t}**`, t => `[${t}`];

const loose = () => Array.from({ length: 2 + rnd(9) }, () => pick(PIECES)).join('');
const nested = d => d === 0 || rnd(3) === 0 ? pick(URLS) + pick(SYMBOLS) + pick(['', 'x', '.evil.com'])
  : `[${nested(d - 1)}](${rnd(2) ? nested(d - 1) : pick(URLS) + pick(SYMBOLS) + '.evil.com'})`;
function split() { // an address broken anywhere, then wrapped in link syntax
  let t = pick(['https://evil.com', 'http://evil.com', `${ok}.evil.com`, `${ok}'.evil.com`]);
  for (let j = 1 + rnd(3); j--;) {
    const c = rnd(rnd(3) ? 12 : t.length + 1);
    t = t.slice(0, c) + pick(SYMBOLS) + t.slice(c);
  }
  for (let j = rnd(3); j--;) t = pick(WRAPS)(t);
  return t;
}
for (let i = 0; i < 60000; i++) { check(loose()); check(nested(3)); check(split()); }

// ── And the good links must survive ──
const lost = [...ALLOWED].filter(u => {
  hrefs = [];
  render(node(), stream(`**[T](${u})** and ${u}, x`, 7).join(''));
  return hrefs.length !== 2 || hrefs.some(h => h !== u);
});

if (failures.size || lost.length) {
  console.error(`LINK TEST FAILED (SEED=${firstSeed}): ${failures.size} texts let a link through, ${lost.length} good links lost`);
  for (const [text, href] of [...failures].slice(0, 3)) console.error(JSON.stringify(text), '->', JSON.stringify(href));
  lost.slice(0, 3).forEach(u => console.error('lost:', u));
  process.exit(1);
}
console.log(`Link test OK (SEED=${firstSeed}, ${ALLOWED.size} links in the archive)`);
