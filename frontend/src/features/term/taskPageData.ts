import { hasSeparateApplyUrl } from "@/features/notices/detail/detailHelpers";
import { applyMethod, plainName } from "@/features/notices/noticeFacts";
import { findRecord } from "@/features/notices/savedRecord";
import type {
  BookmarkRecord, DeadlineItem, NoticeDetail, NoticeDetailSlot,
  NoticeDetailSlotItem, NoticeDetailSlotKey, TermStep, TermTask,
} from "@/shared/api/types";
import { deadlineStatus, formatDue, nowInSeoul } from "@/shared/lib/format";
import {
  canCheckStep, currentStep, isLoose,
  type StepDoorAction, stepActionDoor, taskGuideLink,
} from "./termText";

export const PAPER_VISIBLE_COUNT = 4;
export const WHERE_MAX_COUNT = 2;
export const LATER_DATES_MAX_COUNT = 3;

const DEFENSIVE_SLOT_ITEM = /^(?:없음|해당\s*없음|원문\s*확인|본문\s*참조|미상)[.。]?$/;

export interface TaskSlotLine {
  key: string;
  programLabel: string;
  text: string;
}

export interface TaskLaterScheduleRow {
  key: string;
  date: string;
  name: string;
}

export type TaskNoticeSection =
  | { kind: "method"; title: "신청 방법"; numbered: boolean; lines: string[] }
  | { kind: "paper"; title: "제출 서류"; visible: TaskSlotLine[]; hidden: TaskSlotLine[]; moreCount: number }
  | { kind: "where"; title: "접수처"; items: TaskSlotLine[] }
  | { kind: "later"; title: "이후 일정"; rows: TaskLaterScheduleRow[] };

export interface TaskPageModel {
  step: TermStep | null;
  loose: boolean;
  /** 지금 단계에 붙어 있어 상세 정보를 읽어 올 공지 id. 없으면 빈 글자 */
  factsNoticeId: string;
  /** 하단 `공지 보기 ›`가 열 공지 id */
  linkNoticeId: string;
  door: StepDoorAction | null;
  /** 완료를 켜고 끌 수 있는 단계들(아직 안 열린 단계는 빠진다) */
  checkableSteps: TermStep[];
  /** 공지 상세에서 뽑은 6~9번 칸. 값이 있는 칸만 들어간다 */
  sections: TaskNoticeSection[];
  showNoticeRow: boolean;
  savedNoticeId: string;
  canEditSaved: boolean;
  guide: { label: string; href: string } | null;
  needsAnnouncementAlert: boolean;
}

/** `등록한 마감 수정`으로 열 공지. 찜한 공지가 여럿이면 지금 단계의 것이다. */
export function savedNoticeOf(task: TermTask, bookmarks?: readonly BookmarkRecord[]): string {
  const step = currentStep(task);
  const byEnded = step?.ended_at
    ? task.saved_ids.find((id) =>
        findRecord(bookmarks, id)?.deadlines?.some((d) => d.ends_at === step.ended_at),
      )
    : undefined;
  const now = [step?.when?.notice_id, step?.news?.id, byEnded, task.notice?.id].find(
    (id) => id && task.saved_ids.includes(id),
  );
  return now ?? task.saved_ids[0] ?? "";
}

/** 지금 단계에 붙어 있어 6~9번 자료를 읽을 공지 id. 다음 공지를 기다리는 단계(`waits`)는 비운다. */
export function taskFactsNoticeId(task: TermTask): string {
  if (task.kind === "coming") return "";
  if (task.kind === "notice") return task.notice?.id || task.saved_ids[0] || "";
  const step = currentStep(task);
  if (step?.waits) return "";
  return (
    step?.news?.id ||
    step?.when?.notice_id ||
    task.notice?.id ||
    (task.bell?.kind === "save" ? task.bell.notice.id : "") ||
    ""
  );
}

function hasMultiplePrograms(detail: NoticeDetail): boolean {
  const named = (detail.eligibility?.programs ?? []).filter((p) => p.name.trim());
  if (named.length > 1) return true;
  const slotPrograms = new Set<string>();
  for (const slot of detail.eligibility?.details ?? []) {
    for (const item of slot.items ?? []) {
      const name = (item.program ?? "").trim();
      if (name) slotPrograms.add(name);
    }
  }
  return slotPrograms.size > 1 || (named.length === 0 && slotPrograms.size === 1);
}

function collectSlotLines(
  details: readonly NoticeDetailSlot[] | undefined,
  slotKey: NoticeDetailSlotKey,
  showProgram: boolean,
): TaskSlotLine[] {
  if (!details || details.length === 0) return [];
  const raw: NoticeDetailSlotItem[] = [];
  for (const entry of details) {
    if (entry.slot === slotKey && Array.isArray(entry.items)) raw.push(...entry.items);
  }
  if (raw.length === 0) return [];

  const byText = new Map<string, { hasCommon: boolean; programs: string[] }>();
  for (const item of raw) {
    const text = (item.text ?? "").trim();
    if (!text || DEFENSIVE_SLOT_ITEM.test(text)) continue;
    const program = (item.program ?? "").trim();
    let found = byText.get(text);
    if (!found) {
      found = { hasCommon: false, programs: [] };
      byText.set(text, found);
    }
    if (!program) found.hasCommon = true;
    else if (!found.programs.includes(program)) found.programs.push(program);
  }

  return [...byText.entries()].map(([text, entry]) => {
    const programLabel = showProgram && !entry.hasCommon ? entry.programs.join(", ") : "";
    return { key: programLabel ? `${text}::${programLabel}` : text, programLabel, text };
  });
}

function sortKeyOfDeadline(item: DeadlineItem): string {
  const base = (item.starts_at || item.ends_at).trim();
  return base.length === 10 ? `${base}T23:59` : base;
}

