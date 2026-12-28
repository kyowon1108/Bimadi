import { hasOpenDeadline } from "@/features/notices/groupNotices";
import type { NoticeSummary } from "@/shared/api/types";
import { dayDiff, todayInSeoul } from "@/shared/lib/format";

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"] as const;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export type NoticeDateGroupKind = "dated" | "pending" | "undated" | "closed";

export interface NoticeDateGroup {
  key: string;
  label: string;
  total: number;
  kind: NoticeDateGroupKind;
  /** 날짜 묶음의 남은 일수(한국 시간 기준). 마감 확인 중, 마감 없음, 마감 지남이면 null */
  dday: number | null;
  items: NoticeSummary[];
}

interface GroupMeta {
  key: string;
  label: string;
  kind: NoticeDateGroupKind;
  dday: number | null;
}

export function isPendingNotice(notice: NoticeSummary): boolean {
  return notice.analysis_source === "pending";
}

export function noticeDeadlineDateYmd(notice: NoticeSummary): string {
  const dateYmd = notice.primary_deadline?.ends_at.slice(0, 10) ?? "";
  return ISO_DATE_RE.test(dateYmd) ? dateYmd : "";
}

/**
 * 한국 날짜(today) 기준으로 이미 마감된 공지인지 판별한다.
 * 자정을 넘겨 서버 응답의 is_closed가 아직 false여도, 남은 마감이 하나뿐이고 마감 날짜가 어제 이전이면 마감 지남으로 본다.
 */
export function isClosedOnDate(notice: NoticeSummary, today?: string): boolean {
  if (notice.is_closed) return true;
  if (!today || isPendingNotice(notice) || !notice.primary_deadline) return false;
  if (notice.open_deadline_count > 1) return false;
  const dateYmd = noticeDeadlineDateYmd(notice);
  return Boolean(dateYmd) && dateYmd < today;
}

/** 날짜가 확정된 열린 마감 공지인지 판별한다. orderListNotices와 같은 기준을 공유한다. */
export function isDatedOpenNotice(notice: NoticeSummary, today?: string): boolean {
  if (isClosedOnDate(notice, today)) return false;
  return hasOpenDeadline(notice) && Boolean(noticeDeadlineDateYmd(notice));
}

function formatDateGroupLabel(dateYmd: string, dday: number): string {
  if (dday === 0) return "오늘";
  if (dday === 1) return "내일";
  const [y, m, d] = dateYmd.split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  return `${m}.${d} (${weekday})`;
}

function classifyNoticeGroup(notice: NoticeSummary, today: string): GroupMeta {
  if (isClosedOnDate(notice, today)) {
    return { key: "closed", label: "마감 지남", kind: "closed", dday: null };
  }
  if (isPendingNotice(notice)) {
    return { key: "pending", label: "마감 확인 중", kind: "pending", dday: null };
  }
  const dateYmd = noticeDeadlineDateYmd(notice);
  if (!hasOpenDeadline(notice) || !dateYmd) {
    return { key: "undated", label: "마감 없음", kind: "undated", dday: null };
  }
  // 자정이 지나도 옛 dday에 머물지 않도록 마감 날짜와 현재 한국 날짜로 직접 계산한다.
  const dday = dayDiff(today, dateYmd);
  return {
    key: `date-${dateYmd}`,
    label: formatDateGroupLabel(dateYmd, dday),
    kind: "dated",
    dday,
  };
}

/**
 * 전체 공지를 마감 날짜별로 묶는다.
 * 순서는 날짜별 열린 마감 → 마감 확인 중(pending) → 마감 없음 → 마감 지남이다.
 * 개수는 현재 쪽(20개)이 아니라 전체 목록(allItems) 기준으로 센다.
 * 묶음이 다음 쪽으로 이어지면 다음 쪽 맨 위에도 같은 제목과 전체 개수를 붙인다.
 */
export function groupListNoticesByDate(
  allItems: NoticeSummary[],
  pageItems: NoticeSummary[],
  today = todayInSeoul(),
): NoticeDateGroup[] {
  const totals = new Map<string, number>();
  for (const item of allItems) {
    const { key } = classifyNoticeGroup(item, today);
    totals.set(key, (totals.get(key) ?? 0) + 1);
  }

  const groups: NoticeDateGroup[] = [];
  for (const item of pageItems) {
    const meta = classifyNoticeGroup(item, today);
    const prev = groups[groups.length - 1];
    if (prev && prev.key === meta.key) {
      prev.items.push(item);
    } else {
      groups.push({
        ...meta,
        total: totals.get(meta.key) ?? 1,
        items: [item],
      });
    }
  }
  return groups;
}
