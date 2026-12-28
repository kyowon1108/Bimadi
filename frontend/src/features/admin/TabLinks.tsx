import { CalendarBlank, DownloadSimple, HardDrives, type Icon, ListChecks, Tray, Users } from "@phosphor-icons/react";
import styles from "./admin.module.css";
import { TAB_GROUPS, type TabCounts, type TabId } from "./places";

export const TAB_ICONS: Record<TabId, Icon> = {
  today: ListChecks,
  inbox: Tray,
  calendar: CalendarBlank,
  visits: Users,
  collect: DownloadSimple,
  server: HardDrives,
};

/** 탭 전부. 묶음 사이는 여백으로 나눈다. 데스크톱의 왼쪽 메뉴와 폰의 전체 창이 함께 쓴다. */
export function TabLinks({ now, counts, onPick }: { now: TabId; counts: TabCounts; onPick?: () => void }) {
  return (
    <nav aria-label="관리 메뉴" className={styles.tabs}>
      {TAB_GROUPS.map((group) => (
        <ul key={group.name} aria-label={group.name}>
          {group.tabs.map(({ id, name }) => {
            const Icon = TAB_ICONS[id];
            return (
              <li key={id}>
                <a href={`#${id}`} aria-current={id === now ? "page" : undefined} onClick={onPick}>
                  <Icon size={20} weight={id === now ? "fill" : "regular"} aria-hidden />
                  {name}
                  {(counts[id] ?? 0) > 0 && <b>{counts[id]}</b>}
                </a>
              </li>
            );
          })}
        </ul>
      ))}
    </nav>
  );
}
