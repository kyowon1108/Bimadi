import { ArrowsClockwise, Moon, SignOut, Sun } from "@phosphor-icons/react";
import styles from "./admin.module.css";
import { REFRESH_LABELS, type RefreshName } from "./usePreferences";

export interface ControlsProps {
  refresh: RefreshName;
  onRefreshEvery: (name: RefreshName) => void;
  theme: "dark" | "light";
  onTheme: () => void;
  /** 전용 문으로 들어왔으면 나갈 것이 없다 */
  onLeave?: () => void;
}

/** 가끔 만지는 것. 데스크톱은 왼쪽 메뉴 아래, 폰은 전체 창 아래에 둔다. */
export function Controls({ refresh, onRefreshEvery, theme, onTheme, onLeave }: ControlsProps) {
  return (
    <div className={styles.controls}>
      <label>
        <ArrowsClockwise size={20} aria-hidden />
        새로고침
        <select value={refresh} onChange={(e) => onRefreshEvery(e.target.value as RefreshName)}>
          {Object.entries(REFRESH_LABELS).map(([name, label]) => (
            <option key={name} value={name}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <button type="button" onClick={onTheme}>
        {theme === "dark" ? <Sun size={20} aria-hidden /> : <Moon size={20} aria-hidden />}
        {theme === "dark" ? "밝은 화면" : "어두운 화면"}
      </button>
      {onLeave && (
        <button type="button" onClick={onLeave}>
          <SignOut size={20} aria-hidden />
          나가기
        </button>
      )}
    </div>
  );
}
