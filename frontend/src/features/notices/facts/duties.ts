/** 신청을 받는 공지에서 접지 않고 보이는 평소의 주의. 읽을 때 많은 학생이 걸리는 것부터 적어 둔다. */
const USUAL = 1;

/**
 * 접지 않고 보일 주의와 `자세히`에 둘 주의. 접수를 못 하게 되는 조건(`blocking`은 그 차례)은 몇 개든
 * 앞에 보인다. 신청을 받지 않는 공지는 모두 보인다.
 */
export function splitDuties(
  duties: string[],
  blocking: number[] = [],
  applying = true,
): { shown: string[]; more: string[] } {
  if (!applying) return { shown: duties, more: [] };
  const stops = duties.filter((_, i) => blocking.includes(i));
  const usual = duties.slice(0, USUAL).filter((_, i) => !blocking.includes(i));
  const shown = [...stops, ...usual];
  return { shown, more: duties.filter((_, i) => i >= USUAL && !blocking.includes(i)) };
}
