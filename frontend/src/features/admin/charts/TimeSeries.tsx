"use client";

import { memo, useMemo } from "react";
import type { Points, SeriesName } from "../adminApi";
import styles from "../admin.module.css";
import { Panel, type PanelSize } from "../panels/Panel";
import { formatTick, niceTop, type Unit } from "../units";
import { useDashboard } from "./DashboardContext";
import { Legend } from "./Legend";
import type { Drawn, SeriesColor } from "./Overlay";
import { PlotFrame } from "./PlotFrame";
import { timeTicks } from "./timeAxis";

export interface SeriesSpec {
  key: SeriesName;
  label: string;
  color: SeriesColor;
}

export interface Threshold {
  value: number;
  label: string;
  level: "warning" | "critical";
}

const H = 100;
const ROWS = [1, 0.5, 0];

/** 시계열 패널. 축, 문턱선, 배포 표시, 범례까지 한 벌이다. */
export function TimeSeries({
  title,
  unit,
  series,
  kind = "line",
  thresholds = [],
  aside,
  size,
  top: fixedTop,
}: {
  title: string;
  unit: Unit;
  series: readonly SeriesSpec[];
  /** stack과 bars는 값을 쌓는다 */
  kind?: "line" | "area" | "stack" | "bars";
  thresholds?: readonly Threshold[];
  aside?: string;
  size?: PanelSize;
  /** 축의 맨 위를 정해 둔다. 비율은 1 */
  top?: number;
}) {
  const { data } = useDashboard();
  const { drawn, top } = useMemo(() => {
    const values = series.map((s) => data.traffic.series[s.key]);
    const stacked = kind === "stack" || kind === "bars";
    const bases = stacked ? stack(values) : values;
    const most = Math.max(0, ...bases.map((v) => Math.max(0, ...v.map((p) => p ?? 0))));
    const near = thresholds.filter((t) => t.value <= most * 1.6).map((t) => t.value);
    const top = fixedTop ?? niceTop(Math.max(most, ...near));
    const drawn = series.map(
      (s, i): Drawn => ({
        ...s,
        values: values[i],
        y: (at) => {
          const height = bases[i][at];
          return height === null || height === undefined ? null : H - (Math.min(height, top) / top) * H;
        },
      }),
    );
    return { drawn, top };
  }, [data, series, kind, thresholds, fixedTop]);
  const empty = drawn.every((s) => s.values.every((v) => v === null));

  return (
    <Panel title={title} aside={aside} size={size}>
      <PlotFrame title={title} drawn={drawn} unit={unit}>
        {ROWS.map((share) => (
          <span key={share} aria-hidden style={{ top: `${(1 - share) * 100}%` }} className={styles.gridline}>
            <span className={styles.tick} style={{ top: 0 }}>
              {formatTick(top * share, unit)}
            </span>
          </span>
        ))}
        <Shapes drawn={drawn} kind={kind} points={data.window.points} />
        {thresholds
          .filter((t) => t.value <= top)
          .map((t, i, shown) => (
            <span key={t.label} aria-hidden style={{ top: `${H - (t.value / top) * H}%` }} className={`${styles.threshold} ${styles[t.level]}`}>
              {/* 두 선이 붙어 있으면 위의 것에만 이름을 붙인다 */}
              {!shown.some((o, j) => j !== i && o.value > t.value && (o.value - t.value) / top < 0.1) && <span>{t.label}</span>}
            </span>
          ))}
        <Marks />
        {empty && <p className={styles.empty}>자료 없음</p>}
      </PlotFrame>
      <Times />
      <Legend title={title} drawn={drawn} unit={unit} />
    </Panel>
  );
}

const Shapes = memo(function Shapes({ drawn, kind, points }: { drawn: Drawn[]; kind: "line" | "area" | "stack" | "bars"; points: number }) {
  // 쌓은 것은 큰 것부터 그려 작은 것이 위에 남게 한다
  const order = kind === "stack" || kind === "bars" ? [...drawn].reverse() : drawn;
  return (
    <svg aria-hidden viewBox={`0 0 ${points} ${H}`} preserveAspectRatio="none">
      {order.map((s) =>
        kind === "bars" ? (
          <path key={s.key} className={styles[s.color]} fill="currentColor" d={barsOf(s, points)} />
        ) : (
          runsOf(s, points).map((run) => (
            <g key={`${s.key}-${run[0][0]}`} className={styles[s.color]}>
              {kind !== "line" && (
                <path
                  d={`M${run[0][0]} ${H}L${run.map((p) => p.join(" ")).join("L")}L${run[run.length - 1][0]} ${H}Z`}
                  fill="currentColor"
                  opacity={kind === "stack" ? 1 : 0.14}
                />
              )}
              <path
                d={`M${run.map((p) => p.join(" ")).join("L")}${run.length === 1 ? "h0.001" : ""}`}
                fill="none"
                stroke="currentColor"
                strokeWidth={run.length === 1 ? 3.5 : 2}
                strokeLinecap="round"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          ))
        ),
      )}
    </svg>
  );
});

/** 값이 이어진 곳끼리 나눈다. 서버가 꺼져 있던 때는 선을 잇지 않는다. */
function runsOf(s: Drawn, points: number): [number, number][][] {
  const runs: [number, number][][] = [];
  let run: [number, number][] | null = null;
  for (let i = 0; i < points; i++) {
    const y = s.y(i);
    if (y === null) run = null;
    else if (run) run.push([i + 0.5, y]);
    else runs.push((run = [[i + 0.5, y]]));
  }
  return runs;
}

function barsOf(s: Drawn, points: number): string {
  let path = "";
  for (let i = 0; i < points; i++) {
    const y = s.y(i);
    if (y !== null && s.values[i]) path += `M${i + 0.1} ${H}V${y}h0.8V${H}Z`;
  }
  return path;
}

/** 아래에서부터 더한 높이. 하나라도 있으면 없는 값은 0으로 본다. */
function stack(values: Points[]): Points[] {
  const sums: Points[] = [];
  values.forEach((points, i) => {
    sums.push(
      points.map((p, at) => {
        const below = i ? sums[i - 1][at] : null;
        return p === null && below === null ? null : (p ?? 0) + (below ?? 0);
      }),
    );
  });
  return sums;
}

export function Marks() {
  const { data } = useDashboard();
  const { start, end } = data.window;
  const tone = { deploy: styles.dim, restart: styles.second, crash: styles.critical };
  return data.marks.map((m) => (
    <span key={m.at} aria-hidden className={`${styles.mark} ${tone[m.kind]}`} style={{ left: `${((m.at - start) / (end - start)) * 100}%` }} />
  ));
}

export function Times({ count = 6 }: { count?: number }) {
  const { data } = useDashboard();
  return (
    <div aria-hidden className={styles.times}>
      {timeTicks(data.window, count).map(({ at, label }) => (
        <span key={at} style={{ left: `${(at / data.window.points) * 100}%` }}>
          {label}
        </span>
      ))}
    </div>
  );
}
