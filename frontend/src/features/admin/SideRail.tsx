import { Logo } from "@/shared/ui/Logo";
import styles from "./admin.module.css";
import { Controls, type ControlsProps } from "./Controls";
import { TabLinks } from "./TabLinks";
import type { TabCounts, TabId } from "./places";

/** 1024px부터 왼쪽에 서는 메뉴. 학생 화면의 왼쪽 메뉴와 같은 폭과 높이다. */
export function SideRail({ now, counts, controls }: { now: TabId; counts: TabCounts; controls: ControlsProps }) {
  return (
    <aside aria-label="메뉴" className={styles.rail}>
      <p className={styles.brand}>
        <Logo size={28} named />
        <span className={styles.brandNote}>관리</span>
      </p>
      <TabLinks now={now} counts={counts} />
      <Controls {...controls} />
    </aside>
  );
}
