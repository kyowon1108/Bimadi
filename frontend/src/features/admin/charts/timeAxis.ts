import type { Dashboard } from "../adminApi";
import { formatClock, formatDate, formatMinute, formatStamp } from "../units";

type Window = Dashboard["window"];

const GAPS_S = [60, 300, 600, 900, 1800, 3600, 7200, 14_400, 21_600, 43_200, 86_400, 172_800];
const KST_S = 9 * 3600;
const EDGE = 0.035; // 이보다 끝에 붙은 글자는 잘린다

/** 시각이 딱 떨어지는 곳에 눈금을 둔다. 하루가 넘으면 날짜를 쓴다. */
export function timeTicks({ start, end, step, points }: Window, count: number): { at: number; label: string }[] {
  const width = end - start;
  const gap = GAPS_S.find((g) => width / g <= count) ?? GAPS_S[GAPS_S.length - 1];
  const found = [];
  for (let t = Math.ceil((start + KST_S) / gap) * gap - KST_S; t < end; t += gap) {
    const at = (t - start) / step;
    const share = at / points;
    if (share < EDGE || share > 1 - EDGE) continue;
    const midnight = (t + KST_S) % 86_400 === 0;
    found.push({ at, label: midnight && width > 43_200 ? formatDate(t) : formatMinute(t) });
  }
  return found;
}

/** 고른 점의 때. 점 하나가 10초면 초까지 쓴다. */
export function slotLabel({ start, step }: Window, at: number): string {
  const from = start + at * step;
  if (step < 60) return formatClock(from);
  const text = formatStamp(from);
  return step === 60 ? text : `${text}~${formatMinute(from + step)}`;
}
