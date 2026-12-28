import type { StudentProfile, UpcomingNoticeItem } from "@/shared/api/types";
import { formatShortDate } from "@/shared/lib/format";
import { compactWon } from "./noticeFacts";
import { mascot, PER_KIND, pick, type Still } from "./sources";

export interface UpcomingGroup {
  label: string;
  items: UpcomingNoticeItem[];
}

/** 화면에 표시할 시기 문자열. 서버의 when을 우선 쓰고 비어 있으면 starts_on·ends_on으로 채운다. */
export function upcomingWhenLabel(item: UpcomingNoticeItem): string {
  const raw = item.when?.trim();
  if (raw) return raw;
  const start = item.starts_on?.slice(0, 10) ?? "";
  const end = item.ends_on?.slice(0, 10) ?? "";
  if (start && end && end > start) {
    return `${formatShortDate(start)} ~ ${formatShortDate(end)}`;
  }
  if (start) return formatShortDate(start);
  return "";
}

/** 한 줄 근거. 작년 금액을 알면 금액을, 모르면 몇 해째인지 적는다. 학사일정에 확정된 날에는 근거를 붙이지 않는다. */
export function upcomingRowEvidenceLabel(item: UpcomingNoticeItem): string {
  if (item.kind !== "usual") return "";
  const benefit = upcomingBenefitLabel(item.last_benefit_text, true);
  if (benefit) return `작년 ${benefit}`;
  return item.years.length >= 2 ? `${item.years.length}년째` : "작년에 올라옴";
}

/** 작년 지원 내용. 받은 글자를 쪼개거나 고치지 않는다. 좁은 줄에서만 `2,800,000원`을 `280만원`으로 줄인다. */
export function upcomingBenefitLabel(benefitText: string, compact = false): string {
  const text = (benefitText || "").trim();
  return compact ? compactWon(text) : text;
}

const FOR_ONE_UNIT = /(?:학과|학부|대학|대학원)$/;
const FOR_FEW = /신입생|대학원생|수료증/;

/** 먼저 보일 순서. 금액이 있고 여러 해 이어진 것이 앞, 남의 학과 것이 뒤다. */
function weight(item: UpcomingNoticeItem, mine: readonly string[]): number {
  const othersOnly =
    FOR_ONE_UNIT.test(item.department) && !mine.some((name) => name && item.department.includes(name));
  return (
    (item.last_benefit_text ? 2 : 0) +
    (item.purpose === "money" ? 1 : 0) +
    Math.min(item.years.length, 5) / 10 -
    (othersOnly ? 4 : 0) -
    (FOR_FEW.test(item.name) ? 4 : 0)
  );
}

/** `1월 초순`처럼 같은 때끼리 묶는다. 묶음은 이른 때부터, 묶음 안은 먼저 볼 것부터. */
export function groupUpcomingByWhen(
  items: UpcomingNoticeItem[],
  student?: StudentProfile | null,
): UpcomingGroup[] {
  const mine = student ? [student.department, student.second_department, student.college] : [];
  const groups = new Map<string, UpcomingNoticeItem[]>();
  for (const item of [...items].sort((a, b) => a.starts_on.localeCompare(b.starts_on))) {
    const label = upcomingWhenLabel(item) || "시기 미정";
    groups.set(label, [...(groups.get(label) ?? []), item]);
  }
  return [...groups].map(([label, found]) => ({
    label,
    items: found.sort((a, b) => weight(b, mine) - weight(a, mine)),
  }));
}

function mascotKind(item: UpcomingNoticeItem): string {
  if (/교환|파견|해외|유럽|글로벌/.test(item.name)) return "global";
  if (/기숙사|생활관/.test(`${item.name} ${item.department}`)) return "life";
  if (/근로|인턴|취업/.test(item.name)) return "career";
  return item.purpose === "money" ? "money" : "experience";
}

/** 떠오르는 곳이 있는 일은 늘 그곳의 그림이다. */
const PLACES: readonly [RegExp, string][] = [
  [/기숙사|생활관/, "dorm"],
  [/교환\s*학생/, "exchange"],
  [/학위\s*수여|졸업/, "graduate"],
  [/중앙도서관|도서\s*대출/, "library"],
];

/** 번호로 그림을 고르고, 바로 앞의 같은 종류와 겹칠 때만 하나 넘긴다. */
export function upcomingMascots(items: UpcomingNoticeItem[]): Map<string, Still> {
  const last = new Map<string, number>();
  return new Map(
    items.map((item) => {
      const place = PLACES.find(([name]) => name.test(item.name))?.[1];
      if (place) return [item.id, mascot(place)];
      const kind = mascotKind(item);
      let n = pick(item.id, PER_KIND);
      if (last.get(kind) === n) n = (n + 1) % PER_KIND;
      last.set(kind, n);
      return [item.id, mascot(`${kind}-${n + 1}`)];
    }),
  );
}
