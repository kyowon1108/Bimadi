import { guideHref } from "@/features/guide/guideLinks";
import type { GuidePeriod } from "@/features/guide/types";
import { cardTitle } from "@/features/notices/noticeFacts";
import { upcomingWhenLabel } from "@/features/notices/upcoming";
import { klasMenuById } from "@/features/questions/klasMenus";
import { isHttpUrl } from "@/features/questions/questionLinks";
import type { TermStep, TermTask } from "@/shared/api/types";
import {
  dayDiff,
  deadlineStatus,
  dueLabel,
  formatDue,
  formatShortDate,
  isBeforeStart,
  isUrgent,
  meaningfulStartTime,
  nowInSeoul,
} from "@/shared/lib/format";

export interface Day {
  text: string;
  urgent: boolean;
}

export type StepDoorAction =
  | { kind: "external"; url: string; label: string }
  | { kind: "klas"; klasId: string; path: string; label: string }
  | { kind: "notice"; noticeId: string; label: string };

const plain = (text: string): Day => ({ text, urgent: false });
const said = (...words: string[]) => words.filter(Boolean).join(" ");

function leftParts(when: GuidePeriod, now: string) {
  return when.parts.filter((part) => !deadlineStatus(part.ends_at, now).isClosed);
}

/** 단과대학을 몰라 날이 갈려 있으면 하나로 줄이지 않고 남은 날들을 모두 적는다. */
export function splitDaysText(when: GuidePeriod, now = nowInSeoul()): string {
  if (when.parts.length < 2) return "";
  const left = leftParts(when, now);
  if (left.length < 2) return "";
  const days = [
    ...new Set(left.map((part) => (part.ends_at || part.starts_at).slice(0, 10)).filter(Boolean)),
  ];
  return `${days.map(formatShortDate).join(", ")} 단과대학별`;
}

/** 단과대학마다 갈린 날이면 남은 첫 날. 아니면 그 기간이다. */
export function firstPeriodOf(
  when: GuidePeriod,
  now = nowInSeoul(),
): { starts: string; ends: string } {
  const left = leftParts(when, now)[0];
  return left
    ? { starts: left.starts_at, ends: left.ends_at }
    : { starts: when.starts_at || when.starts_on, ends: when.ends_at };
}

export function hasOpened(when: GuidePeriod | null, now = nowInSeoul()): boolean {
  return when !== null && !isBeforeStart(firstPeriodOf(when, now).starts, now);
}

/** 열리기 전의 날. 하루짜리는 `2.18 10:00`, 여러 날은 `2.15~2.26`, 갈린 날은 `2.18, 2.19 단과대학별` */
export function openingText(when: GuidePeriod, now = nowInSeoul()): string {
  const split = splitDaysText(when, now);
  if (split) return split;
  const { starts, ends } = firstPeriodOf(when, now);
  const isOneDay = !ends || starts.slice(0, 10) === ends.slice(0, 10);
  return isOneDay
    ? said(formatShortDate(starts), meaningfulStartTime(starts))
    : `${formatShortDate(starts)}~${formatShortDate(ends)}`;
}

/** 달력에 보일 기간. 이미 열렸으면 오늘부터 마감까지다. */
export function taskPeriod(
  task: TermTask,
  now = nowInSeoul(),
): { start: string; end: string } | null {
  const when = currentStep(task)?.when ?? task.next;
  if (!when) return null;
  const left = when.parts.length > 1 ? leftParts(when, now) : [];
  const { starts, ends } =
    left.length > 1
      ? { starts: left[0].starts_at, ends: left[left.length - 1].ends_at }
      : firstPeriodOf(when, now);
  const today = now.slice(0, 10);
  const end = (ends || starts).slice(0, 10);
  const start = starts.slice(0, 10) > today ? starts.slice(0, 10) : today;
  return end < start ? null : { start, end };
}

export function currentStep(task: TermTask): TermStep | null {
  return task.steps[task.current] ?? null;
}

