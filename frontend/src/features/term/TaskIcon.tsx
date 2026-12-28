"use client";

import { Bell } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useUpcomingWatches } from "@/features/notices/useUpcomingWatches";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import type { TermTask } from "@/shared/api/types";

function IconButton({ label, on, onPress, children }: { label: string; on: boolean; onPress: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={label}
      title={label}
      onClick={onPress}
      className="group/icon -mr-2.5 inline-flex h-11 w-11 shrink-0 items-center justify-center [-webkit-tap-highlight-color:transparent]"
    >
      <span
        className={`inline-flex h-9 w-9 items-center justify-center rounded-full transition-[background-color,color,transform] duration-150 ease-out group-hover/icon:bg-layer-fill group-active/icon:scale-95 motion-reduce:transition-none ${
          on ? "text-fg-brand" : "text-fg-neutral-muted"
        }`}
      >
        {children}
      </span>
    </button>
  );
}

/** 아직 공지가 없는 일의 종. 올라오면 알린다. */
function OpeningBell({ name, id }: { name: string; id: string }) {
  const watches = useUpcomingWatches();
  const on = watches.isWatched(id);
  return (
    <>
      <IconButton label={on ? `${name} 알림 끄기` : `${name} 알림 받기`} on={on} onPress={() => watches.toggle(id)}>
        <Bell size={20} weight={on ? "fill" : "regular"} aria-hidden />
      </IconButton>
      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </>
  );
}

/** 줄 오른쪽의 종. 아직 올라오지 않은 공지를 기다리는 일에만 보인다. */
export function TaskIcon({ task }: { task: TermTask }) {
  if (task.standing === "finished" || task.bell?.kind !== "watch") return null;
  return <OpeningBell name={task.title} id={task.bell.id} />;
}
