"use client";

import { Check } from "@phosphor-icons/react";
import { useEffect, useId, useRef } from "react";
import type { TermStep, TermTask } from "@/shared/api/types";
import { SETTLE_MS } from "@/shared/lib/doubleTap";
import { SMALL_BUTTON } from "./smallButton";
import { canCheckStep, doneDay, stepCheckLabel, stepDate, stepDue } from "./termText";

function CheckSquare({ checked }: { checked: boolean }) {
  return (
    <span
      aria-hidden
      className={`inline-flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[6px] border transition-colors duration-150 ease-out peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-stroke-brand-solid motion-reduce:transition-none ${
        checked
          ? "border-brand-solid bg-brand-solid text-fg-on-brand"
          : "border-fg-neutral-subtle bg-layer-default text-transparent group-hover/check:border-fg-neutral"
      }`}
    >
      <Check size={14} weight="bold" />
    </span>
  );
}

/**
 * 단계 하나의 완료 체크 줄.
 * 앞 단계를 켜자마자 새로 나타난 다음 단계 줄은 짧은 정착 시간 동안 입력을 받지 않아
 * 빠르게 두 번 눌러도 다음 단계까지 끝나지 않는다.
 */
function StepCheckItem({
  step,
  pending,
  guardFreshMount,
  onToggle,
}: {
  step: TermStep;
  pending: boolean;
  guardFreshMount: boolean;
  onToggle: (done: boolean) => void;
}) {
  const id = useId();
  const checked = Boolean(step.done_at);
  const finishedOn = doneDay(step.done_at);
  const mountedAt = useRef(guardFreshMount ? -1 : 0);

  useEffect(() => {
    if (guardFreshMount) mountedAt.current = performance.now();
  }, [guardFreshMount]);

  const handleChange = (next: boolean) => {
    if (pending) return;
    if (mountedAt.current < 0) return;
    if (mountedAt.current > 0 && performance.now() - mountedAt.current < SETTLE_MS) return;
    onToggle(next);
  };

  return (
    <li>
      <label
        htmlFor={id}
        className={`group/check flex min-h-12 items-center justify-between gap-3 py-3 select-none ${
          pending ? "cursor-wait opacity-75" : "cursor-pointer"
        }`}
      >
        <span className="flex min-w-0 flex-1 items-center gap-3">
          <input
            id={id}
            type="checkbox"
            checked={checked}
            aria-disabled={pending || undefined}
            onChange={(e) => handleChange(e.target.checked)}
            className="peer sr-only"
          />
          <CheckSquare checked={checked} />
          <span className="min-w-0 flex-1 break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral [overflow-wrap:anywhere]">
            {stepCheckLabel(step.title)}
          </span>
        </span>
        {checked && finishedOn && (
          <span className="shrink-0 text-[14px] leading-[1.4] text-fg-neutral-muted tnum">
            {finishedOn}
          </span>
        )}
      </label>
    </li>
  );
}

/** 차례가 있는 할 일의 완료 체크 줄 목록. 끝낸 단계도 그대로 남아 다시 풀 수 있다. */
export function StepCheckRows({
  task,
  pending,
  onToggle,
}: {
  task: TermTask;
  pending: boolean;
  onToggle: (stepTitle: string, done: boolean) => void;
}) {
  const hasPriorDone = task.steps.some((s) => Boolean(s.done_at));
  const visible = task.steps.filter(
    (step, index) =>
      Boolean(step.done_at) ||
      (index === task.current && !task.needs_answer && canCheckStep(task, step)),
  );
  if (visible.length === 0) return null;

  return (
    <ul className="divide-y divide-stroke-neutral-muted border-y border-stroke-neutral-muted">
      {visible.map((step) => (
        <StepCheckItem
          key={step.title}
          step={step}
          pending={pending}
          guardFreshMount={!step.done_at && hasPriorDone}
          onToggle={(done) => onToggle(step.title, done)}
        />
      ))}
    </ul>
  );
}

/** 공지 하나에 등록한 여러 마감. 서로 차례가 없어 줄마다 체크한다. */
export function LooseDeadlineChecks({
  task,
  pending,
  onToggle,
  onDismiss,
}: {
  task: TermTask;
  pending: boolean;
  onToggle: (stepTitle: string, done: boolean) => void;
  onDismiss: (stepTitle: string) => void;
}) {
  const baseId = useId();
  if (task.steps.length === 0) return null;

  return (
    <ul className="divide-y divide-stroke-neutral-muted border-y border-stroke-neutral-muted tnum">
      {task.steps.map((step, idx) => {
        const checked = Boolean(step.done_at);
        const checkable = canCheckStep(task, step);
        const due = stepDue(step);
        const date = stepDate(step);
        const finishedOn = doneDay(step.done_at);
        const inputId = `${baseId}-${idx}`;

        if (!checkable) {
          return (
            <li key={step.title} className="flex min-h-12 items-center justify-between gap-3 py-3.5">
              <div className="min-w-0 flex-1">
                <p className="break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  {step.title}
                </p>
                <p className="mt-0.5 flex flex-wrap gap-x-2 text-[13px] leading-[1.45] text-fg-neutral-muted">
                  {due.text && <span className="font-semibold text-fg-neutral">{due.text}</span>}
                  <span>
                    {date}
                    {step.is_edited && " (수정됨)"}
                  </span>
                </p>
              </div>
            </li>
          );
        }

        return (
          <li key={step.title} className="flex min-h-12 items-center justify-between gap-3 py-3">
            <label
              htmlFor={inputId}
              className={`group/check flex min-w-0 flex-1 items-center gap-3 select-none ${
                pending ? "cursor-wait opacity-75" : "cursor-pointer"
              }`}
            >
              <input
                id={inputId}
                type="checkbox"
                checked={checked}
                aria-disabled={pending || undefined}
                onChange={(e) => {
                  if (!pending) onToggle(step.title, e.target.checked);
                }}
                className="peer sr-only"
              />
              <CheckSquare checked={checked} />
              <span className="min-w-0 flex-1">
                <span className="block break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral [overflow-wrap:anywhere]">
                  {step.title}
                </span>
                {!checked && (
                  <span className="mt-0.5 flex flex-wrap gap-x-2 text-[13px] leading-[1.45] text-fg-neutral-muted">
                    {due.text && (
                      <span className={`font-bold ${due.urgent ? "text-fg-critical" : "text-fg-neutral"}`}>
                        {due.text}
                      </span>
                    )}
                    <span>
                      {date}
                      {step.is_edited && " (수정됨)"}
                    </span>
                  </span>
                )}
              </span>
            </label>
            {checked && finishedOn ? (
              <span className="shrink-0 text-[14px] text-fg-neutral-muted">{finishedOn}</span>
            ) : (
              step.ended_at && (
                <button
                  type="button"
                  aria-disabled={pending || undefined}
                  aria-label={`${step.title} 신청 안 함`}
                  onClick={() => {
                    if (!pending) onDismiss(step.title);
                  }}
                  className={SMALL_BUTTON}
                >
                  안 함
                </button>
              )
            )}
          </li>
        );
      })}
    </ul>
  );
}