/** 찜한 공지는 목록과 같은 규칙으로 제목을 줄인다. */
export function taskTitle(task: TermTask): string {
  return task.kind === "notice" && task.notice ? cardTitle(task.notice) : task.title;
}

/** 날짜순 목록에서 이 일이 놓일 날. 이미 열렸으면 마감 날, 아직이면 시작 날이다. */
export function taskSlotDate(task: TermTask, now = nowInSeoul()): string | null {
  if (task.kind === "coming" || task.standing === "finished" || task.needs_answer) return null;
  const step = currentStep(task);
  const when = step?.when ?? task.next;
  if (when) {
    const { starts, ends } = firstPeriodOf(when, now);
    const day = hasOpened(when, now) ? ends || starts : starts || ends;
    return day ? day.slice(0, 10) : null;
  }
  if (step?.news?.posted_at) {
    const posted = step.news.posted_at.slice(0, 10);
    const today = now.slice(0, 10);
    return posted < today ? today : posted;
  }
  return null;
}

function countdownToStart(starts: string, now: string, withClock = false): Day {
  const dday = dayDiff(now, starts);
  if (dday < 0) return plain("");
  if (dday === 0) return plain((withClock && meaningfulStartTime(starts)) || "오늘");
  if (dday === 1) return plain("내일");
  return plain(`D-${dday}`);
}

/** 날짜순 목록에서 줄 오른쪽에 적을 남은 날(`D-10`, `오늘 18:00`, 열리기 전이면 시작 날까지 `D-49`). */
export function listTaskDue(task: TermTask, now = nowInSeoul()): Day {
  const step = currentStep(task);
  const when = step?.when ?? task.next;
  if (when) {
    const split = splitDaysText(when, now);
    if (split) return countdownToStart(firstPeriodOf(when, now).starts, now);
    if (hasOpened(when, now)) {
      const { ends } = firstPeriodOf(when, now);
      const { dday, isClosed } = deadlineStatus(ends, now);
      return { text: dueLabel(ends, now), urgent: isUrgent(dday, isClosed) };
    }
    return countdownToStart(firstPeriodOf(when, now).starts, now, true);
  }
  return taskDay(task, now);
}

/** 홈·외부 링크·확인 필요·예정 공지·완료 줄의 날짜 글자. */
export function taskDay(task: TermTask, now = nowInSeoul()): Day {
  if (task.coming) return plain(upcomingWhenLabel(task.coming));
  const step = currentStep(task);
  if (!step) return plain(doneDay(doneSteps(task)[0]?.done_at ?? ""));
  if (task.needs_answer && step.ended_at) return plain(`${formatShortDate(step.ended_at)} 마감`);
  if (step.when) {
    const split = splitDaysText(step.when, now);
    if (split) return plain(split);
    if (hasOpened(step.when, now)) {
      const { ends } = firstPeriodOf(step.when, now);
      const { dday, isClosed } = deadlineStatus(ends, now);
      return { text: dueLabel(ends, now), urgent: isUrgent(dday, isClosed) };
    }
  }
  if (step.news && !step.when) return plain(formatShortDate(step.news.posted_at));
  const ahead = step.when ?? task.next;
  return plain(ahead ? openingText(ahead, now) : step.when_text || step.title);
}

/** 상세에서 단계 이름 오른쪽의 남은 날. 열렸으면 마감까지, 아직이면 시작까지 센다. */
export function stepDue(step: TermStep, now = nowInSeoul()): Day {
  if (!step.when || splitDaysText(step.when, now)) return plain("");
  const { starts, ends } = firstPeriodOf(step.when, now);
  if (!hasOpened(step.when, now)) return countdownToStart(starts, now);
  const { dday, isClosed } = deadlineStatus(ends, now);
  return { text: dueLabel(ends, now, { time: false }), urgent: isUrgent(dday, isClosed) };
}

