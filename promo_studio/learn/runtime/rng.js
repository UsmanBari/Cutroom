// Deterministic Park-Miller LCG PRNG so every render frame is strictly reproducible.
export function createRng(seed = 7) {
  let state = Math.max(1, Math.floor(Math.abs(seed)) % 2147483647) || 7;
  return function rnd() {
    state = (state * 16807) % 2147483647;
    return (state - 1) / 2147483646;
  };
}
