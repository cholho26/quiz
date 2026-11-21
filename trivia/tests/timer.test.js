import test from 'node:test';
import assert from 'node:assert/strict';
import { createTimer } from '../js/timer.js';

test('starts with the full duration and counts down from the injected clock', () => {
  let now = 0;
  const timer = createTimer({ now: () => now });

  timer.start();
  assert.equal(timer.remaining(), 30);

  now = 8_300;
  assert.equal(timer.remaining(), 21.7);
  timer.pause();
});

test('keeps the remaining time fixed while paused', () => {
  let now = 0;
  const timer = createTimer({ now: () => now });

  timer.start();
  now = 8_300;
  timer.pause();
  assert.equal(timer.remaining(), 21.7);

  now = 20_000;
  assert.equal(timer.remaining(), 21.7);
});

test('calls onExpire once when the injected clock reaches the duration', async () => {
  let now = 0;
  let expirations = 0;
  const timer = createTimer({ now: () => now, interval: 1, onExpire: () => { expirations += 1; } });

  timer.start();
  now = 30_000;
  assert.equal(timer.remaining(), 0);
  await new Promise((resolve) => setTimeout(resolve, 10));

  assert.equal(expirations, 1);
  assert.equal(timer.isRunning(), false);
});
