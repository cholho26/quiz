export function createTimer({ duration = 30, now = () => performance.now(), onTick = () => {}, onExpire = () => {}, interval = 100 } = {}) {
  let startedAt = 0;
  let elapsedBeforePause = 0;
  let handle = null;
  let expired = false;
  const elapsed = () => elapsedBeforePause + (handle === null ? 0 : Math.max(0, now() - startedAt));
  const remaining = () => Math.max(0, duration - elapsed() / 1000);
  const tick = () => {
    const seconds = remaining();
    onTick(seconds);
    if (seconds <= 0 && !expired) { expired = true; pause(); onExpire(); }
  };
  const start = () => {
    if (handle !== null || expired) return;
    startedAt = now();
    handle = setInterval(tick, interval);
    tick();
  };
  const pause = () => {
    if (handle === null) return;
    elapsedBeforePause += Math.max(0, now() - startedAt);
    clearInterval(handle);
    handle = null;
  };
  const reset = () => { pause(); elapsedBeforePause = 0; expired = false; onTick(duration); };
  return { start, pause, reset, remaining, isRunning: () => handle !== null };
}
