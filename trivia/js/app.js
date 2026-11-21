import { CATEGORIES, buildQuiz, calculateScore, createSummary } from './game.js';
import { createTimer } from './timer.js';
import { MODES, getModeRecords, loadRecords, saveRecord } from './leaderboard.js';

const $ = (selector) => document.querySelector(selector);
const introScreen = $('#intro-screen');
const startScreen = $('#start-screen');
const quizScreen = $('#quiz-screen');
const summaryScreen = $('#summary-screen');
const leaderboardScreen = $('#leaderboard-screen');
const nicknameInput = $('#nickname');
let questions = [];
let quiz = [];
let index = 0;
let score = 0;
let mode = '';
let nickname = '';
let timer;
let answered = false;
let results = [];
let lastRecord = null;
let records = [];
let storageAvailable = true;

async function loadQuestions() {
  document.querySelectorAll('[data-category]').forEach((button) => { button.disabled = true; });
  const response = await fetch('data/questions.json', { cache: 'no-cache' });
  if (!response.ok) throw new Error('문제 데이터를 불러오지 못했습니다.');
  questions = await response.json();
  document.querySelectorAll('[data-category]').forEach((button) => { button.disabled = false; });
}

function setScreen(screen) {
  if (screen !== quizScreen) timer?.pause();
  for (const item of [introScreen, startScreen, quizScreen, summaryScreen, leaderboardScreen]) item.hidden = item !== screen;
}

function enterGame() {
  setScreen(startScreen);
  nicknameInput.focus({ preventScroll: true });
}

function updateTimer(seconds) {
  const safeSeconds = Math.max(0, seconds);
  $('#timer-number').textContent = String(Math.floor(safeSeconds));
  $('#timer-bar').style.width = `${Math.min(100, safeSeconds / 30 * 100)}%`;
  $('#timer-bar').classList.toggle('warning', safeSeconds <= 10);
  $('#timer-number').classList.toggle('warning-text', safeSeconds <= 10);
}

function startGame(category) {
  const cleaned = nicknameInput.value.trim();
  if (!cleaned || cleaned.length > 10) {
    $('#name-error').textContent = '닉네임을 1~10자로 입력해 주세요.';
    nicknameInput.focus();
    return;
  }
  $('#name-error').textContent = '';
  nickname = cleaned;
  mode = category;
  quiz = buildQuiz(questions, category);
  index = 0;
  score = 0;
  results = [];
  setScreen(quizScreen);
  showQuestion();
}

function showQuestion() {
  answered = false;
  const question = quiz[index];
  $('#category-label').textContent = question.category;
  $('#progress-label').textContent = `${index + 1} / ${quiz.length}`;
  $('#score-label').textContent = `${score}점`;
  $('#progress-bar').style.width = `${index / quiz.length * 100}%`;
  $('#question-text').textContent = question.question;
  $('#feedback').hidden = true;
  const choices = $('#choices');
  choices.replaceChildren();
  question.choices.forEach((choice, choiceIndex) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'choice';
    button.dataset.index = String(choiceIndex);
    button.innerHTML = `<span class="choice-key">${choiceIndex + 1}</span><span></span>`;
    button.lastElementChild.textContent = choice;
    button.addEventListener('click', () => answer(choiceIndex, false));
    choices.append(button);
  });
  updateTimer(30);
  timer = createTimer({ duration: 30, onTick: updateTimer, onExpire: () => answer(null, true) });
  timer.start();
  $('#question-text').focus({ preventScroll: true });
}

