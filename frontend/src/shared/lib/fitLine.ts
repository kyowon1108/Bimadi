/**
 * 한 줄에 다 안 들 때 보일 것을 차례대로 낸다. 글자 중간에서 자르지 않고 칸째 뺀다.
 * 뒤 칸부터 빼고, 첫 칸조차 안 들면 마지막 칸만 남긴다. 그것도 안 들면 비운다.
 * `["월 50만원", "학생복지팀"]` → 둘 다, `월 50만원`만, `학생복지팀`만, 빈 줄
 */
export function fitCandidates(parts: readonly string[]): string[][] {
  const kept = parts.map((part) => part.trim()).filter(Boolean);
  const out: string[][] = [];
  for (let n = kept.length; n >= 1; n -= 1) out.push(kept.slice(0, n));
  if (kept.length > 1) out.push([kept[kept.length - 1]]);
  out.push([]);
  return out;
}
