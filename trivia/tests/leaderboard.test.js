import test from 'node:test';
import assert from 'node:assert/strict';
import { getModeRecords, getRank, loadRecords, saveRecord } from '../js/leaderboard.js';

function memoryStorage(initial = null) {
  let value = initial;
  return { getItem: () => value, setItem: (_key, next) => { value = next; }, read: () => value };
}
function record(id, mode, score, correct = 5, playedAt = '2026-01-01T00:00:00.000Z') {
  return { id, nickname: id, mode, score, baseScore: score, bonusScore: 0, correct, total: 10, byCategory: {}, timeouts: 0, playedAt };
}

test('records sort by score, correct answers, then earliest play time', () => {
  const storage = memoryStorage();
  for (const entry of [record('late', '과학', 100, 8, '2026-01-03'), record('fewer', '과학', 100, 7), record('early', '과학', 100, 8, '2026-01-01')]) saveRecord(storage, entry);
  assert.deepEqual(getModeRecords(loadRecords(storage).records, '과학').map((entry) => entry.id), ['early', 'late', 'fewer']);
});

test('modes stay separate and new rank matches sorted position', () => {
  const storage = memoryStorage();
  saveRecord(storage, record('science', '과학', 90));
  const result = saveRecord(storage, record('history', '한국사', 80));
  assert.equal(result.rank, 1);
  assert.equal(getRank(result.records, record('science', '과학', 90)), 1);
  assert.deepEqual(getModeRecords(result.records, '한국사').map((entry) => entry.id), ['history']);
});

test('only the lowest records over 100 per mode are removed', () => {
  const storage = memoryStorage();
  for (let i = 0; i < 101; i += 1) saveRecord(storage, record(`s${i}`, '과학', i));
  saveRecord(storage, record('history', '한국사', 1));
  const loaded = loadRecords(storage).records;
  assert.equal(getModeRecords(loaded, '과학', 200).length, 100);
  assert.equal(loaded.some((entry) => entry.id === 's0'), false);
  assert.equal(loaded.some((entry) => entry.id === 'history'), true);
});

test('broken JSON and storage errors fail safely', () => {
  assert.deepEqual(loadRecords(memoryStorage('{')).records, []);
  const throwing = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); } };
  assert.equal(loadRecords(throwing).saved, false);
  assert.equal(saveRecord(throwing, record('x', '과학', 1)).saved, false);
});

test('malformed individual entries are filtered out', () => {
  const storage = memoryStorage(JSON.stringify([record('ok', '과학', 10), { mode: '과학', score: 'bad' }]));
  assert.deepEqual(loadRecords(storage).records.map((entry) => entry.id), ['ok']);
});

test('records with invalid counters or byCategory values are filtered out', () => {
  const valid = record('ok', '과학', 10);
  const invalid = [
    { ...valid, id: 'score-fraction', score: 1.5 },
    { ...valid, id: 'score-negative', score: -1 },
    { ...valid, id: 'base-score-fraction', baseScore: 1.5 },
    { ...valid, id: 'base-score-negative', baseScore: -1 },
    { ...valid, id: 'bonus-score-fraction', bonusScore: 1.5 },
    { ...valid, id: 'bonus-score-negative', bonusScore: -1 },
    { ...valid, id: 'correct-negative', correct: -1 },
    { ...valid, id: 'correct-over-total', correct: 11 },
    { ...valid, id: 'total-fraction', total: 10.5 },
    { ...valid, id: 'timeouts-negative', timeouts: -1 },
    { ...valid, id: 'timeouts-fraction', timeouts: 1.5 },
    { ...valid, id: 'category-array', byCategory: [] }
  ];
  const storage = memoryStorage(JSON.stringify([valid, ...invalid]));
  assert.deepEqual(loadRecords(storage).records.map((entry) => entry.id), ['ok']);
});
