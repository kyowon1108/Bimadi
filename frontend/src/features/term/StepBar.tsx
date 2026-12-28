import type { TermTask } from "@/shared/api/types";
import { currentStep, isLoose } from "./termText";

function tone(task: TermTask, at: number, showNow: boolean): string {
  if (task.steps[at].done_at) return "bg-fg-neutral";
  return showNow && at === task.current ? "bg-brand-solid" : "bg-stroke-neutral-weak";
}

function doneCount(task: TermTask): string {
  return `${task.steps.length}단계 중 ${task.steps.filter((s) => s.done_at).length}단계 완료`;
}

/** 줄 아래의 짧은 막대. 끝낸 칸은 글자색, 지금 할 칸은 버건디다. */
export function StepBar({ task }: { task: TermTask }) {
  if (task.steps.length < 2 || isLoose(task) || task.standing === "finished") return null;
  return (
    <span role="img" aria-label={doneCount(task)} className="mt-2 flex gap-1">
      {task.steps.map((step, at) => (
        <span
          key={step.title}
          className={`h-1 min-w-0 max-w-10 flex-1 rounded-[2px] ${tone(task, at, task.standing === "now")}`}
        />
      ))}
    </span>
  );
}

/** 그 일의 페이지에 쓰는 같은 막대. 칸마다 단계 이름이 있다. */
export function NamedStepBar({ task }: { task: TermTask }) {
  if (task.steps.length < 2 || isLoose(task)) return null;
  const now = currentStep(task);
  return (
    <ol aria-label="단계" className="flex gap-2">
      {task.steps.map((step, at) => (
        <li
          key={step.title}
          aria-current={step === now ? "step" : undefined}
          className={`min-w-0 flex-1 break-keep text-[13px] leading-[1.35] tracking-[-0.02em] [overflow-wrap:anywhere] ${
            step === now ? "font-bold text-fg-neutral" : "text-fg-neutral-subtle"
          }`}
        >
          <span aria-hidden className={`mb-2 block h-[5px] rounded-[2px] ${tone(task, at, true)}`} />
          {step.title}
          {step.done_at && <span className="sr-only"> 완료</span>}
        </li>
      ))}
    </ol>
  );
}
