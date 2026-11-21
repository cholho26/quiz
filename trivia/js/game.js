export const CATEGORIES = ['한국사', '과학', '지리', '일반상식'];
export const BASE_POINTS = 10;
export const QUESTION_TIME = 30;

export function shuffle(items, random = Math.random) {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

export function prepareQuestion(question, random = Math.random) {
  const choices = shuffle(question.choices.map((text, index) => ({ text, correct: index === question.answer })), random);
  return { ...question, choices: choices.map((choice) => choice.text), answer: choices.findIndex((choice) => choice.correct) };
}

export function buildQuiz(questions, category = '전체', random = Math.random) {
  const selected = category === '전체'
    ? CATEGORIES.flatMap((name) => shuffle(questions.filter((question) => question.category === name), random).slice(0, 10))
    : shuffle(questions.filter((question) => question.category === category), random).slice(0, 10);
  return selected.map((question) => prepareQuestion(question, random));
}

export function calculateScore({ correct, remainingSeconds = 0, timedOut = false }) {
  if (!correct || timedOut) return { base: 0, bonus: 0, total: 0 };
  const bonus = Math.max(0, Math.min(QUESTION_TIME, Math.floor(remainingSeconds)));
  return { base: BASE_POINTS, bonus, total: BASE_POINTS + bonus };
}

export function createSummary(results, mode) {
  const summary = { mode, total: results.length, score: 0, baseScore: 0, bonusScore: 0, correct: 0, timeouts: 0, byCategory: {} };
  for (const result of results) {
    const category = result.question.category;
    summary.byCategory[category] ??= { score: 0, correct: 0 };
    summary.score += result.points.total;
    summary.baseScore += result.points.base;
    summary.bonusScore += result.points.bonus;
    if (result.correct) { summary.correct += 1; summary.byCategory[category].correct += 1; }
    if (result.timedOut) summary.timeouts += 1;
    summary.byCategory[category].score += result.points.total;
  }
  return summary;
}
