import type { NoticeSummary } from "@/shared/api/types";
import {
  dayDiff,
  deadlineStatus,
  dueLabel,
  dueText,
  formatCompactDue,
  formatDue,
  formatDueTime,
  formatPosted,
  formatShortDate,
  isBeforeStart,
  meaningfulStartTime,
  nowInSeoul,
  todayInSeoul,
} from "@/shared/lib/format";

/** 원문에서 확인한 자격이 아니라 분석기가 기본으로 채우거나 책임을 미루는 문구. 화면에 내지 않는다. */
const UNVERIFIED_ELIGIBILITY = new Set([
  "광운대 재학생",
  "광운대학교 재학생",
  "재학생",
  "1~4학년",
  "전 학년",
  "전학년",
]);
const DEFENSIVE_ELIGIBILITY =
  /^(원문|공지|본문).*(확인|참고|참조)|^(미상|없음|확인\s*필요|해당\s*없음)[.。]?$/;

/** 카드의 칸. 칸 하나에는 한 종류의 값만 들어가고, 값을 모르면 비운다. */
export interface NoticeFacts {
  /** 마감이 여러 개일 때 무슨 마감인지. "창업휴학" */
  dueName: string;
  /** 마감 칸. "~12.27 (일) 15:00", 기간이면 "1.18 ~ 1.22 (금)". 여러 개면 "~1.22" */
  due: string;
  /** 마감이 여러 개일 때 나머지 수. "외 3개" */
  dueMore: string;
  /** 카드의 금액 칸. 받은 글자 그대로다. 만원으로 떨어지는 100만원 이상만 `280만원`으로 줄인다 */
  amountText: string;
  /** 상세에서 크게 쓰는 금액. 글자는 그대로 두고 굵기만 나눈다. "30만원" */
  amount: string;
  /** 상세에서 금액 앞에 작게 쓰는 앞말. "학기별", "총상금", "최대" */
  amountPrefix: string;
}

/**
 * 좁은 카드에서는 "2,800,000원"을 "280만원"으로 줄인다. 상세에는 받은 그대로 둔다.
 * 100만원부터, 만원으로 나누어떨어질 때만 줄인다. `52,500원`이 `5만원`이 되면 틀린 금액이다.
 */
export function compactWon(amount: string): string {
  return amount.replace(/(\d[\d,]{5,})\s*원/g, (whole, digits: string) => {
    const won = Number(digits.replace(/,/g, ""));
    if (!Number.isFinite(won) || won < 1_000_000 || won % 10_000 !== 0) return whole;
    return `${(won / 10_000).toLocaleString("ko-KR")}만원`;
  });
}

/** 금액 문자열("150만원", "500,000원")을 숫자 부분과 작은 단위("만원", "원")로 나눈다. 굵기만 나누고 글자는 바꾸지 않는다. */
export function splitAmountUnit(raw: string, exact = false): { num: string; unit: string } {
  const amount = exact ? raw : compactWon(raw);
  const m = amount.trim().match(/^([0-9,~.\s]+?)(\s*)(만원|만\s*원|천원|억원|원)(.*)$/);
  if (!m) return { num: amount, unit: "" };
  return { num: m[1].trim(), unit: `${m[3]}${m[4]}` };
}

const BRACKETS = /[()（）[\]{}「」『』<>]/;

/**
 * 금액 앞의 말과 금액을 나눈다. 상세에서 굵기를 다르게 할 때만 쓴다.
 * 괄호가 앞말에 걸리면 나누지 않는다. `유니폼(30만원 상당)`을 나누면 괄호가 벌어진다.
 */
export function splitAmountPrefix(raw: string): { prefix: string; amount: string } {
  const text = raw.trim();
  const m = text.match(/^(\D*?)\s*(\d.*)$/);
  if (!m || BRACKETS.test(m[1])) return { prefix: "", amount: text };
  return { prefix: m[1].trim(), amount: m[2] };
}

export function verifiedEligibility(text: string): string {
  return text
    .split(/·|,(?=\s)(?![^(]*\))/) // 괄호 안의 쉼표에서는 나누지 않는다
    .map((t) => t.trim())
    .filter((t) => t && !UNVERIFIED_ELIGIBILITY.has(t) && !DEFENSIVE_ELIGIBILITY.test(t))
    .join(", ");
}

const HEAD_TAG = /^\[(일반|공지|안내|입학|졸업|학사|취업|기타)\]\s*/;
const DAY = String.raw`\d{1,2}\s*[./]\s*\d{1,2}\.?(?:\s*\([월화수목금토일]\))?`;
// `(12.14~12.28)`, `(12/14 ~ 28)`. 날짜만 든 괄호다. `(1월)`, `(2027년 1월)`은 이름의 일부라 둔다
const END_PERIOD = new RegExp(
  String.raw`\s*\(\s*${DAY}\s*[~∼-]\s*(?:${DAY}|\d{1,2}\.?(?:\s*\([월화수목금토일]\))?)\s*(?:까지|마감)?\s*\)\s*$`,
);

