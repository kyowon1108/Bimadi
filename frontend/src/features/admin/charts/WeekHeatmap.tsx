"use client";

import { Fragment, type PointerEvent, useState } from "react";
import styles from "../admin.module.css";
import { Panel } from "../panels/Panel";
import { useDashboard } from "./DashboardContext";
import { formatValue } from "../units";

const DAYS = ["월", "화", "수", "목", "금", "토", "일"];

/** 요일과 시각마다 한 시간에 온 요청의 평균. 지난 14일을 본다. */
export function WeekHeatmap() {
  const { week } = useDashboard().data;
  const [chosen, setChosen] = useState<number | null>(null);
  const cells = week.flat();
  const top = Math.max(0, ...cells.map((c) => c ?? 0));
  const shown = chosen ?? (top ? cells.indexOf(top) : null);
  const say = (at: number) => {
    const value = cells[at];
    return `${DAYS[Math.floor(at / 24)]} ${at % 24}시, ${value === null ? "자료 없음" : `${formatValue(value, "count")}건/시간`}`;
  };
  const point = (event: PointerEvent) => {
    const at = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>("[data-cell]")?.dataset.cell;
    if (at !== undefined) setChosen(Number(at));
  };
  const step = (by: number) => setChosen(Math.min(cells.length - 1, Math.max(0, (shown ?? 0) + by)));

  return (
    <Panel title="요일, 시간대별 요청" size="wide" aside={shown === null ? "14일 평균" : `${chosen === null ? "최대 " : ""}${say(shown)}`}>
      <div
        role="slider"
        tabIndex={0}
        aria-label="요일, 시간대별 요청"
        aria-valuemin={0}
        aria-valuemax={cells.length - 1}
        aria-valuenow={shown ?? 0}
        aria-valuetext={shown === null ? "자료 없음" : say(shown)}
        onPointerDown={point}
        onPointerMove={point}
        onPointerLeave={(event) => event.pointerType === "mouse" && setChosen(null)}
        onBlur={() => setChosen(null)}
        onKeyDown={(event) => {
          const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -24, ArrowDown: 24 }[event.key];
          if (by === undefined) return;
          event.preventDefault();
          step(by);
        }}
        className={styles.week}
        style={{ touchAction: "pan-y" }}
      >
        {week.map((row, day) => (
          <Fragment key={DAYS[day]}>
            <span aria-hidden>{DAYS[day]}</span>
            {row.map((value, hour) => {
              const at = day * 24 + hour;
              return (
                <span
                  key={at}
                  data-cell={at}
                  data-empty={value === null ? "" : undefined}
                  data-on={at === chosen ? "" : undefined}
                  className={styles.cell}
                  style={value === null ? undefined : { ["--heat" as string]: `${top ? 6 + (94 * value) / top : 6}%` }}
                />
              );
            })}
          </Fragment>
        ))}
        <span aria-hidden />
        {[0, 6, 12, 18].map((hour) => (
          <span key={hour} aria-hidden style={{ gridColumn: "span 6" }}>
            {hour}시
          </span>
        ))}
      </div>
    </Panel>
  );
}
