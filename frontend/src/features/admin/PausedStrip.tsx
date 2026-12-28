import type { PauseSwitch } from "./adminApi";
import styles from "./admin.module.css";
import { PAUSES, pausedOf } from "./pauseText";
import { formatIso } from "./units";

/** 중지해 둔 것. 잊지 않게 첫 화면 맨 위에 선다. */
export function PausedStrip({ switches }: { switches: readonly PauseSwitch[] }) {
  const paused = pausedOf(switches);
  if (paused.length === 0) return null;
  return (
    <ul aria-label="중지한 기능" className={styles.alerts}>
      {paused.map(({ id, at }) => (
        <li key={id}>
          <a href="#server">
            <b className={styles.critical}>중지</b>
            <span>{PAUSES[id].name}</span>
            <span className={styles.dim}>{formatIso(at)}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
