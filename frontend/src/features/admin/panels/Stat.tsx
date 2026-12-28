import type { ReactNode } from "react";
import type { Level } from "../adminApi";
import styles from "../admin.module.css";

export const LEVEL_TEXT: Record<Level, string> = { ok: "정상", warning: "주의", critical: "위험", no_data: "자료 없음" };

export interface StatProps {
  title: string;
  value: string;
  note?: string;
  /** 문턱이 있는 값만 */
  level?: Level;
  levelText?: string;
}

/** 큰 수 하나와 그 상태. 색과 함께 글자로도 말한다. Stats 안에 놓는다. */
export function Stat({ title, value, note, level, levelText }: StatProps) {
  return (
    <div className={styles.stat}>
      <dt>{title}</dt>
      <dd className={level === "critical" ? styles.critical : undefined}>{value}</dd>
      <dd>
        {level && <span className={styles[level]}>{levelText ?? LEVEL_TEXT[level]}</span>}
        {note && <span>{note}</span>}
      </dd>
    </div>
  );
}

/** 수의 줄. */
export function Stats({ children }: { children: ReactNode }) {
  return <dl className={styles.stats}>{children}</dl>;
}