/**
 * 카드 제목. 올린 곳과 마감은 따로 보여 주므로 제목 앞의 [부서 이름]/[일반]/[입학] 같은 말머리를 뺀다.
 * 대표 마감이 있으면 끝의 날짜 괄호 (~12/27), (12.14~12.28)도 뺀다. 날짜가 아래 줄에 있다.
 */
export function cardTitle(notice: NoticeSummary): string {
  const hasDeadline = notice.analysis_source !== "pending" && Boolean(notice.primary_deadline);
  const withoutDue = hasDeadline
    ? notice.title.replace(/\s*\(~(?:[^()]|\([^()]*\))*\)\s*$/, "").replace(END_PERIOD, "") || notice.title
    : notice.title;
  const title = withoutDue.replace(HEAD_TAG, "") || withoutDue;
  const match = title.match(/^\[([^\]]+)\]\s*(.+)$/);
  if (!match) return title;
  const tag = match[1].replace(/\s/g, "");
  const department = notice.department.replace(/\s/g, "");
  return tag && department && (department.includes(tag) || tag.includes(department)) ? match[2] : title;
}

/** 신청 방법. "3. 접수방법 :" 같은 앞말을 빼고, 제목만 있거나 원문 확인 문구면 비운다. */
export function applyMethod(text: string): string {
  const body = text
    .replace(/\s*\(원문 확인\)\s*$/, "")
    .replace(/^[\s\d.)○●▶■□*-]*(신청|접수|지원|제출)\s*방법\s*/, "")
    .replace(/^[:：]\s*/, "")
    .trim();
  return /^(및|과|와|\/|안내|$)/.test(body) || DEFENSIVE_ELIGIBILITY.test(body) ? "" : body;
}

/** 마감 이름. 원문마다 다른 "신청", "접수", "지원", "신청마감"을 한 가지로 맞춘다. */
/** 마감 이름의 가운뎃점은 보일 때만 바꾼다. 찜은 원래 이름으로 저장하고 견준다. */
export function plainName(label: string): string {
  return label.replace(/\s*·\s*/g, ", ").trim();
}

export function deadlineName(label: string): string {
  const compact = label.replace(/\s/g, "");
  return !compact || /^(신청|접수|지원|모집|제출)(마감|기간)?$/.test(compact) ? "신청 마감" : plainName(label);
}

export function noticeFacts(notice: NoticeSummary, now = nowInSeoul()): NoticeFacts {
  if (notice.analysis_source === "pending") {
    return {
      dueName: "",
      due: "",
      dueMore: "",
      amountText: "",
      amount: "",
      amountPrefix: "",
    };
  }
  const deadline = notice.primary_deadline;
  const more = Math.max(0, notice.open_deadline_count - 1);
  const multi = more > 0 || notice.deadline_count > 1;
  const name = deadline && multi ? deadlineName(deadline.label) : "";
  const isEvent = deadline ? !deadline.is_actionable : false;
  const raw = notice.benefit_text.trim();
  // 학사 공지의 금액은 카드에 쓰지 않는다. 숫자도 `전액`도 없는 말은 금액이 아니다
  const isWhole = raw.includes("+") || /전액|면제|무료|무상/.test(raw);
  const shown = notice.purpose !== "academic" && (isWhole || /\d/.test(raw)) ? raw : "";
  // `등록금 전액 + 학기별 250만원`은 앞말이 곧 혜택이라 나누지 않는다
  const { prefix, amount } = isWhole ? { prefix: "", amount: shown } : splitAmountPrefix(shown);
  return {
    dueName: name === "신청 마감" || name.length > 7 ? "" : name,
    // 열리기 전에는 여는 때를 앞세우고, 열린 신청 마감은 끝나는 때만 보인다. 행사는 늘 처음과 끝을 쓴다
    due: !deadline
      ? ""
      : multi
        ? formatCompactDue(deadline.starts_at, deadline.ends_at, { event: isEvent, now })
        : isEvent
          ? formatDue(deadline.starts_at, deadline.ends_at, { event: true, now })
          : dueText(deadline.starts_at, deadline.ends_at, now),
    dueMore: more > 0 ? `외 ${more}개` : "",
    amountText: compactWon(shown),
    amount,
    amountPrefix: prefix,
  };
}

/** 카드의 남은 날. 끝나는 때와 지금 시각으로 화면이 센다. 서버의 `dday`는 줄을 세울 때만 쓴다. */
export interface NoticeDue {
  /** `오늘 14:00`, `내일`, `D-5`, `마감`. 보일 것이 없으면 빈 글자 */
  text: string;
  /** 사흘 안의 마감 */
  urgent: boolean;
  /** 남은 날 수. 마감이 없거나 지났으면 null */
  days: number | null;
  closed: boolean;
}

