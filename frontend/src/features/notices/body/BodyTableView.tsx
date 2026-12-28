"use client";

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { MetaLine } from "@/shared/ui/MetaLine";
import { parseStructuredLines } from "./bodyLines";
import { analyzeTable, groupKvRows } from "./bodyTableData";
import { splitLinesWithOffsets } from "./bodyTextUtils";
import { renderParsedLines, renderRichText } from "./BodyTextView";
import type { AnalyzedTable, ResolvedCell, StackedRow } from "./bodyTypes";

function CellInline({ cell }: { cell: ResolvedCell }) {
  const lines = useMemo(() => splitLinesWithOffsets(cell.text, cell.spans), [cell.spans, cell.text]);
  if (lines.length === 0) return null;
  return (
    <>
      {lines.map((line, idx) => (
        <Fragment key={idx}>
          {idx > 0 && <br />}
          {renderRichText(line.text, line.spans, false)}
        </Fragment>
      ))}
    </>
  );
}

function CellInlineList({ cells }: { cells: ResolvedCell[] }) {
  return (
    <MetaLine
      parts={cells.map((cell) => cell.text.trim() && { text: <CellInline cell={cell} /> })}
    />
  );
}

function CellContent({ cell }: { cell: ResolvedCell }) {
  const lines = useMemo(
    () => parseStructuredLines(cell.text, cell.spans, 1, true),
    [cell.spans, cell.text],
  );
  if (lines.length === 0) return null;
  return <>{renderParsedLines(lines, true)}</>;
}

