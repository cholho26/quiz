import { CATEGORIES } from './game.js';

const $ = (selector) => document.querySelector(selector);
const loginForm = $('#login-form');
const editor = $('#editor');
const status = $('#status');
const results = $('#results');
const checkButton = $('#check-button');
const submitButton = $('#question-form button[type="submit"]');
const labels = ['한국사', '과학', '지리', '일반상식'];
let token = sessionStorage.getItem('trivia-admin-token') || '';
let sourceRowNumber = 0;

function addChoice(index) {
  const row = document.createElement('div'); row.className = 'choice-field';
  const inputId = `choice-${index + 1}`;
  const radioId = `answer-${index + 1}`;
  const radio = document.createElement('input'); radio.type = 'radio'; radio.id = radioId; radio.name = 'answer'; radio.value = String(index); radio.required = index === 0; radio.checked = index === 0;
  const radioLabel = document.createElement('label'); radioLabel.htmlFor = radioId; radioLabel.textContent = `${index + 1}번 보기를 정답으로`;
  const label = document.createElement('label'); label.htmlFor = inputId; label.textContent = `보기 ${index + 1}`;
  const input = document.createElement('input'); input.id = inputId; input.type = 'text'; input.dataset.choice = String(index); input.required = true;
  row.append(radio, radioLabel, label, input); $('#choice-fields').append(row);
}
for (let i = 0; i < 4; i += 1) addChoice(i);

function addSource() {
  const row = document.createElement('fieldset'); row.className = 'source-row';
  const rowId = ++sourceRowNumber;
  for (const [key, labelText, placeholder] of [['publisher', '기관명', '기관 또는 발행처'], ['title', '자료 제목', '문서 제목'], ['url', 'URL', 'https://…'], ['keywords', '확인 키워드', '본문에 있어야 할 단어 2개 이상, 쉼표로 구분(영문 페이지는 영문)']]) {
    const inputId = `source-${rowId}-${key}`;
    const label = document.createElement('label'); label.htmlFor = inputId; label.textContent = labelText;
    const input = document.createElement('input'); input.id = inputId; input.type = key === 'url' ? 'url' : 'text'; input.dataset.source = key; input.placeholder = placeholder; input.required = key !== 'keywords';
    row.append(label, input);
  }
  const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'remove-source'; remove.textContent = '출처 삭제'; remove.addEventListener('click', () => { if ($('#sources').children.length > 2) row.remove(); });
  row.append(remove); $('#sources').append(row);
}
addSource(); addSource();
$('#add-source').addEventListener('click', addSource);

