"use client";

import { CaretDown } from "@phosphor-icons/react";
import { useState } from "react";
import type { Points } from "../adminApi";
import styles from "../admin.module.css";
import { formatValue, type Unit } from "../units";
import { useCursor } from "./cursor";
import type { Drawn } from "./Overlay";

const lastOf = (values: Points): number | null => values.findLast((v) => v !== null) ?? null;

function averageAndMost(values: Points): [number | null, number | null] {
  const seen = values.filter((v): v is number => v !== null);
  return seen.length ? [seen.reduce((a, b) => a + b, 0) / seen.length, Math.max(...seen)] : [null, null];
}

/** 이름이 잘리지 않을 가장 좁은 칸(px). 13px 글자에서 한글은 13, 나머지는 7쯤이고 앞에 선 표시가 붙는다. */
function narrowest(labels: readonly string[]): number {
  const wide = labels.map((label) => [...label].reduce((sum, c) => sum + (c >= "가" ? 13 : 7), 18));
  return Math.max(60, ...wide);
}

/** 이름과 지금 값 한 줄. 고른 때가 있으면 그때의 값이 된다. 평균과 최대는 눌러서 편다. */
export function Legend({ title, drawn, unit }: { title: string; drawn: readonly Drawn[]; unit: Unit }) {
  const { at } = useCursor();
  const [open, setOpen] = useState(false);
  return (
    <div className={styles.legend}>
      <dl style={{ gridTemplateColumns: `repeat(auto-fit, minmax(${narrowest(drawn.map((s) => s.label))}px, 1fr))` }}>
        {drawn.map((s) => {
          const [average, most] = averageAndMost(s.values);
          return (
            <div key={s.key}>
              <dt title={s.label}>
                <span aria-hidden className={`${styles.key} ${styles[s.color]}`} />
                {s.label}
              </dt>
              <dd>{formatValue(at === null ? lastOf(s.values) : s.values[at], unit)}</dd>
              {open && (
                <>
                  <dd>평균 {formatValue(average, unit)}</dd>
                  <dd>최대 {formatValue(most, unit)}</dd>
                </>
              )}
            </div>
          );
        })}
      </dl>
      <button type="button" aria-expanded={open} aria-label={`${title} 평균과 최대`} title="평균과 최대" onClick={() => setOpen(!open)}>
        <CaretDown size={16} weight="bold" aria-hidden />
      </button>
    </div>
  );
}
