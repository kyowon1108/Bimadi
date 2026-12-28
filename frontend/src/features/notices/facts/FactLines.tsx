"use client";

import { CaretDown, Check, X } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";
import type { NoticeCondition, NoticeProgram } from "@/shared/api/types";
import { Choice } from "@/shared/ui/Choice";

// 누르는 높이는 44px이고 보이는 글자는 위 줄에 붙는다. 글자의 시작선은 알약과 같다
const FOLD_BUTTON =
  "group pressable -mb-[7px] -ml-2 -mt-[2px] inline-flex min-h-11 min-w-11 shrink-0 cursor-pointer items-center rounded-[8px]";

/** 조건 한 줄. 내 정보와 견준 것이 있을 때만 앞에 표시가 붙는다. */
export function ConditionLine({ cond }: { cond: NoticeCondition }) {
  return (
    <li
      className={`flex min-w-0 items-start gap-1 text-[14px] font-medium leading-[1.55] ${
        cond.fit === "no" ? "text-fg-critical" : "text-fg-neutral"
      }`}
    >
      {cond.fit === "yes" && (
        <Check size={14} weight="bold" aria-label="내 조건에 맞음" className="mt-1 shrink-0 text-fg-brand" />
      )}
      {cond.fit === "no" && (
        <X size={14} weight="bold" aria-label="내 조건에 안 맞음" className="mt-1 shrink-0" />
      )}
      <span className="min-w-0 break-words text-pretty">{cond.text}</span>
    </li>
  );
}

/** 한 갈래의 조건과 그 아래 예외. 이름과 금액은 표의 왼쪽 칸이 보인다. */
function ConditionBlock({ program }: { program: NoticeProgram }) {
  return (
    <div className="flex min-w-0 w-full flex-col gap-1.5 py-1">
      {program.conditions.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {program.conditions.map((cond, idx) => (
            <ConditionLine key={`${cond.text}-${idx}`} cond={cond} />
          ))}
        </ul>
      )}
      {program.exceptions.length > 0 && <Lines lines={program.exceptions} tone="muted" />}
    </div>
  );
}

function isBare(program: NoticeProgram): boolean {
  return program.conditions.length === 0 && program.exceptions.length === 0 && !program.open_to;
}

export type ProgramsDisplay =
  | { kind: "none" }
  | { kind: "single"; program: NoticeProgram }
  | { kind: "open_to"; text: string }
  | { kind: "table"; programs: NoticeProgram[] };

/**
 * 대상 표시 방식을 정한다.
 * 이름 있는 갈래가 모두 조건·예외 없이 같은 `open_to`만 되풀이하고 금액도 다르지 않으면
 * 표를 만들지 않고 공통 조건이나 `open_to` 한 줄로 접는다.
 */
export function resolveProgramsDisplay(programs: NoticeProgram[]): ProgramsDisplay {
  // 갈래마다 조건도 금액도 없으면 보일 것이 없다. 이름만 늘어놓지 않는다
  if (programs.every((p) => isBare(p) && !p.benefit_text.trim())) return { kind: "none" };
  const named = programs.filter((p) => Boolean(p.name.trim()));
  const common = programs.filter((p) => !p.name.trim());

  if (named.length === 0) {
    if (!common.some((p) => p.conditions.length > 0 || p.exceptions.length > 0)) {
      return { kind: "none" };
    }
    return common.length === 1
      ? { kind: "single", program: common[0] }
      : { kind: "table", programs };
  }

  const firstOpenTo = named[0].open_to?.trim() ?? "";
  const allUniformOpenTo =
    Boolean(firstOpenTo) &&
    named.every(
      (p) =>
        p.conditions.length === 0 &&
        p.exceptions.length === 0 &&
        (p.open_to?.trim() ?? "") === firstOpenTo,
    );
  const hasDifferentBenefits = new Set(named.map((p) => p.benefit_text.trim())).size > 1;

  if (allUniformOpenTo && !hasDifferentBenefits) {
    const commonConditions = common.flatMap((p) => p.conditions);
    const commonExceptions = common.flatMap((p) => p.exceptions);
    if (commonConditions.length > 0 || commonExceptions.length > 0) {
      return {
        kind: "single",
        program: {
          name: "",
          benefit_text: "",
          conditions: commonConditions,
          exceptions: commonExceptions,
        },
      };
    }
    return { kind: "open_to", text: firstOpenTo };
  }

  return { kind: "table", programs };
}

const PICK_FROM = 3;

/** 과정이 셋 이상이고 조건이 저마다 다르면 하나씩 골라 본다. 금액만 다른 표는 그대로 견주어 본다. */
export function programsToPick(display: ProgramsDisplay): NoticeProgram[] {
  if (display.kind !== "table") return [];
  const named = display.programs.filter((p) => p.name.trim());
  return named.length >= PICK_FROM && named.some((p) => !isBare(p)) ? named : [];
}

/** 모두에게 걸리는 조건을 먼저 보이고, 고른 과정의 금액과 조건만 이어서 보인다. */
export function ProgramPicker({
  programs,
  picked,
  onPick,
}: {
  programs: NoticeProgram[];
  picked: NoticeProgram;
  onPick: (name: string) => void;
}) {
  const labelId = useId();
  const common = programs.filter((p) => !p.name.trim() && !isBare(p));
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <span id={labelId} className="sr-only">
        과정
      </span>
      {common.map((program, idx) => (
        <ConditionBlock key={idx} program={program} />
      ))}
      <Choice
        shape="tag"
        labelledBy={labelId}
        options={programs
          .filter((p) => p.name.trim())
          .map((p) => ({ value: p.name, label: p.name }))}
        value={picked.name}
        onChange={onPick}
      />
      <div aria-live="polite" className="flex min-w-0 flex-col gap-2">
        {picked.benefit_text && (
          <p className="break-keep text-[14px] font-bold leading-[20px] text-fg-neutral tnum">
            {picked.benefit_text}
          </p>
        )}
        {isBare(picked) ? (
          <NotFound />
        ) : picked.open_to ? (
          <p className="text-[14px] font-medium leading-[20px] text-fg-neutral">{picked.open_to}</p>
        ) : (
          <ConditionBlock key={picked.name} program={{ ...picked, name: "" }} />
        )}
      </div>
    </div>
  );
}