function setLoggedIn(value) {
  loginForm.hidden = value; editor.hidden = !value;
  if (value) loadCounts();
}
async function api(path, body) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) });
  const data = await response.json();
  if (response.status === 401 && path !== '/api/admin/login') { token = ''; sessionStorage.removeItem('trivia-admin-token'); setLoggedIn(false); }
  return { response, data };
}
async function downloadXlsx(path, fallbackName) {
  const response = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {}, cache: 'no-store' });
  if (response.status === 401) { token = ''; sessionStorage.removeItem('trivia-admin-token'); setLoggedIn(false); }
  if (!response.ok) { const problem = await response.json().catch(() => ({})); throw new Error(problem.error || '파일을 내려받지 못했습니다.'); }
  const blob = await response.blob();
  const disposition = response.headers.get('Content-Disposition') || '';
  const name = disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallbackName;
  const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = name; link.click(); URL.revokeObjectURL(link.href);
}
function showImportResult(data) {
  const panel = $('#xlsx-results'); panel.replaceChildren();
  const summary = document.createElement('p'); summary.textContent = `추가 ${data.added.length}개 · 거절 ${data.rejected.length}개`; panel.append(summary);
  const table = document.createElement('table'); const head = document.createElement('tr');
  for (const label of ['결과', '시트', '행', '문제 / ID', '이유']) { const th = document.createElement('th'); th.textContent = label; head.append(th); }
  const thead = document.createElement('thead'); thead.append(head); table.append(thead);
  const body = document.createElement('tbody');
  for (const item of data.added) { const tr = document.createElement('tr'); for (const value of ['추가', item.sheet, item.row, item.id, '']) { const td = document.createElement('td'); td.textContent = String(value); tr.append(td); } body.append(tr); }
  for (const item of data.rejected) { const tr = document.createElement('tr'); for (const value of ['거절', item.sheet, item.row, String(item.question || '').slice(0, 100), (item.reasons || []).join(' · ')]) { const td = document.createElement('td'); td.textContent = String(value); tr.append(td); } body.append(tr); }
  table.append(body); panel.append(table);
}
function collect() {
  const sources = [...$('#sources').querySelectorAll('.source-row')].map((row) => {
    const value = Object.fromEntries([...row.querySelectorAll('[data-source]')].map((input) => [input.dataset.source, input.value.trim()]));
    return { publisher: value.publisher, title: value.title, url: value.url, keywords: value.keywords.split(',').map((word) => word.trim()).filter(Boolean) };
  });
  return { category: $('#category').value, question: $('#question').value, choices: [...$('#choice-fields').querySelectorAll('[data-choice]')].map((input) => input.value), answer: Number($('#choice-fields input[name="answer"]:checked')?.value), explanation: $('#explanation').value, sources };
}
function showChecks(checks = []) {
  results.replaceChildren();
  for (const check of checks) {
    const item = document.createElement('li'); item.className = check.ok ? 'check-ok' : 'check-fail';
    const mark = document.createElement('strong'); mark.textContent = check.ok ? '✓ ' : '✗ ';
    const name = document.createElement('strong'); name.textContent = `${check.name}: `;
    const message = document.createElement('span'); message.textContent = check.message;
    item.append(mark, name, message); results.append(item);
  }
}
async function loadCounts() {
  try {
    const questions = await (await fetch('data/questions.json', { cache: 'no-cache' })).json();
    $('#category-counts').textContent = labels.map((name) => `${name} ${questions.filter((q) => q.category === name).length}`).join(' · ');
  } catch { $('#category-counts').textContent = '문항 수를 불러오지 못했습니다'; }
}
async function runCheck(save) {
  showChecks();
  status.textContent = '출처와 문항을 확인하는 중입니다…';
  checkButton.disabled = true;
  submitButton.disabled = true;
  try {
    const { response, data } = await api(save ? '/api/admin/questions' : '/api/admin/check', collect());
    showChecks(data.checks);
    if (!response.ok) status.textContent = data.error || '검사에 실패했습니다. 결과를 확인해 주세요.';
    else if (data.ok && save) {
      status.textContent = `문항 ${data.id}을 추가했습니다.`;
      $('#question-form').reset(); $('#choice-fields').replaceChildren(); for (let i = 0; i < 4; i += 1) addChoice(i);
      $('#sources').replaceChildren(); addSource(); addSource(); loadCounts();
    } else status.textContent = data.ok ? '모든 검사를 통과했습니다.' : '통과하지 못한 항목이 있습니다.';
  } catch (error) { status.textContent = `요청에 실패했습니다: ${error.message}`; }
  finally { checkButton.disabled = false; submitButton.disabled = false; }
}
loginForm.addEventListener('submit', async (event) => {
  event.preventDefault(); status.textContent = '로그인 중입니다…';
  try {
    const { response, data } = await api('/api/admin/login', { password: $('#password').value });
    if (!response.ok) { status.textContent = data.error || '로그인하지 못했습니다.'; return; }
    token = data.token; sessionStorage.setItem('trivia-admin-token', token); $('#password').value = ''; status.textContent = ''; setLoggedIn(true);
  } catch (error) { status.textContent = `로그인 요청에 실패했습니다: ${error.message}`; }
});
$('#logout').addEventListener('click', () => { token = ''; sessionStorage.removeItem('trivia-admin-token'); setLoggedIn(false); status.textContent = '로그아웃했습니다.'; });
$('#check-button').addEventListener('click', () => runCheck(false));
$('#question-form').addEventListener('submit', (event) => { event.preventDefault(); runCheck(true); });
$('#export-xlsx').addEventListener('click', async () => {
  status.textContent = '문항 엑셀을 준비하는 중입니다…';
  try { await downloadXlsx('/api/admin/export.xlsx', 'trivia-questions.xlsx'); status.textContent = '문항 엑셀을 내려받았습니다.'; }
  catch (error) { status.textContent = error.message; }
});
$('#template-xlsx').addEventListener('click', async () => {
  status.textContent = '빈 양식을 준비하는 중입니다…';
  try { await downloadXlsx('/api/admin/template.xlsx', 'trivia-template.xlsx'); status.textContent = '빈 양식을 내려받았습니다.'; }
  catch (error) { status.textContent = error.message; }
});
$('#import-xlsx').addEventListener('click', async () => {
  const file = $('#xlsx-file').files[0];
  if (!file) { status.textContent = '올릴 .xlsx 파일을 선택해 주세요.'; return; }
  if (!file.name.toLowerCase().endsWith('.xlsx')) { status.textContent = '.xlsx 파일만 올릴 수 있습니다.'; return; }
  const button = $('#import-xlsx'); button.disabled = true; $('#export-xlsx').disabled = true; $('#template-xlsx').disabled = true;
  status.textContent = '엑셀 문항과 출처를 검사하는 중입니다…'; $('#xlsx-results').replaceChildren();
  try {
    const response = await fetch('/api/admin/import', { method: 'POST', headers: { 'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: file });
    const data = await response.json();
    if (response.status === 401) { token = ''; sessionStorage.removeItem('trivia-admin-token'); setLoggedIn(false); }
    if (!response.ok) throw new Error(data.error || '엑셀을 올리지 못했습니다.');
    showImportResult(data); status.textContent = `엑셀 처리 완료: 추가 ${data.added.length}개, 거절 ${data.rejected.length}개.`;
    if (data.added.length) loadCounts();
  } catch (error) { status.textContent = `엑셀 업로드 실패: ${error.message}`; }
  finally { button.disabled = false; $('#export-xlsx').disabled = false; $('#template-xlsx').disabled = false; }
});
setLoggedIn(Boolean(token));
