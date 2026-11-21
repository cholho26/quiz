import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { buildQuiz, calculateScore, createSummary, CATEGORIES } from '../js/game.js';

const questions = JSON.parse(await readFile(new URL('../data/questions.json', import.meta.url), 'utf8'));
const fixedRandom = () => 0.37;

test('category mode selects exactly ten questions from that category', () => {
  for (const category of CATEGORIES) {
    const quiz = buildQuiz(questions, category, fixedRandom);
    assert.equal(quiz.length, 10);
    assert.ok(quiz.every((question) => question.category === category));
  }
});

test('categories with more than ten questions select a seeded random subset', () => {
  const expanded = [...questions, ...questions.filter((q) => q.category === '한국사').slice(0, 3).map((q, i) => ({ ...q, id: `extra-${i}`, question: `${q.question} 추가` }))];
  const one = buildQuiz(expanded, '한국사', () => 0.1);
  const two = buildQuiz(expanded, '한국사', () => 0.8);
  assert.equal(one.length, 10);
  assert.equal(two.length, 10);
  assert.notDeepEqual(one.map((q) => q.id), two.map((q) => q.id));
});

test('full challenge has forty questions in category order, ten each', () => {
  const quiz = buildQuiz(questions, '전체', fixedRandom);
  assert.equal(quiz.length, 40);
  assert.deepEqual(quiz.map((q) => q.category), CATEGORIES.flatMap((category) => Array(10).fill(category)));
});

test('shuffled choices retain the correct answer across deterministic random streams', () => {
  for (let seed = 1; seed <= 20; seed += 1) {
    let state = seed;
    const random = () => ((state = (state * 48271) % 2147483647) - 1) / 2147483646;
    for (const question of buildQuiz(questions, '전체', random)) {
      assert.equal(question.choices[question.answer], questions.find((original) => original.id === question.id).choices[questions.find((original) => original.id === question.id).answer]);
    }
  }
});

test('scoring uses floored remaining seconds and awards no points for misses or timeouts', () => {
  assert.deepEqual(calculateScore({ correct: true, remainingSeconds: 30 }), { base: 10, bonus: 30, total: 40 });
  assert.deepEqual(calculateScore({ correct: true, remainingSeconds: 21.7 }), { base: 10, bonus: 21, total: 31 });
  assert.deepEqual(calculateScore({ correct: true, remainingSeconds: 0.4 }), { base: 10, bonus: 0, total: 10 });
  assert.deepEqual(calculateScore({ correct: false, remainingSeconds: 20 }), { base: 0, bonus: 0, total: 0 });
  assert.deepEqual(calculateScore({ correct: true, remainingSeconds: 0, timedOut: true }), { base: 0, bonus: 0, total: 0 });
});

test('summary totals match component sums and category aggregates', () => {
  const quiz = buildQuiz(questions, '전체', fixedRandom);
  const results = quiz.map((question, i) => ({ question, correct: i % 2 === 0, timedOut: i === 3, points: calculateScore({ correct: i % 2 === 0, remainingSeconds: i % 2 === 0 ? 21.7 : 0, timedOut: i === 3 }) }));
  const summary = createSummary(results, '전체');
  assert.equal(summary.score, summary.baseScore + summary.bonusScore);
  assert.equal(summary.score, Object.values(summary.byCategory).reduce((sum, category) => sum + category.score, 0));
});
