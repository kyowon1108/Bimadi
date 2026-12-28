import { List } from "@phosphor-icons/react";
import { useState } from "react";
import { Sheet } from "@/shared/ui/Sheet";
import styles from "./admin.module.css";
import { Controls, type ControlsProps } from "./Controls";
import { TAB_ICONS, TabLinks } from "./TabLinks";
import { TABS, type TabCounts, type TabId } from "./places";

const FIRST = TABS.slice(0, 4);

/** 폰의 아래 메뉴. 날마다 보는 넷만 두고 나머지는 전체에서 고른다. */
export function BottomNav({ now, counts, controls }: { now: TabId; counts: TabCounts; controls: ControlsProps }) {
  const [open, setOpen] = useState(false);
  const inFirst = FIRST.some(({ id }) => id === now);
  const behind = Object.entries(counts).reduce((sum, [id, n]) => (FIRST.some((t) => t.id === id) ? sum : sum + n), 0);
  return (
    <>
      <nav aria-label="하단 메뉴" className={`keep-bottom ${styles.bottom}`}>
        {FIRST.map(({ id, name }) => {
          const Icon = TAB_ICONS[id];
          const on = id === now;
          return (
            <a key={id} href={`#${id}`} aria-current={on ? "page" : undefined}>
              <Icon size={22} weight={on ? "fill" : "regular"} aria-hidden />
              {name}
              {(counts[id] ?? 0) > 0 && <b>{counts[id]}</b>}
            </a>
          );
        })}
        <button type="button" aria-haspopup="dialog" aria-current={inFirst ? undefined : "true"} onClick={() => setOpen(true)}>
          <List size={22} weight={inFirst ? "regular" : "bold"} aria-hidden />
          전체
          {behind > 0 && <b>{behind}</b>}
        </button>
      </nav>
      <Sheet open={open} onClose={() => setOpen(false)} title="전체">
        <div className={styles.menu}>
          <TabLinks now={now} counts={counts} onPick={() => setOpen(false)} />
          <Controls {...controls} />
        </div>
      </Sheet>
    </>
  );
}
