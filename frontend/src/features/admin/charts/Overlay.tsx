"use client";

import styles from "../admin.module.css";
import { type Unit, formatValue } from "../units";
import { useCursor } from "./cursor";
import { useDashboard } from "./DashboardContext";
import { slotLabel } from "./timeAxis";

export interface Drawn {
  key: string;
  label: string;
  color: SeriesColor;
  values: (number | null)[];
  /** 그려진 높이(0이 맨 위). 쌓은 그래프에서는 값과 다르다 */
  y: (at: number) => number | null;
}
/** 비마디의 토큰으로 만든 색. 셋째와 넷째는 선 모양도 다르다. 빨강은 5xx와 실패에만 쓴다(admin.module.css) */
export type SeriesColor = "first" | "second" | "dashed" | "soft" | "mid" | "critical" | "criticalSoft";

const MARKS = { deploy: "배포", restart: "재시작", crash: "비정상 종료" } as const;

/** crosshair, 끌어서 고르는 중인 자리, 말풍선. 마우스가 움직일 때 이것만 다시 그린다. */
export function Overlay({ panel, series, unit }: { panel: string; series: readonly Drawn[]; unit: Unit }) {
  const { at, from, panel: active } = useCursor();
  const { data } = useDashboard();
  if (at === null) return null;
  const { points, start, step } = data.window;
  const x = ((at + 0.5) / points) * 100;
  const near = data.marks.filter((m) => Math.abs((m.at - start) / step - at - 0.5) <= Math.max(points / 90, 1));
  return (
    <>
      {from !== null && from !== at && (
        <span
          aria-hidden
          className={styles.brush}
          style={{ left: `${(Math.min(from, at) / points) * 100}%`, width: `${((Math.abs(at - from) + 1) / points) * 100}%` }}
        />
      )}
      <span aria-hidden className={styles.hair} style={{ left: `${x}%` }}>
        {series.map((s) => {
          const y = s.y(at);
          return y === null ? null : <i key={s.key} className={`${styles.dot} ${styles[s.color]}`} style={{ top: `${y}%` }} />;
        })}
      </span>
      {active === panel && (
        <div role="presentation" className={styles.tip} style={x < 50 ? { left: `calc(${x}% + 10px)` } : { right: `calc(${100 - x}% + 10px)` }}>
          <p>{slotLabel(data.window, at)}</p>
          <dl>
            {series.map((s) => (
              <Line key={s.key} color={s.color} label={s.label} value={formatValue(s.values[at], unit)} />
            ))}
          </dl>
          {near.map((m) => (
            <p key={m.at} className={styles.dim}>
              {MARKS[m.kind]} {m.build.slice(0, 7)}
            </p>
          ))}
        </div>
      )}
    </>
  );
}

function Line({ color, label, value }: { color: SeriesColor; label: string; value: string }) {
  return (
    <>
      <dt>
        <span aria-hidden className={`${styles.key} ${styles[color]}`} />
        {label}
      </dt>
      <dd>{value}</dd>
    </>
  );
}
