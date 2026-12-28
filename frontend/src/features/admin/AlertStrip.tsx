import type { Alert } from "./adminApi";
import styles from "./admin.module.css";
import { formatSignal, tabOfSignal } from "./alertText";
import { LEVEL_TEXT } from "./panels/Stat";
import { formatDuration } from "./units";

/** 울리는 알림과 울리기 직전인 것. 아무 일도 없으면 자리를 차지하지 않는다. */
export function AlertStrip({ alerts, now }: { alerts: readonly Alert[]; now: number }) {
  const active = alerts.filter((a) => a.status === "firing" || a.status === "pending");
  if (active.length === 0) return null;
  return (
    <ul aria-label="발생한 알림" role="alert" className={styles.alerts}>
      {active.map((a) => (
        <li key={a.name}>
          <a href={`#${tabOfSignal(a.signal)}`}>
            <b className={a.status === "firing" ? styles[a.severity] : undefined}>{a.status === "firing" ? LEVEL_TEXT[a.severity] : "대기"}</b>
            <span>
              {a.title} {formatSignal(a.signal, a.value)}
            </span>
            {a.since && <span className={styles.dim}>{formatDuration(now - a.since)}째</span>}
          </a>
        </li>
      ))}
    </ul>
  );
}