function answer(choiceIndex, timedOut) {
  if (answered) return;
  answered = true;
  const remainingSeconds = timer.remaining();
  timer.pause();
  const question = quiz[index];
  const correct = !timedOut && choiceIndex === question.answer;
  updateTimer(remainingSeconds);
  const points = calculateScore({ correct, remainingSeconds, timedOut });
  score += points.total;
  results.push({ question, correct, timedOut, points });
  const buttons = [...$('#choices').querySelectorAll('button')];
  buttons.forEach((button, i) => {
    button.disabled = true;
    if (i === question.answer) {
      button.classList.add('correct');
      button.setAttribute('aria-label', `${question.choices[i]} 정답`);
      button.insertAdjacentHTML('beforeend', '<span class="choice-mark" aria-hidden="true">✓</span>');
    } else if (i === choiceIndex) {
      button.classList.add('incorrect');
      button.setAttribute('aria-label', `${question.choices[i]} 선택한 오답`);
      button.insertAdjacentHTML('beforeend', '<span class="choice-mark" aria-hidden="true">✗</span>');
    }
  });
  const title = timedOut ? '⌛ 시간 초과' : correct ? '✓ 정답!' : '✗ 오답';
  $('#feedback-title').textContent = title;
  $('#feedback-title').className = correct ? 'result-correct' : 'result-wrong';
  $('#earned-points').textContent = `이번 문제 +${points.total}점 (기본 ${points.base} + 보너스 ${points.bonus})`;
  $('#explanation').textContent = question.explanation;
  const links = $('#source-links');
  links.replaceChildren();
  question.sources.forEach((source) => {
    const link = document.createElement('a');
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = source.publisher;
    links.append(link);
  });
  $('#score-label').textContent = `${score}점`;
  $('#feedback').hidden = false;
  $('#next-button').textContent = index === quiz.length - 1 ? '점수 요약 보기' : '다음 문제';
  $('#next-button').focus();
}

function showSummary() {
  const summary = createSummary(results, mode);
  lastRecord = { id: `${Date.now()}-${Math.random().toString(36).slice(2)}`, nickname, mode, ...summary, playedAt: new Date().toISOString() };
  let result;
  try { result = saveRecord(window.localStorage, lastRecord); } catch { result = { saved: false, records: [], rank: null }; }
  storageAvailable = result.saved;
  if (result.saved) records = result.records;
  const content = $('#summary-content');
  content.replaceChildren();
  const details = [
    `${nickname}님의 ${mode === '전체' ? '전체 도전' : `${mode} 퀴즈`} 결과`,
    `총점 ${summary.score}점`,
    `기본 점수 ${summary.baseScore}점 + 보너스 ${summary.bonusScore}점`,
    `정답 ${summary.correct} / ${summary.total} · 정답률 ${summary.total ? Math.round(summary.correct / summary.total * 100) : 0}% · 시간 초과 ${summary.timeouts}문제`
  ];
  details.forEach((text, i) => {
    const p = document.createElement('p');
    p.textContent = text;
    if (i === 1) p.className = 'summary-score';
    content.append(p);
  });
  if (mode === '전체') {
    const heading = document.createElement('h2');
    heading.textContent = '카테고리별 결과';
    const list = document.createElement('ul');
    CATEGORIES.forEach((category) => {
      const item = document.createElement('li');
      const result = summary.byCategory[category] ?? { score: 0, correct: 0 };
      const questionCount = quiz.filter((question) => question.category === category).length;
      item.textContent = `${category}: ${result.score}점 · 정답 ${result.correct} / ${questionCount}`;
      list.append(item);
    });
    content.append(heading, list);
  }
  if (storageAvailable) {
    const rank = document.createElement('p');
    rank.className = 'summary-rank';
    rank.textContent = `${mode === '전체' ? '전체 도전' : mode} 순위 ${result.rank == null ? '순위 집계 중' : `${result.rank}위`}`;
    content.append(rank);
  }
  $('#save-warning').hidden = storageAvailable;
  setScreen(summaryScreen);
  $('#summary-title').focus({ preventScroll: true });
}

