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
setLoggedIn(Boolean(token));