function extractMethodSection(rawApplyMethod: string): TaskNoticeSection | null {
  const cleaned = applyMethod(rawApplyMethod);
  if (!cleaned) return null;
  if (!cleaned.includes("→")) {
    return { kind: "method", title: "신청 방법", numbered: false, lines: [cleaned] };
  }
  const parts = cleaned
    .split(/\s*→\s*/)
    .map((part) => part.replace(/^\d+[.)]\s*/, "").trim())
    .filter(Boolean);
  return parts.length > 0
    ? { kind: "method", title: "신청 방법", numbered: parts.length >= 2, lines: parts }
    : null;
}

function extractLaterSection(detail: NoticeDetail, now: string): TaskNoticeSection | null {
  if (detail.is_closed) return null;
  const upcoming = (detail.deadlines ?? [])
    .filter((d) => !d.is_actionable && Boolean(d.ends_at) && !deadlineStatus(d.ends_at, now).isClosed)
    .sort((a, b) => sortKeyOfDeadline(a).localeCompare(sortKeyOfDeadline(b)) || a.ends_at.localeCompare(b.ends_at))
    .slice(0, LATER_DATES_MAX_COUNT);
  if (upcoming.length === 0) return null;

  return {
    kind: "later",
    title: "이후 일정",
    rows: upcoming.map((item, idx) => ({
      key: `${item.label}-${item.ends_at}-${idx}`,
      date: formatDue(item.starts_at, item.ends_at, { event: true, showStartTime: true, now }),
      name: plainName(item.label || item.kind_label).replace(/~/g, "–"),
    })),
  };
}

/** 공지 상세 응답에서 할 일 화면의 6~9번 칸(`신청 방법`, `제출 서류`, `접수처`, `이후 일정`)을 뽑는다. */
export function extractTaskNoticeSections(
  detail: NoticeDetail | null | undefined,
  now = nowInSeoul(),
): TaskNoticeSection[] {
  if (!detail || detail.analysis_source === "pending") return [];

  const sections: TaskNoticeSection[] = [];
  const method = extractMethodSection(detail.apply_method ?? "");
  if (method) sections.push(method);

  const multiProgram = hasMultiplePrograms(detail);
  const papers = collectSlotLines(detail.eligibility?.details, "paper", multiProgram);
  if (papers.length > 0) {
    const visible = papers.slice(0, PAPER_VISIBLE_COUNT);
    const hidden = papers.slice(PAPER_VISIBLE_COUNT);
    sections.push({ kind: "paper", title: "제출 서류", visible, hidden, moreCount: hidden.length });
  }

  const wheres = collectSlotLines(detail.eligibility?.details, "where", multiProgram).slice(0, WHERE_MAX_COUNT);
  if (wheres.length > 0) sections.push({ kind: "where", title: "접수처", items: wheres });

  const later = extractLaterSection(detail, now);
  if (later) sections.push(later);
  return sections;
}

/** 공지 상세를 아직 받는 중이거나 실패해도 1~5번과 10번은 그대로 동작하는 상세 화면 모델을 만든다. */
export function buildTaskPageModel({
  task,
  detail,
  bookmarks,
  now = nowInSeoul(),
}: {
  task: TermTask;
  detail?: NoticeDetail | null;
  bookmarks?: readonly BookmarkRecord[];
  now?: string;
}): TaskPageModel {
  const step = currentStep(task);
  const loose = isLoose(task);
  const fallbackNotice = task.notice ?? (task.bell?.kind === "save" ? task.bell.notice : null);
  const factsNoticeId = taskFactsNoticeId(task);
  const linkNoticeId = factsNoticeId || fallbackNotice?.id || "";
  const detailApplyUrl =
    detail && detail.id === factsNoticeId && hasSeparateApplyUrl(detail) ? detail.apply_url : "";
  const isFinished = task.standing === "finished";
  const doorStep = loose ? step ?? task.steps.find((s) => s.url) ?? task.steps[0] ?? null : step;
  const door = isFinished ? null : stepActionDoor(doorStep, linkNoticeId || null, detailApplyUrl);
  // 확인 필요 화면은 주 버튼 자리에 신청 완료/안 함 두 단추를 두므로 공지 보기 줄을 숨기지 않는다.
  const showsNoticeDoor = Boolean(
    door?.kind === "notice" && !(task.needs_answer && !loose && step),
  );

  const checkableSteps = loose
    ? task.steps.filter((s) => canCheckStep(task, s, now))
    : task.steps.filter(
        (s, index) =>
          Boolean(s.done_at) ||
          (index === task.current && !task.needs_answer && canCheckStep(task, s, now)),
      );
  const sections = detail && detail.id === factsNoticeId ? extractTaskNoticeSections(detail, now) : [];
  const savedNoticeId = savedNoticeOf(task, bookmarks);
  const savedSummary = findRecord(bookmarks, savedNoticeId)?.notice;
  const canEditSaved = Boolean(
    savedSummary && !savedSummary.is_closed && savedSummary.open_deadline_count > 0,
  );

  return {
    step,
    loose,
    factsNoticeId,
    linkNoticeId,
    door,
    checkableSteps,
    sections,
    showNoticeRow: Boolean(linkNoticeId && !showsNoticeDoor),
    savedNoticeId,
    canEditSaved,
    guide: taskGuideLink(task),
    // 공지가 붙은 뒤에도 실제 구독 중이면 알림을 끌 수 있게 줄을 남긴다.
    needsAnnouncementAlert:
      task.key.startsWith("tuition/pay:") &&
      task.bell?.kind !== "watch" &&
      (Boolean(task.is_followed) || !linkNoticeId),
  };
}
