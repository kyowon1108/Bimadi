"use client";

import { useId } from "react";
import { SectionHead } from "@/shared/ui/SectionHead";
import { GuideIcon } from "./guideIcons";
import type {
  GuideFactsFigure,
  GuideFigureData,
  GuideScaleFigure,
  GuideTableFigure,
} from "./types";

const MUTED_VALUES = new Set(["없음", "-", "해당 없음", "불가"]);

/** 가운뎃점이나 빗금이 들어간 짧은 값이 숫자 가운데서 끊기지 않게 한다. */
function breakAtDots(text: string): string {
  return text.replace(/([·/])/g, "$1\u200b");
}

/** 폰 한 줄에 다 들어가지 않으면 가운데 글을 왼쪽 이름 아래로 내린다. */
function needsStack(rows: GuideTableFigure["rows"]): boolean {
  return rows.some(([left = "", middle = "", right = ""]) => {
    return Boolean(middle) && left.length + middle.length + right.length > 26;
  });
}

function TableFigure({ figure }: { figure: GuideTableFigure }) {
  const stacked = needsStack(figure.rows);
  // 아이디나 주소처럼 띄어쓰기 없는 긴 값은 칸 안에서 끊는다
  const breaks = stacked || figure.rows.some((row) => (row[2] ?? "").length > 16);
  const hasMiddle = !stacked && figure.rows.some((row) => row[1]?.trim());

  return (
    <div className="overflow-x-auto rounded-[8px] bg-layer-fill px-4">
      <table className="w-full border-collapse">
        <tbody className="divide-y divide-stroke-neutral-muted">
          {figure.rows.map((row, idx) => {
            const [left = "", middle = "", right = ""] = row;
            const mutedRight = MUTED_VALUES.has(right.trim());
            return (
              <tr key={`${left}-${idx}`}>
                <th
                  scope="row"
                  className={`py-3 pr-3 text-left align-baseline text-[15px] font-medium leading-[1.4] tracking-[-0.015em] text-fg-neutral break-keep ${
                    stacked ? "[overflow-wrap:anywhere]" : ""
                  }`}
                >
                  {left}
                  {stacked && middle && (
                    <span className="mt-0.5 block text-[13px] font-normal leading-[1.45] text-fg-neutral-muted">
                      {middle}
                    </span>
                  )}
                </th>
                {hasMiddle && (
                  <td className="py-3 pr-3 text-left align-baseline text-[13px] leading-[1.45] text-fg-neutral-muted break-keep [overflow-wrap:anywhere]">
                    {middle}
                  </td>
                )}
                <td
                  className={`py-3 text-right align-baseline text-[15px] leading-[1.4] tracking-[-0.015em] tnum break-keep ${
                    breaks ? "[overflow-wrap:anywhere]" : ""
                  } ${mutedRight ? "font-normal text-fg-neutral-subtle" : "font-semibold text-fg-neutral"}`}
                >
                  {breakAtDots(right)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const BAR_MAX_PX = 112;

/** 값은 막대 위, 이름은 막대 아래에 둔다. 글자를 키워도 서로 겹치지 않는다. */
function ScaleFigure({ figure }: { figure: GuideScaleFigure }) {
  const maxRatio = figure.rows.reduce((max, row) => Math.max(max, row.ratio), 0);
  const divisor = Math.max(1, maxRatio);

  return (
    <div
      role="list"
      className="grid gap-2 pt-1"
      style={{
        gridTemplateColumns: `repeat(${figure.rows.length}, minmax(0, 1fr))`,
        gridTemplateRows: "auto auto",
      }}
    >
      {figure.rows.map((row, idx) => {
        const ratio = Math.max(0, row.ratio);
        const isPeak = maxRatio > 0 && ratio === maxRatio;
        return (
          <div
            key={`${row.label}-${idx}`}
            role="listitem"
            className="row-span-2 grid min-w-0 grid-rows-subgrid gap-2 text-center"
          >
            <div className="flex flex-col justify-end">
              <span
                className={`mb-1.5 break-keep text-[13px] leading-[1.3] tnum [overflow-wrap:anywhere] ${
                  ratio > 0 ? "font-semibold text-fg-neutral" : "text-fg-neutral-subtle"
                }`}
              >
                {row.value}
              </span>
              <span
                aria-hidden
                className={`block w-full rounded-t-[6px] ${isPeak ? "bg-fg-neutral" : "bg-layer-fill-pressed"}`}
                style={{ height: Math.max(4, Math.round((ratio / divisor) * BAR_MAX_PX)) }}
              />
            </div>
            <span className="whitespace-pre-line break-keep text-[13px] leading-[1.35] text-fg-neutral-muted tnum [overflow-wrap:anywhere]">
              {row.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function FactsFigure({ figure }: { figure: GuideFactsFigure }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fit,minmax(6.5rem,1fr))] gap-2">
      {figure.rows.map((row, idx) => (
        <li
          key={`${row.icon}-${idx}`}
          className="flex min-w-0 flex-col gap-2.5 rounded-[8px] bg-layer-fill p-3.5"
        >
          <GuideIcon name={row.icon} size={20} className="shrink-0 text-fg-neutral-muted" />
          <span className="break-keep text-[13px] font-medium leading-[1.45] tracking-[-0.015em] text-fg-neutral tnum [overflow-wrap:anywhere]">
            {row.text}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** 가이드의 표(table), 비율 막대(scale), 핵심 조건(facts)을 그린다. */
export function GuideFigure({ figure }: { figure: GuideFigureData | null | undefined }) {
  const headingId = useId();
  if (!figure || !Array.isArray(figure.rows) || figure.rows.length === 0) return null;

  const title = figure.title?.trim() ?? "";

  return (
    <section aria-labelledby={title ? headingId : undefined}>
      {title && <SectionHead id={headingId} title={title} />}
      {figure.kind === "table" && <TableFigure figure={figure} />}
      {figure.kind === "scale" && <ScaleFigure figure={figure} />}
      {figure.kind === "facts" && <FactsFigure figure={figure} />}
    </section>
  );
}
