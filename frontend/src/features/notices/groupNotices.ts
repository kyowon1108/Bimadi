import type { NoticeSummary } from "@/shared/api/types";

/** 시각이 없는 마감은 그날 23:59로 본다. */
function deadlineKey(notice: NoticeSummary): string {
  const raw = notice.primary_deadline?.ends_at ?? "";
  return raw.length === 10 ? `${raw}T23:59` : raw;
}

/** 분석 전(pending)이거나 마감이 없는 공지는 카드로 띄우지 않고 줄로 보여 준다. */
export function hasOpenDeadline(notice: NoticeSummary): boolean {
  return notice.analysis_source !== "pending" && Boolean(notice.primary_deadline) && !notice.is_closed;
}

export function byDeadline(a: NoticeSummary, b: NoticeSummary): number {
  return deadlineKey(a).localeCompare(deadlineKey(b)) || b.posted_at.localeCompare(a.posted_at);
}

export function byPosted(a: NoticeSummary, b: NoticeSummary): number {
  return b.posted_at.localeCompare(a.posted_at);
}

const BOARD_PREFIX_TAG_RE =
  /^(?:일반|공지|안내|홍보|장학|학사|취업|국제|행사|특강|비교과|교내|교외|필독|중요|긴급|알림|모집)$|(?:팀|처|원|센터|사업단|본부|위원회|학과|학부|전공|대학)$/;
/** 글의 갈래만 말하는 말머리. 어느 기관의 글인지는 말하지 않는다. */
const KIND_TAG_RE =
  /^(?:일반|공지|안내|홍보|장학|학사|취업|국제|행사|특강|비교과|교내|교외|필독|중요|긴급|알림|모집)$|(?:팀|처|사업단)$/;
const PAREN_DEADLINE_RE = /\(\s*(?:[~∼～]?\s*\d{1,2}\s*[./월]\s*\d{1,2}[^)]*|마감[^)]*)\)/g;
const DAY_RE = /(\d{1,2})\s*[./월]\s*(\d{1,2})/g;

/**
 * 여러 학과가 옮겨 실은 같은 글을 알아보는 이름.
 * 앞의 교내 부서/분류 말머리와 마감 날짜 괄호, 끝의 '모집/안내/공고'만 떼어내고
 * 외부 회사·재단 대괄호, (1차)/(2차), (1유형)/(2유형), 연도, 복합어('장학생')는 보존한다.
 * `from`은 이름에서 떼어 낸 기관이고 `days`는 떼어 낸 날짜다.
 */
function nameOf(title: string): { key: string; from: string[]; days: string[] } {
  const from: string[] = [];
  const days: string[] = [];
  let rest = title.trim();
  while (true) {
    const match = rest.match(/^(?:\[([^\]]+)\]|【([^】]+)】)\s*/);
    if (!match) break;
    const tag = (match[1] ?? match[2] ?? "").replace(/\s+/g, "");
    if (!BOARD_PREFIX_TAG_RE.test(tag)) break;
    if (!KIND_TAG_RE.test(tag)) from.push(tag);
    rest = rest.slice(match[0].length);
  }

  const name = rest
    .replace(PAREN_DEADLINE_RE, (paren) => {
      for (const [, month, day] of paren.matchAll(DAY_RE)) days.push(`${Number(month)}-${Number(day)}`);
      return " ";
    })
    .replace(/(?:\s+(?:모집|안내|공고|참가자|참여자))+\s*$/g, "")
    .replace(/[^0-9A-Za-z가-힣ⅠⅡⅢⅣⅤ]/g, "")
    .toLowerCase();
  return { key: name.length >= 6 ? name : title.trim(), from, days };
}

type Named = Pick<NoticeSummary, "title" | "department">;

/** 상대의 제목과 올린 곳 어디에도 없는 기관의 이름을 달았는가. */
function hasOtherHost(from: string[], other: Named): boolean {
  const said = `${other.title} ${other.department}`.replace(/\s+/g, "");
  return from.some((host) => !said.includes(host));
}

/**
 * 같은 글을 다시 올린 것인가. 서버가 합치지 않은 것(두 주 넘게 지나 다시 올린 글)을 홈에서 한 번만 보인다.
 * `[도봉구청년창업센터] 설명회`와 `[구리시청년내일센터] 설명회`처럼 저마다 다른 기관을 달았거나,
 * `강연 (11/26)`과 `강연 (12/3)`처럼 저마다 다른 날을 달았으면 다른 글이다.
 */
export function isSameNotice(a: Named, b: Named): boolean {
  const [one, other] = [nameOf(a.title), nameOf(b.title)];
  if (one.key !== other.key || (hasOtherHost(one.from, b) && hasOtherHost(other.from, a))) return false;
  return !one.days.length || !other.days.length || one.days.some((day) => other.days.includes(day));
}

export function hasExplicitPosterFlag(notice: NoticeSummary): boolean | undefined {
  const flag = (notice as NoticeSummary & { is_poster?: boolean }).is_poster;
  return typeof flag === "boolean" ? flag : undefined;
}
