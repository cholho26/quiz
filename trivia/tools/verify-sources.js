import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const checks = JSON.parse(fs.readFileSync(path.join(root, 'data/source-checks.json'), 'utf8'));
const decode = (html) => html
  .replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(Number(n)))
  .replace(/&#x([\da-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)))
  .replace(/&nbsp;/gi, ' ').replace(/&amp;/gi, '&').replace(/&lt;/gi, '<')
  .replace(/&gt;/gi, '>').replace(/&quot;/gi, '"').replace(/&#39;|&apos;/gi, "'");
const strip = (html) => decode(html).replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, ' ')
  .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, ' ').replace(/<[^>]+>/g, ' ')
  .replace(/\s+/g, ' ').toLocaleLowerCase();

let passed = 0;
let failed = 0;
let manualNeeded = 0;
let manualDone = 0;
for (const item of checks) {
  if (item.method === 'manual') {
    const verified = /^\d{4}-\d{2}-\d{2}$/.test(item.manualVerifiedAt ?? '');
    if (verified) manualDone++;
    else manualNeeded++;
    console.log(`${item.id} | ${item.url} | MANUAL | ${verified ? '수동 확인됨' : '수동 확인 필요'} | ${item.keywords.join(', ')}`);
    continue;
  }
  let status = 'ERROR';
  let missing = item.keywords;
  try {
    const response = await fetch(item.url, { headers: { 'User-Agent': 'Mozilla/5.0' }, signal: AbortSignal.timeout(20000) });
    status = String(response.status);
    const html = await response.text();
    const body = strip(html);
    missing = item.keywords.filter((word) => !body.includes(word.toLocaleLowerCase()));
    // Guard against wrong-but-live pages (e.g. a valid encyclopedia ID on another topic):
    // the page <title> must contain the expected topic word.
    if (item.titleIncludes) {
      const title = decode((html.match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || '').toLocaleLowerCase();
      if (!title.includes(item.titleIncludes.toLocaleLowerCase())) missing = [...missing, `title:${item.titleIncludes}`];
    }
    if (!response.ok) missing = [...new Set([...item.keywords, ...missing])];
  } catch (error) { status = `ERROR ${error.name}: ${error.message}`; }
  const ok = status === '200' && missing.length === 0;
  if (ok) passed++;
  else failed++;
  console.log(`${item.id} | ${item.url} | ${status} | ${ok ? 'PASS' : 'FAIL'} | ${ok ? '-' : missing.join(', ')}`);
}
console.log(`auto 통과 ${passed}/${passed + failed}, 수동 확인 필요 ${manualNeeded}, 수동 확인됨 ${manualDone}`);
if (failed) process.exitCode = 1;