/** 이 갈래의 조건을 찾지 못했다. 모두의 조건이라고 지어 쓰지 않고, 바로 아래의 본문을 가리킨다. */
function NotFound({ className = "" }: { className?: string }) {
  return <p className={`text-[13px] font-medium leading-[20px] text-fg-neutral-muted ${className}`}>본문 참고</p>;
}

const TABLE_TEXT = "py-[5px] text-[13px] leading-[20px]";

/**
 * 갈래마다 다른 대상. 왼쪽에 이름과 금액, 오른쪽에 조건을 둔 표라서 이름이 대상으로 읽히지 않는다.
 * 갈래가 하나뿐이면 조건만 보인다.
 */
export function ProgramConditions({ programs }: { programs: NoticeProgram[] }) {
  if (programs.length === 1 && !programs[0].name) return <ConditionBlock program={programs[0]} />;

  // 모든 갈래가 금액만 다르면 공통 조건이 모두의 조건이다. 빈 갈래가 섞여 있으면 조건을 못 찾은 것일 수 있다
  const named = programs.filter((p) => p.name);
  const onlyAmountsDiffer =
    named.length < programs.length && named.every((p) => isBare(p) && Boolean(p.benefit_text));

  return (
    <ul className="m-0 grid w-full list-none grid-cols-[minmax(0,max-content)_minmax(0,1fr)] gap-x-4 p-0">
      {programs.map((program, idx) => (
        <li
          key={`${program.name}-${idx}`}
          className="col-span-2 grid grid-cols-subgrid items-start border-t border-stroke-neutral-weak py-2.5 first:border-t-0 first:pt-0 last:pb-0"
        >
          <div className={`max-w-[7.5rem] ${TABLE_TEXT}`}>
            <p
              className={`break-keep [overflow-wrap:anywhere] ${
                program.name ? "font-bold text-fg-neutral" : "font-medium text-fg-neutral-muted"
              }`}
            >
              {program.name || "공통"}
            </p>
            {program.benefit_text && !onlyAmountsDiffer && (
              <p className="break-keep font-medium text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
                {program.benefit_text}
              </p>
            )}
          </div>
          {program.conditions.length > 0 || program.exceptions.length > 0 ? (
            <ConditionBlock program={program} />
          ) : onlyAmountsDiffer ? (
            <p className={`font-medium text-fg-neutral tnum ${TABLE_TEXT}`}>{program.benefit_text}</p>
          ) : program.open_to ? (
            <p className={`font-medium text-fg-neutral ${TABLE_TEXT}`}>{program.open_to}</p>
          ) : (
            <NotFound className={TABLE_TEXT} />
          )}
        </li>
      ))}
    </ul>
  );
}

const LINE_TONE = {
  plain: "text-[14px] font-medium text-fg-neutral",
  muted: "text-[13px] font-medium text-fg-neutral-muted",
};

export type FactLine = string | { key: string; content: ReactNode };

/** 접힌 줄을 펴고 접는 `외 n개` 단추. */
export function FoldToggle({
  open,
  rest,
  listId,
  onToggle,
}: {
  open: boolean;
  rest: number;
  listId: string;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={listId}
      onClick={onToggle}
      className={FOLD_BUTTON}
    >
      <span className="inline-flex min-h-[30px] items-center gap-1 whitespace-nowrap rounded-[8px] px-2 text-[13px] font-semibold leading-[18px] text-fg-neutral-muted transition-colors group-hover:bg-layer-default group-hover:text-fg-neutral group-active:bg-layer-fill-pressed">
        {open ? (
          <span>접기</span>
        ) : (
          <span>
            외 <span className="tnum">{rest}</span>개
          </span>
        )}
        <CaretDown
          size={13}
          weight="bold"
          aria-hidden
          className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${
            open ? "rotate-180" : ""
          }`}
        />
      </span>
    </button>
  );
}

/** 짧은 줄 목록. `자세히`를 편 뒤에는 다시 접지 않고 모두 보인다. */
export function Lines({ lines, tone = "plain" }: { lines: readonly FactLine[]; tone?: keyof typeof LINE_TONE }) {
  return (
    <ul className="m-0 flex min-w-0 w-full list-none flex-col gap-1.5 p-0">
      {lines.map((line, idx) => (
        <li
          key={typeof line === "string" ? `${line}-${idx}` : line.key}
          className={`min-w-0 break-words text-pretty leading-[1.55] ${LINE_TONE[tone]}`}
        >
          {typeof line === "string" ? line : line.content}
        </li>
      ))}
    </ul>
  );
}

/** 차례가 있는 신청 방법. */
export function MethodSteps({ steps }: { steps: string[] }) {
  return (
    <ol className="m-0 flex min-w-0 w-full list-none flex-col gap-1.5 p-0">
      {steps.map((step, idx) => (
        <li key={`${step}-${idx}`} className={`flex min-w-0 gap-2 leading-[1.55] ${LINE_TONE.plain}`}>
          {steps.length > 1 && <span className="shrink-0 text-fg-neutral-muted tnum">{idx + 1}</span>}
          <span className="min-w-0 break-words">{step}</span>
        </li>
      ))}
    </ol>
  );
}