/** 상세의 날짜. 시작일이 있으면 `2.1 ~ 2.9 (화)`처럼 시작도 함께 적는다. */
export function stepDate(step: TermStep, now = nowInSeoul()): string {
  if (step.ended_at) return `${formatShortDate(step.ended_at)} 마감`;
  if (!step.when) return step.news ? `${formatShortDate(step.news.posted_at)} 공지` : step.when_text;
  const split = splitDaysText(step.when, now);
  if (split) return split;
  const { starts, ends } = firstPeriodOf(step.when, now);
  return formatDue(starts || null, ends || starts, {
    event: true,
    showStartTime: true,
    now,
  });
}

/** 완료 체크 줄의 이름. `1차 신청 완료` */
export function stepCheckLabel(title: string): string {
  const trimmed = title.trim();
  if (!trimmed) return "완료";
  return trimmed.endsWith("완료") ? trimmed : `${trimmed} 완료`;
}

/** 지금 단계에 완료 체크 줄을 둘 수 있는가. 아직 열리지 않은 단계에는 두지 않는다. */
export function canCheckStep(task: TermTask, step: TermStep, now = nowInSeoul()): boolean {
  if (step.done_at) return true;
  if (step.waits) return false;
  if (step.when) return hasOpened(step.when, now);
  if (step.news || step.ended_at) return true;
  return !step.when_text && task.bell?.kind !== "watch";
}

/** 상세에서 가장 큰 버건디 버튼이 맡을 동작 하나(`신청하러 가기 ↗`, `공지 보기 ›`, `KLAS 메뉴 위치 보기 ›`). */
export function stepActionDoor(
  step: TermStep | null,
  noticeId: string | null | undefined,
  detailApplyUrl?: string | null,
): StepDoorAction | null {
  if (step?.waits) return null;
  const externalUrl =
    (step && isHttpUrl(step.url) ? step.url : "") ||
    (detailApplyUrl && isHttpUrl(detailApplyUrl) ? detailApplyUrl : "");
  if (externalUrl) {
    return { kind: "external", url: externalUrl, label: "신청하러 가기" };
  }
  const menu = step ? klasMenuById(step.klas) : null;
  if (step && menu) {
    return { kind: "klas", klasId: step.klas, path: menu.path, label: "KLAS 메뉴 위치 보기" };
  }
  if (noticeId) {
    return { kind: "notice", noticeId, label: "공지 보기" };
  }
  return null;
}

/** 가이드로 이어진 할 일이면 그 가이드 줄의 이름과 주소를 돌려준다. */
export function taskGuideLink(task: TermTask): { label: string; href: string } | null {
  if (task.kind !== "guide") return null;
  const [journey = ""] = task.key.split(":");
  const [theme = "", id = ""] = journey.split("/");
  if (!theme || !id) return null;
  const name = task.title.replace(/\s*납부$/, "").trim() || task.title;
  return { label: `${name} 가이드`, href: guideHref(theme, id) };
}

/** 가이드에 없는 공지에 등록한 마감들. 차례가 있는 단계가 아니라 저마다 따로 끝낸다. */
export function isLoose(task: TermTask): boolean {
  return task.kind === "notice" && task.steps.length > 1;
}

/** 홈에 보일 일. 학생이 등록했거나 시작한 것 가운데 지금 할 수 있는 것이다. */
export function mineNow(tasks: TermTask[]): TermTask[] {
  return tasks.filter((task) => task.is_mine);
}

/** 끝낸 단계를 나중에 끝낸 것부터. */
export function doneSteps(task: TermTask): TermStep[] {
  return task.steps
    .map((step, at) => ({ step, at }))
    .filter(({ step }) => step.done_at)
    .sort((a, b) => b.step.done_at.localeCompare(a.step.done_at) || b.at - a.at)
    .map(({ step }) => step);
}

const SEOUL_DAY = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Seoul",
  month: "numeric",
  day: "numeric",
});

/** 서버가 UTC로 적은 때를 한국 날짜 `12.21`로. */
export function doneDay(at: string): string {
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return "";
  const found = Object.fromEntries(SEOUL_DAY.formatToParts(date).map((p) => [p.type, p.value]));
  return `${found.month}.${found.day}`;
}
