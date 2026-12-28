import { deadlineName } from "@/features/notices/noticeFacts";
import { hasRegistered, registeredOf } from "@/features/notices/savedRecord";
import { doneDay } from "@/features/term/termText";
import type { BookmarkRecord, NoticeSummary } from "@/shared/api/types";
import {
  deadlineStatus,
  dueLabel,
  isUrgent,
  nowInSeoul,
} from "@/shared/lib/format";

export type SavedTab = "open" | "past";

export interface RegisteredRowStatus {
  text: string;
  urgent: boolean;
  done: boolean;
}

export function parseSavedTab(raw: string | null): SavedTab {
  return raw === "past" ? "past" : "open";
}

function nextRegisteredEndsAt(item: BookmarkRecord, now = nowInSeoul()): string {
  if (!hasRegistered(item)) return "";
  const deadlines = registeredOf(item);
  const uncompleted = deadlines.filter((d) => !d.done_at);
  const nextOpen = !item.notice.is_closed
    ? uncompleted.find((d) => !deadlineStatus(d.ends_at, now).isClosed)
    : undefined;
  return nextOpen?.ends_at ?? uncompleted.at(-1)?.ends_at ?? deadlines.at(-1)?.ends_at ?? "";
}

function effectiveEndsAt(item: BookmarkRecord, now = nowInSeoul()): string {
  return (
    nextRegisteredEndsAt(item, now) ||
    item.selected_ends_at ||
    item.notice.primary_deadline?.ends_at ||
    ""
  );
}

function normalizedDeadlineKey(raw: string): string {
  if (!raw) return "";
  return raw.length === 10 ? `${raw}T23:59` : raw.slice(0, 16);
}

function compareOpen(a: BookmarkRecord, b: BookmarkRecord, now = nowInSeoul()): number {
  const ea = normalizedDeadlineKey(effectiveEndsAt(a, now));
  const eb = normalizedDeadlineKey(effectiveEndsAt(b, now));
  if (ea !== eb) {
    if (!ea) return 1;
    if (!eb) return -1;
    return ea.localeCompare(eb);
  }
  return (
    b.notice.posted_at.localeCompare(a.notice.posted_at) ||
    a.notice_id.localeCompare(b.notice_id)
  );
}

function comparePostedDesc(a: BookmarkRecord, b: BookmarkRecord): number {
  return (
    b.notice.posted_at.localeCompare(a.notice.posted_at) ||
    a.notice_id.localeCompare(b.notice_id)
  );
}

function comparePast(a: BookmarkRecord, b: BookmarkRecord, now = nowInSeoul()): number {
  const ea = normalizedDeadlineKey(effectiveEndsAt(a, now));
  const eb = normalizedDeadlineKey(effectiveEndsAt(b, now));
  if (ea !== eb) {
    if (!ea) return 1;
    if (!eb) return -1;
    return eb.localeCompare(ea);
  }
  return comparePostedDesc(a, b);
}

/**
 * 찜한 공지를 `진행 중`(`!notice.is_closed`)과 `지난 공지`(`notice.is_closed`) 둘로 나눈다.
 */
export function splitSavedNotices(
  items: readonly BookmarkRecord[],
  now = nowInSeoul(),
): { active: BookmarkRecord[]; past: BookmarkRecord[] } {
  const active: BookmarkRecord[] = [];
  const past: BookmarkRecord[] = [];
  for (const item of items) {
    if (item.notice.is_closed) past.push(item);
    else active.push(item);
  }
  active.sort((a, b) => compareOpen(a, b, now));
  past.sort((a, b) => comparePast(a, b, now));
  return { active, past };
}

/**
 * 등록한 줄의 상태 글자.
 * - 아직 끝내지 않고 남은 등록 마감이 있으면 다음 마감의 남은 날(`D-5`, `오늘 18:00`)을 준다.
 * - 등록한 마감을 모두 끝냈으면 마지막 완료 날로 `12.28 완료`를 준다.
 * - 끝내지 못한 채 모두 지났으면 `마감`을 준다.
 */
export function registeredRowStatus(
  item: BookmarkRecord,
  now = nowInSeoul(),
): RegisteredRowStatus | null {
  if (!hasRegistered(item)) return null;
  const deadlines = registeredOf(item);
  const uncompleted = deadlines.filter((d) => !d.done_at);
  const nextOpen = !item.notice.is_closed
    ? uncompleted.find((d) => !deadlineStatus(d.ends_at, now).isClosed)
    : undefined;

  if (nextOpen) {
    const { dday, isClosed } = deadlineStatus(nextOpen.ends_at, now);
    return {
      text: dueLabel(nextOpen.ends_at, now),
      urgent: isUrgent(dday, isClosed),
      done: false,
    };
  }

  const doneTimestamps = deadlines
    .map((d) => d.done_at || "")
    .filter(Boolean)
    .sort();
  const latestDone =
    doneTimestamps.at(-1) || (uncompleted.length === 0 ? item.applied_at : "");
  if (latestDone) {
    const day = doneDay(latestDone);
    return {
      text: day ? `${day} 완료` : "완료",
      urgent: false,
      done: true,
    };
  }

  return { text: "마감", urgent: false, done: false };
}

/** 찜할 때 고른 마감이 있으면 카드의 마감·D-day에도 그대로 반영한다. */
export function savedNoticeForCard(item: BookmarkRecord): NoticeSummary {
  const base = item.notice;
  if (!item.selected_ends_at) {
    return base.bookmarked ? base : { ...base, bookmarked: true };
  }
  const { dday, isClosed } = deadlineStatus(item.selected_ends_at);
  const currentPrimary = base.primary_deadline;
  const sameEnds = currentPrimary?.ends_at === item.selected_ends_at;
  return {
    ...base,
    bookmarked: true,
    dday,
    is_closed: base.is_closed || isClosed,
    primary_deadline: sameEnds
      ? currentPrimary
      : {
          label:
            specificDeadlineLabel(item.selected_deadline_label) ||
            currentPrimary?.label ||
            "신청 마감",
          kind: currentPrimary?.kind ?? "apply",
          kind_label: currentPrimary?.kind_label ?? "신청",
          is_actionable: true,
          starts_at: item.selected_starts_at || null,
          ends_at: item.selected_ends_at,
          is_dept_priority: false,
          evidence_quote: "",
          from_image: false,
        },
  };
}

function specificDeadlineLabel(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "원문 확인") return "";
  const normalized = deadlineName(trimmed);
  return normalized === "신청 마감" ? "" : normalized;
}
