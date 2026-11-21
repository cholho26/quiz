export const LEADERBOARD_KEY = 'trivia-leaderboard-v1';
export const MODES = ['한국사', '과학', '지리', '일반상식', '전체'];

export function compareRecords(a, b) {
  return b.score - a.score || b.correct - a.correct || Date.parse(a.playedAt) - Date.parse(b.playedAt);
}

function validRecord(record) {
  return record && typeof record === 'object' && typeof record.id === 'string' && typeof record.nickname === 'string' && MODES.includes(record.mode)
    && Number.isInteger(record.score) && record.score >= 0 && Number.isInteger(record.baseScore) && record.baseScore >= 0
    && Number.isInteger(record.bonusScore) && record.bonusScore >= 0
    && Number.isInteger(record.correct) && Number.isInteger(record.total) && record.correct >= 0 && record.total >= 0 && record.correct <= record.total
    && record.byCategory !== null && typeof record.byCategory === 'object' && !Array.isArray(record.byCategory)
    && Number.isInteger(record.timeouts) && record.timeouts >= 0
    && typeof record.playedAt === 'string' && Number.isFinite(Date.parse(record.playedAt));
}

export function loadRecords(storage) {
  try {
    const raw = storage.getItem(LEADERBOARD_KEY);
    if (!raw) return { records: [], saved: true };
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return { records: [], saved: true };
    return { records: parsed.filter(validRecord), saved: true };
  } catch {
    return { records: [], saved: false };
  }
}

export function getRank(records, record) {
  const sorted = records.filter((item) => item.mode === record.mode).sort(compareRecords);
  const index = sorted.findIndex((item) => item.id === record.id);
  return index < 0 ? null : index + 1;
}

export function saveRecord(storage, record) {
  try {
    const loaded = loadRecords(storage);
    if (!loaded.saved) return { saved: false, records: [], rank: null };
    const records = loaded.records.filter((item) => item.id !== record.id);
    records.push(record);
    const trimmed = MODES.flatMap((mode) => records.filter((item) => item.mode === mode).sort(compareRecords).slice(0, 100));
    storage.setItem(LEADERBOARD_KEY, JSON.stringify(trimmed));
    return { saved: true, records: trimmed, rank: getRank(trimmed, record) };
  } catch {
    return { saved: false, records: [], rank: null };
  }
}

export function getModeRecords(records, mode, limit = 10) {
  return records.filter((record) => record.mode === mode).sort(compareRecords).slice(0, limit);
}
