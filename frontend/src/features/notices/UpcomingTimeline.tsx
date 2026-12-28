"use client";

import { CaretDown } from "@phosphor-icons/react";
import { type ReactNode, useId, useMemo, useState } from "react";
import type { StudentProfile, UpcomingNoticeItem } from "@/shared/api/types";
import { BUTTON_TEXT } from "@/shared/ui/buttons";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import type { Still } from "./sources";
import { UPCOMING_THUMB, UpcomingRow } from "./UpcomingRow";
import { groupUpcomingByWhen, type UpcomingGroup, upcomingMascots } from "./upcoming";

/** 한 때에 처음부터 보이는 수. 나머지는 눌러서 편다. */
const SHOWN = 3;
const ROWS = "grid grid-cols-1 gap-x-8 md:grid-cols-2 xl:grid-cols-3";

/** 왼쪽 선 위의 점 하나와 그때 열리는 것들. 데스크톱에서는 때가 선 왼쪽에 선다. */
function TimelineStop({ heading, children }: { heading: ReactNode; children: ReactNode }) {
  return (
    <section className="group/stop relative pb-7 pl-6 last:pb-0 lg:grid lg:grid-cols-[6.5rem_minmax(0,1fr)] lg:gap-x-12 lg:pl-0">
      <span
        aria-hidden
        className="absolute bottom-0 left-[3.5px] top-3 border-l border-dashed border-stroke-neutral-weak group-last/stop:hidden lg:left-[7.95rem]"
      />
      <span
        aria-hidden
        className="absolute left-0 top-[7px] size-2 rounded-full bg-fg-neutral-subtle lg:left-[7.72rem]"
      />
      {heading}
      <div className="min-w-0 max-lg:mt-1 lg:-mt-2">{children}</div>
    </section>
  );
}

const HEADING = "text-[15px] font-bold leading-[1.4] tracking-[-0.015em] text-fg-neutral tnum";

function Stop({
  group,
  stills,
  renderRow,
}: {
  group: UpcomingGroup;
  stills: Map<string, Still>;
  renderRow: (item: UpcomingNoticeItem, still: Still) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const more = group.items.length - SHOWN;
  const shown = open ? group.items : group.items.slice(0, SHOWN);
  return (
    <TimelineStop heading={<h2 className={HEADING}>{group.label}</h2>}>
      <ul id={listId} className={ROWS}>
        {shown.map((item) => {
          const still = stills.get(item.id);
          return (
            <li key={item.id} className="min-w-0">
              {still && renderRow(item, still)}
            </li>
          );
        })}
      </ul>
      {more > 0 && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          aria-label={open ? `${group.label} 접기` : `${group.label} ${more}개 더 보기`}
          onClick={() => setOpen(!open)}
          className={`${BUTTON_TEXT} pressable -ml-2 gap-1`}
        >
          {open ? "접기" : `${more}개 더`}
          <CaretDown
            size={14}
            weight="bold"
            aria-hidden
            className={`transition-transform motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
          />
        </button>
      )}
    </TimelineStop>
  );
}

/** 해마다 올라오는 공지를 열릴 때 순서로 잇는다. */
export function UpcomingTimeline({
  items,
  student,
  isWatched,
  onSelect,
  onToggleWatch,
}: {
  items: UpcomingNoticeItem[];
  student?: StudentProfile | null;
  isWatched: (id: string) => boolean;
  onSelect: (item: UpcomingNoticeItem) => void;
  onToggleWatch: (id: string) => void;
}) {
  const groups = useMemo(() => groupUpcomingByWhen(items, student), [items, student]);
  const stills = useMemo(() => upcomingMascots(groups.flatMap((g) => g.items)), [groups]);
  return (
    <div className="pt-3">
      {groups.map((group) => (
        <Stop
          key={group.label}
          group={group}
          stills={stills}
          renderRow={(item, still) => (
            <UpcomingRow
              item={item}
              still={still}
              watched={isWatched(item.id)}
              onSelect={onSelect}
              onToggleWatch={onToggleWatch}
            />
          )}
        />
      ))}
    </div>
  );
}

const SKELETON_STOPS = [
  [0, 1],
  [0],
] as const;

export function UpcomingTimelineSkeleton() {
  return (
    <SkeletonGroup label="예정 공지 불러오는 중" className="pt-3">
      {SKELETON_STOPS.map((rows, stop) => (
        <TimelineStop
          key={stop}
          heading={
            <div className="flex h-[21px] w-40 items-center">
              <Skeleton className={`h-4 ${SKELETON_W.short}`} />
            </div>
          }
        >
          <div className={ROWS}>
            {rows.map((row) => (
              <div key={row} className="flex min-h-[72px] items-center gap-3 py-2">
                <Skeleton className={`${UPCOMING_THUMB} !rounded-[8px]`} />
                <div className="min-w-0 flex-1">
                  <div className="flex h-[20px] items-center">
                    <Skeleton className={`h-4 ${SKELETON_W.long}`} />
                  </div>
                  <div className="mt-0.5 flex h-[18px] items-center">
                    <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </TimelineStop>
      ))}
    </SkeletonGroup>
  );
}
