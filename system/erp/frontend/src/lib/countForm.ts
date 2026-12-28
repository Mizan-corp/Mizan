/** Which form of a counted Arabic noun `n` takes: one (واحد), two (the dual), three to ten (plural), or
 * eleven up (singular). */
export function countForm(n: number): 0 | 1 | 2 | 3 {
  if (n === 1) return 0;
  if (n === 2) return 1;
  const tail = Math.abs(n) % 100;
  return tail >= 3 && tail <= 10 ? 2 : 3;
}
