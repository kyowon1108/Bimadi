"use client";

import Link from "next/link";
import type { MouseEvent } from "react";
import { upcomingRowEvidenceLabel } from "@/features/notices/upcoming";
import type { TermTask } from "@/shared/api/types";
import { MetaLine } from "@/shared/ui/MetaLine";
import { StepBar } from "./StepBar";
import { TaskArt } from "./TaskArt";
import { TaskIcon } from "./TaskIcon";
import { currentStep, isLoose, listTaskDue, splitDaysText, taskDay, taskTitle } from "./termText";

export { taskTitle };
export const TASK_THUMB = "size-14";
export const STREAM_THUMB = "size-12";

export interface RowActions {
  /** 할 일 상세 페이지 */
  onOpenTask: (key: string) => void;
  /** 달력에 그 기간을 보인다 */
  onShow: (task: TermTask) => void;
}

const isPlainClick = (e: MouseEvent) =>
  e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;

function stepSummaryOf(task: TermTask): string {
  if (task.standing === "finished") return "";
  const now = currentStep(task)?.title ?? "";
  if (!now) return "";
  if (isLoose(task)) {
    const left = task.steps.filter((s) => !s.done_at).length;
    return left > 1 ? `${now} 외 ${left - 1}개` : now;
  }
  if (task.steps.length > 1) return now;
  return now !== taskTitle(task) && now !== "신청" ? now : "";
}

/** 홈·가이드에서 쓰는 할 일 얼굴(왼쪽에 날짜가 없는 곳). */
export function TaskFace({ task }: { task: TermTask }) {
  const day = taskDay(task);
  const isDone = task.standing === "finished";
  const isNow = task.standing === "now";
  const step = stepSummaryOf(task);
  return (
    <>
      <TaskArt task={task} className={TASK_THUMB} />
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 break-keep text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere] group-hover:underline">
          {taskTitle(task)}
        </span>
        <span className="mt-0.5 flex flex-wrap items-baseline gap-x-2.5 text-[13px] leading-[1.45] tracking-[-0.015em] text-fg-neutral-muted tnum">
          <span
            className={`break-keep ${
              isNow ? `font-bold ${day.urgent ? "text-fg-critical" : "text-fg-neutral"}` : ""
            }`}
          >
            {day.text}
          </span>
          {isDone ? <span>완료</span> : step && <span className="min-w-0 break-keep">{step}</span>}
        </span>
        <StepBar task={task} />
      </span>
    </>
  );
}

/** 예정 공지를 포함해 모든 항목이 그 하나만의 상세 화면(`?task=…`)을 연다. */
export function taskHref(task: TermTask): string {
  return `/schedule/?task=${encodeURIComponent(task.key)}`;
}

export type StreamRowVariant = "dated" | "needs_answer" | "upcoming" | "finished";

/** 일정 통합 목록의 한 줄. */
export function TaskRow({
  task,
  actions,
  variant = "dated",
}: {
  task: TermTask;
  actions: RowActions;
  variant?: StreamRowVariant;
}) {
  const go = (e: MouseEvent<HTMLAnchorElement>) => {
    if (!isPlainClick(e)) return;
    e.preventDefault();
    actions.onShow(task);
    actions.onOpenTask(task.key);
  };

  if (variant === "upcoming") {
    const when = taskDay(task).text;
    const evidence = task.coming ? upcomingRowEvidenceLabel(task.coming) : "";
    return (
      <div className="flex items-center gap-2 border-t border-stroke-neutral-muted first:border-t-0">
        <Link
          href={taskHref(task)}
          data-task={task.key}
          onClick={go}
          className="group flex min-h-[68px] min-w-0 flex-1 items-center gap-3 rounded-[8px] py-3 text-left"
        >
          <TaskArt task={task} className={STREAM_THUMB} />
          <span className="min-w-0 flex-1">
            <span className="line-clamp-2 block break-keep text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere] group-hover:underline">
              {taskTitle(task)}
            </span>
            <span className="mt-0.5 block break-keep text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted tnum">
              <MetaLine parts={[when, evidence]} />
            </span>
          </span>
        </Link>
        <TaskIcon task={task} />
      </div>
    );
  }

  const due = variant === "dated" ? listTaskDue(task) : taskDay(task);
  const step = stepSummaryOf(task);
  const isFinished = variant === "finished";
  // 단과대학마다 날이 다르면 왼쪽의 하루만 보고 제 날로 알게 된다. 남은 날을 모두 적는다
  const when = variant === "dated" ? (currentStep(task)?.when ?? task.next) : null;
  const splitDays = when ? splitDaysText(when) : "";
  const dueTone = due.urgent
    ? "font-bold text-fg-critical"
    : task.standing === "now" && !task.needs_answer
      ? "font-bold text-fg-neutral"
      : "font-normal text-fg-neutral-muted";

  return (
    <div className="border-t border-stroke-neutral-muted first:border-t-0">
      <Link
        href={taskHref(task)}
        data-task={task.key}
        onClick={go}
        className="group flex min-h-[68px] min-w-0 items-center justify-between gap-3 rounded-[8px] py-3 text-left"
      >
        <span className="flex min-w-0 flex-1 items-center gap-3">
          <TaskArt task={task} className={STREAM_THUMB} />
          <span className="min-w-0 flex-1">
            <span
              className={`line-clamp-2 block break-keep text-[15px] font-medium leading-[1.35] tracking-[-0.02em] [overflow-wrap:anywhere] group-hover:underline ${
                isFinished ? "text-fg-neutral-muted" : "text-fg-neutral"
              }`}
            >
              {taskTitle(task)}
            </span>
            {!isFinished && (splitDays || step) && (
              <span className="mt-0.5 block break-keep text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
                <MetaLine parts={[splitDays, step]} />
              </span>
            )}
            {!isFinished && <StepBar task={task} />}
          </span>
        </span>
        {due.text && (
          <span className={`shrink-0 text-right text-[13px] leading-[1.4] tnum ${dueTone}`}>
            {due.text}
          </span>
        )}
      </Link>
    </div>
  );
}