function MobileKeyValueList({ analyzed }: { analyzed: AnalyzedTable }) {
  const groups = useMemo(() => groupKvRows(analyzed.kvRows), [analyzed.kvRows]);
  const banner = analyzed.bannerRow;

  return (
    <div className="overflow-hidden rounded-[8px] border border-stroke-neutral-weak bg-layer-default">
      {banner && (
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b border-stroke-neutral-weak bg-layer-fill px-4 py-3">
          {banner.map((cell, idx) => (
            <span
              key={idx}
              className={
                idx === 0 && banner.length === 2
                  ? "shrink-0 text-[13px] font-bold text-fg-neutral-muted"
                  : "min-w-0 text-[14px] font-bold leading-[1.45] text-fg-neutral"
              }
            >
              <CellInline cell={cell} />
            </span>
          ))}
        </div>
      )}
      <dl className="divide-y divide-stroke-neutral-muted">
        {groups.map((group, gIdx) => {
          if (group.parentCell) {
            return (
              <div key={gIdx} className="px-4 py-3">
                <dt className="text-[13px] font-bold leading-[1.4] text-fg-neutral-muted">
                  <CellInline cell={group.parentCell} />
                </dt>
                <dd className="mt-2 flex flex-col gap-3">
                  {group.entries.map((entry, eIdx) => (
                    <div key={eIdx} className="border-l-2 border-stroke-neutral-weak pl-3">
                      <div className="mb-1 text-[13px] font-semibold leading-[1.4] text-fg-neutral">
                        <CellInlineList cells={entry.labelCells} />
                      </div>
                      <CellContent cell={entry.valueCell} />
                    </div>
                  ))}
                </dd>
              </div>
            );
          }

          const entry = group.entries[0];
          return (
            <div key={gIdx} className="px-4 py-3">
              <dt className="text-[13px] font-bold leading-[1.4] text-fg-neutral-muted">
                <CellInlineList cells={entry.labelCells} />
              </dt>
              <dd className="mt-1">
                <CellContent cell={entry.valueCell} />
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

function SemanticTable({ rows, analyzed }: { rows: ResolvedCell[][]; analyzed: AnalyzedTable }) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [scrollCue, setScrollCue] = useState({ left: false, right: false });

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;

    const update = () => {
      const maxScroll = el.scrollWidth - el.clientWidth;
      if (maxScroll <= 2) {
        setScrollCue((prev) => (prev.left || prev.right ? { left: false, right: false } : prev));
        return;
      }
      const nextLeft = el.scrollLeft > 2;
      const nextRight = el.scrollLeft < maxScroll - 2;
      setScrollCue((prev) =>
        prev.left === nextLeft && prev.right === nextRight ? prev : { left: nextLeft, right: nextRight },
      );
    };

    update();
    el.addEventListener("scroll", update, { passive: true });
    if (typeof ResizeObserver === "undefined") {
      return () => el.removeEventListener("scroll", update);
    }
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => {
      el.removeEventListener("scroll", update);
      ro.disconnect();
    };
  }, [rows]);

  const isKvDesktop = analyzed.kind === "kv";
  const headRows = rows.slice(0, analyzed.headRowCount);
  const bodyRows = rows.slice(analyzed.headRowCount);
  const minCellWidth = isKvDesktop
    ? ""
    : analyzed.totalCols >= 4
      ? "min-w-[132px]"
      : "min-w-[136px]";

  return (
    <div className="relative min-w-0 max-w-full overflow-hidden rounded-[8px] border border-stroke-neutral-weak bg-layer-default">
      <div
        ref={scrollRef}
        tabIndex={0}
        role="region"
        aria-label="표"
        className="w-full overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-stroke-brand-solid"
      >
        <table className="w-full border-collapse text-left text-[14px] leading-[1.55] text-fg-neutral">
          {headRows.length > 0 && (
            <thead>
              {headRows.map((row, rIdx) => (
                <tr key={`h-${rIdx}`} className="border-b border-stroke-neutral-weak bg-layer-fill">
                  {row.map((resolved, cIdx) => {
                    const colSpan = resolved.cell.cols && resolved.cell.cols > 1 ? resolved.cell.cols : undefined;
                    const rowSpan = resolved.cell.rows && resolved.cell.rows > 1 ? resolved.cell.rows : undefined;
                    return (
                      <th
                        key={cIdx}
                        scope={colSpan ? "colgroup" : "col"}
                        colSpan={colSpan}
                        rowSpan={rowSpan}
                        className={`border-r border-stroke-neutral-muted px-3 py-2.5 align-top font-bold text-fg-neutral last:border-r-0 ${
                          isKvDesktop && cIdx === 0 ? "w-[120px] text-fg-neutral-muted" : minCellWidth
                        }`}
                      >
                        <CellContent cell={resolved} />
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
          )}
          <tbody>
            {bodyRows.map((row, rIdx) => (
              <tr key={`b-${rIdx}`} className="border-b border-stroke-neutral-muted last:border-b-0">
                {row.map((resolved, cIdx) => {
                  const colSpan = resolved.cell.cols && resolved.cell.cols > 1 ? resolved.cell.cols : undefined;
                  const rowSpan = resolved.cell.rows && resolved.cell.rows > 1 ? resolved.cell.rows : undefined;
                  const isHeader = resolved.cell.head === true || (isKvDesktop && analyzed.totalCols === 2 && cIdx === 0);

                  if (isHeader) {
                    return (
                      <th
                        key={cIdx}
                        scope={rowSpan ? "rowgroup" : "row"}
                        colSpan={colSpan}
                        rowSpan={rowSpan}
                        className={`border-r border-stroke-neutral-muted bg-layer-fill px-3 py-2.5 align-top font-semibold text-fg-neutral-muted last:border-r-0 ${
                          isKvDesktop ? "w-[116px] min-w-[96px]" : minCellWidth
                        }`}
                      >
                        <CellContent cell={resolved} />
                      </th>
                    );
                  }

                  return (
                    <td
                      key={cIdx}
                      colSpan={colSpan}
                      rowSpan={rowSpan}
                      className={`border-r border-stroke-neutral-muted px-3 py-2.5 align-top text-fg-neutral last:border-r-0 ${minCellWidth}`}
                    >
                      <CellContent cell={resolved} />
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {scrollCue.left && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-y-0 left-0 w-8 bg-gradient-to-r from-layer-default via-layer-default/75 to-transparent"
          style={{ boxShadow: "inset 10px 0 14px -10px var(--color-bg-overlay)" }}
        />
      )}
      {scrollCue.right && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-y-0 right-0 w-10 bg-gradient-to-l from-layer-default via-layer-default/80 to-transparent"
          style={{ boxShadow: "inset -10px 0 14px -10px var(--color-bg-overlay)" }}
        />
      )}
    </div>
  );
}

function StackedCells({ cells }: { cells: ResolvedCell[] }) {
  if (cells.length === 1) return <CellContent cell={cells[0]} />;
  const canJoinInline = cells.every(
    (c) => !c.text.includes("\n") && c.text.trim().length <= 16 && c.spans.length === 0,
  );
  if (canJoinInline) {
    return (
      <p className="text-[14px] leading-[1.55] text-fg-neutral">
        {cells.map((c) => c.text.trim()).join(", ")}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      {cells.map((cell, idx) => (
        <CellContent key={idx} cell={cell} />
      ))}
    </div>
  );
}

function MobileStackedTable({ rows }: { rows: StackedRow[] }) {
  return (
    <div className="flex min-w-0 w-full flex-col gap-3">
      {rows.map((row, rIdx) => (
        <dl
          key={rIdx}
          className="divide-y divide-stroke-neutral-muted overflow-hidden rounded-[8px] border border-stroke-neutral-weak bg-layer-default"
        >
          {row.fields.map((field, fIdx) =>
            field.fullRow || !field.header ? (
              <div key={fIdx} className="px-4 py-3">
                <StackedCells cells={field.cells} />
              </div>
            ) : (
              <div key={fIdx} className="px-4 py-3">
                <dt className="text-[13px] font-bold leading-[1.4] text-fg-neutral-muted">
                  {field.header}
                </dt>
                <dd className="mt-1 min-w-0">
                  <StackedCells cells={field.cells} />
                </dd>
              </div>
            ),
          )}
        </dl>
      ))}
    </div>
  );
}

/** 본문 안의 표 블록. 좁은 화면의 키-값 표와 넓은 다열 표는 줄마다 세로로 묶고, 데스크톱·짧은 표는 시맨틱 표로 그린다. */
export function NoticeTableBlock({ rows }: { rows: ResolvedCell[][] }) {
  const analyzed = useMemo(() => analyzeTable(rows), [rows]);
  if (rows.length === 0) return null;

  if (analyzed.kind === "kv") {
    return (
      <div className="min-w-0 w-full">
        <div className="@[520px]:hidden">
          <MobileKeyValueList analyzed={analyzed} />
        </div>
        <div className="hidden @[520px]:block">
          <SemanticTable rows={rows} analyzed={analyzed} />
        </div>
      </div>
    );
  }

  if (analyzed.stackedRows.length > 0) {
    return (
      <div className="min-w-0 w-full">
        <div className="md:hidden">
          <MobileStackedTable rows={analyzed.stackedRows} />
        </div>
        <div className="hidden md:block">
          <SemanticTable rows={rows} analyzed={analyzed} />
        </div>
      </div>
    );
  }

  return <SemanticTable rows={rows} analyzed={analyzed} />;
}
