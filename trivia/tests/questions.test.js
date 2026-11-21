import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const questionsPath = path.resolve(__dirname, '../data/questions.json');

test('questions.json validation', async (t) => {
  await t.test('file exists and is valid JSON array', () => {
    assert.ok(fs.existsSync(questionsPath), 'questions.json must exist');
    const content = fs.readFileSync(questionsPath, 'utf8');
    const questions = JSON.parse(content);
    assert.ok(Array.isArray(questions), 'questions.json must be an array');
    assert.equal(questions.length, 40, 'must have exactly 40 questions');
  });

  const content = fs.readFileSync(questionsPath, 'utf8');
  const questions = JSON.parse(content);

  const categories = ['한국사', '과학', '지리', '일반상식'];
  const categoryPrefixMap = {
    '한국사': 'kh-',
    '과학': 'sc-',
    '지리': 'ge-',
    '일반상식': 'gk-'
  };

  await t.test('category distribution (10 per category)', () => {
    const counts = {};
    for (const cat of categories) counts[cat] = 0;

    for (const q of questions) {
      assert.ok(categories.includes(q.category), `Invalid category: ${q.category}`);
      counts[q.category]++;
    }

    for (const cat of categories) {
      assert.equal(counts[cat], 10, `Category ${cat} must have exactly 10 questions`);
    }
  });

  await t.test('id format and uniqueness', () => {
    const ids = new Set();
    for (const q of questions) {
      assert.ok(typeof q.id === 'string' && q.id.length > 0, 'id must be non-empty string');
      assert.ok(!ids.has(q.id), `Duplicate id found: ${q.id}`);
      ids.add(q.id);

      const expectedPrefix = categoryPrefixMap[q.category];
      assert.ok(q.id.startsWith(expectedPrefix), `id ${q.id} must start with ${expectedPrefix}`);
    }
  });

  await t.test('question and explanation are valid non-empty strings', () => {
    for (const q of questions) {
      assert.ok(typeof q.question === 'string' && q.question.trim().length > 0, `Question empty for id ${q.id}`);
      assert.ok(typeof q.explanation === 'string' && q.explanation.trim().length > 0, `Explanation empty for id ${q.id}`);
    }
  });

  await t.test('choices format and validation', () => {
    for (const q of questions) {
      assert.ok(Array.isArray(q.choices), `choices must be array for id ${q.id}`);
      assert.equal(q.choices.length, 4, `choices must have exactly 4 items for id ${q.id}`);

      const set = new Set();
      for (const choice of q.choices) {
        assert.ok(typeof choice === 'string' && choice.trim().length > 0, `choice must be non-empty string for id ${q.id}`);
        assert.ok(!set.has(choice.trim()), `duplicate choice "${choice}" for id ${q.id}`);
        set.add(choice.trim());
      }
    }
  });

  await t.test('answer format and distribution', () => {
    const answerCounts = [0, 0, 0, 0];
    for (const q of questions) {
      assert.ok(Number.isInteger(q.answer), `answer must be integer for id ${q.id}`);
      assert.ok(q.answer >= 0 && q.answer <= 3, `answer must be 0~3 for id ${q.id}`);
      answerCounts[q.answer]++;
    }

    // answer distribution: 8~12 per option across 40 questions
    for (let i = 0; i < 4; i++) {
      assert.ok(
        answerCounts[i] >= 8 && answerCounts[i] <= 12,
        `Answer index ${i} count (${answerCounts[i]}) should be between 8 and 12`
      );
    }
  });

  await t.test('sources validation', () => {
    for (const q of questions) {
      assert.ok(Array.isArray(q.sources), `sources must be array for id ${q.id}`);
      assert.ok(q.sources.length >= 2, `sources must have at least 2 items for id ${q.id}`);

      const publishers = new Set();
      for (const src of q.sources) {
        assert.ok(typeof src.title === 'string' && src.title.trim().length > 0, `source title required for id ${q.id}`);
        assert.ok(typeof src.publisher === 'string' && src.publisher.trim().length > 0, `source publisher required for id ${q.id}`);
        assert.ok(typeof src.url === 'string' && src.url.startsWith('https://'), `source url must start with https:// for id ${q.id}`);
        publishers.add(src.publisher.trim());
      }

      assert.ok(publishers.size >= 2, `id ${q.id} must have at least 2 distinct publishers, found: ${Array.from(publishers).join(', ')}`);
    }
  });

  await t.test('verifiedAt format (YYYY-MM-DD)', () => {
    const dateRegex = /^\d{4}-\d{2}-\d{2}$/;
    for (const q of questions) {
      assert.ok(typeof q.verifiedAt === 'string', `verifiedAt must be string for id ${q.id}`);
      assert.ok(dateRegex.test(q.verifiedAt), `verifiedAt must match YYYY-MM-DD for id ${q.id}`);
    }
  });
});