const NO_DUE: NoticeDue = { text: "", urgent: false, days: null, closed: false };

export function noticeDue(notice: NoticeSummary, now = nowInSeoul()): NoticeDue {
  if (!hasNoticeDeadline(notice)) return NO_DUE;
  const endsAt = notice.primary_deadline?.ends_at ?? "";
  if (notice.is_closed) return { text: "마감", urgent: false, days: null, closed: true };
  if (!endsAt) return NO_DUE;
  const { dday, isClosed } = deadlineStatus(endsAt, now);
  if (isClosed) {
    // 다음 마감은 서버가 고른다. 새 목록을 받을 때까지 지난 마감을 남은 날로 보이지 않는다
    if (notice.open_deadline_count > 1) return NO_DUE;
    return { text: "마감", urgent: false, days: null, closed: true };
  }
  return { text: dueLabel(endsAt, now), urgent: dday <= 3, days: dday, closed: false };
}

/** 날짜 묶음 안의 카드 마감 정보. 묶음 제목과 겹치는 날짜는 빼고 시각·마감 이름·외 n개만 남긴다. */
export interface GroupedDueFacts {
  /** 마감 이름. 예: "졸업연기 취소" */
  dueName: string;
  /** 신청 시작일이 아직 안 왔을 때만. 예: "1.18부터", "1.18 10:00부터" */
  dueStart: string;
  /** 하루짜리 창이면 "10:00~15:00", 아니면 구체적 마감 시각 "14:00까지" */
  dueTime: string;
  /** 남은 다른 마감 개수. 예: "외 1개" */
  dueMore: string;
}

const GENERIC_DUE_NAMES = new Set(["신청 마감", "원문 확인", "마감"]);

export function groupedDueFacts(notice: NoticeSummary): GroupedDueFacts {
  if (notice.analysis_source === "pending" || !notice.primary_deadline) {
    return { dueName: "", dueStart: "", dueTime: "", dueMore: "" };
  }
  const deadline = notice.primary_deadline;
  const dueTime = formatDueTime(deadline.starts_at, deadline.ends_at, {
    suffix: "까지",
    event: !deadline.is_actionable,
  });
  let dueStart = "";
  if (
    deadline.starts_at &&
    deadline.starts_at.slice(0, 10) !== deadline.ends_at.slice(0, 10) &&
    isBeforeStart(deadline.starts_at)
  ) {
    const startTime = meaningfulStartTime(deadline.starts_at);
    dueStart = startTime
      ? `${formatShortDate(deadline.starts_at)} ${startTime}부터`
      : `${formatShortDate(deadline.starts_at)}부터`;
  }
  const more = Math.max(0, notice.open_deadline_count - 1);
  const dueMore = more > 0 ? `외 ${more}개` : "";
  const normalizedName = deadlineName(deadline.label.trim());
  const customName = normalizedName && !GENERIC_DUE_NAMES.has(normalizedName) ? normalizedName : "";
  // 다른 단서(마감 이름·시작일·시각) 없이 "외 n개"만 남으면 분류 배지 옆에서 문맥이 흐려지므로 "신청 마감"을 붙인다.
  const dueName = customName || (dueMore && !dueStart && !dueTime ? "신청 마감" : "");
  return { dueName, dueStart, dueTime, dueMore };
}

/** 마감이 없는 공지의 배지 자리에 쓸 올린 날: 오늘 올라옴, 어제 올라옴, 2일 전(7일까지), 그 뒤는 yy.mm.dd */
export function formatRelativePosted(postedAt: string, today = todayInSeoul()): string {
  if (!postedAt) return "";
  const day = postedAt.slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return formatPosted(postedAt);
  const diff = dayDiff(day, today);
  if (diff === 0) return "오늘 올라옴";
  if (diff === 1) return "어제 올라옴";
  if (diff >= 2 && diff <= 7) return `${diff}일 전`;
  return formatPosted(postedAt);
}

/** 이 공지의 마감 하나가 지났는지. 날짜가 남았어도 원문이 끝났다고 한 공지는 서버가 닫는다. */
export function statusIn(
  notice: Pick<NoticeSummary, "is_closed"> | null | undefined,
  endsAt: string,
): { dday: number; isClosed: boolean } {
  const status = deadlineStatus(endsAt);
  return notice?.is_closed ? { ...status, isClosed: true } : status;
}

/**
 * 공지에 실제 마감일이 있는지 판별한다.
 * 분석 전(pending)이 아니면서 dday가 있거나 primary_deadline이 있을 때만 true다.
 * 마감일이 없는 오래된 글은 is_closed가 true여도 '마감'이 아니라 분류로 표시한다.
 */
export function hasNoticeDeadline(notice: NoticeSummary): boolean {
  if (notice.analysis_source === "pending") return false;
  return notice.dday !== null || Boolean(notice.primary_deadline);
}