function renderLeaderboard(initialMode = '한국사') {
  try {
    const loaded = loadRecords(window.localStorage);
    records = loaded.records;
    storageAvailable = loaded.saved;
  } catch { storageAvailable = false; records = []; }
  const tabs = $('#leaderboard-tabs');
  tabs.replaceChildren();
  MODES.forEach((item) => {
    const button = document.createElement('button');
    button.type = 'button'; button.role = 'tab'; button.dataset.mode = item;
    button.id = `leaderboard-tab-${MODES.indexOf(item)}`;
    button.setAttribute('aria-controls', 'leaderboard-content');
    button.setAttribute('aria-selected', String(item === initialMode));
    button.tabIndex = item === initialMode ? 0 : -1;
    button.textContent = item === '전체' ? '전체 도전' : item;
    button.addEventListener('click', () => selectLeaderboardMode(item));
    tabs.append(button);
  });
  selectLeaderboardMode(initialMode);
  setScreen(leaderboardScreen);
  $('#leaderboard-title').focus({ preventScroll: true });
}

function selectLeaderboardMode(selectedMode) {
  const tabs = [...$('#leaderboard-tabs').querySelectorAll('[role="tab"]')];
  const selectedTab = tabs.find((tab) => tab.dataset.mode === selectedMode);
  tabs.forEach((tab) => {
    const selected = tab.dataset.mode === selectedMode;
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
  });
  const content = $('#leaderboard-content');
  content.setAttribute('role', 'tabpanel');
  content.setAttribute('aria-labelledby', selectedTab.id);
  content.replaceChildren();
  const entries = getModeRecords(records, selectedMode);
  if (!entries.length) {
    const empty = document.createElement('p'); empty.textContent = '아직 기록이 없어요'; content.append(empty); return;
  }
  const list = document.createElement('ol'); list.className = 'leaderboard-list';
  entries.forEach((record, index) => {
    const row = document.createElement('li');
    row.className = 'leaderboard-row';
    if (lastRecord?.id === record.id) row.classList.add('just-set');
    const rank = document.createElement('strong'); rank.textContent = `${index + 1}위`;
    const name = document.createElement('span'); name.className = 'leaderboard-name'; name.textContent = record.nickname;
    const score = document.createElement('span'); score.textContent = `${record.score}점`;
    const correct = document.createElement('span'); correct.textContent = `${record.correct} / ${record.total}`;
    const date = document.createElement('time'); date.dateTime = record.playedAt; date.textContent = record.playedAt.slice(0, 10);
    row.append(rank, name, score, correct, date); list.append(row);
  });
  content.append(list);
}

document.querySelectorAll('[data-category]').forEach((button) => button.addEventListener('click', () => startGame(button.dataset.category)));
$('#next-button').addEventListener('click', () => {
  if (index === quiz.length - 1) showSummary();
  else { index += 1; showQuestion(); }
});
$('#summary-home-button').addEventListener('click', () => setScreen(startScreen));
$('#replay-button').addEventListener('click', () => { nicknameInput.value = nickname; startGame(mode); });
$('#summary-leaderboard-button').addEventListener('click', () => renderLeaderboard(mode));
$('#start-leaderboard-button').addEventListener('click', () => renderLeaderboard('한국사'));
$('#leaderboard-home-button').addEventListener('click', () => setScreen(startScreen));
$('#enter-button').addEventListener('click', enterGame);
$('#leaderboard-tabs').addEventListener('keydown', (event) => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const tabs = [...$('#leaderboard-tabs').querySelectorAll('[role="tab"]')];
  const current = tabs.indexOf(document.activeElement);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
  event.preventDefault(); tabs[next].focus(); tabs[next].click();
});
document.addEventListener('keydown', (event) => {
  if (quizScreen.hidden) return;
  if (event.key === 'Enter' && answered && !$('#feedback').hidden) {
    event.preventDefault();
    $('#next-button').click();
    return;
  }
  if (answered) return;
  if (/^[1-4]$/.test(event.key)) {
    event.preventDefault();
    answer(Number(event.key) - 1, false);
  }
});

loadQuestions().catch((error) => {
  $('#intro-error').textContent = error.message;
  $('#name-error').textContent = error.message;
  document.querySelectorAll('[data-category]').forEach((button) => { button.disabled = true; });
});
