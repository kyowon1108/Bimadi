"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { api } from "@/shared/api/client";
import type { StudentProfile, UpcomingNoticeItem } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { groupUpcomingByWhen, upcomingMascots } from "./upcoming";
import { UpcomingRow } from "./UpcomingRow";
import { UpcomingSheet } from "./UpcomingSheet";
import { useUpcomingWatches } from "./useUpcomingWatches";

const SHOWN = 3;

/** 홈의 예정 공지. 해마다 올라오던 것 가운데 가장 먼저 올라올 셋. 없으면 칸도 없다. */
export function ComingSoon({ student, className }: { student?: StudentProfile | null; className: string }) {
  const [opened, setOpened] = useState<UpcomingNoticeItem | null>(null);
  const watches = useUpcomingWatches();
  const { data } = useQuery({ queryKey: ["notices", "upcoming"], queryFn: api.getUpcomingNotices });
  const items = useMemo(() => {
    const usual = (data?.items ?? []).filter((item) => item.kind === "usual");
    return groupUpcomingByWhen(usual, student)
      .flatMap((group) => group.items)
      .slice(0, SHOWN);
  }, [data?.items, student]);
  const stills = useMemo(() => upcomingMascots(items), [items]);
  if (items.length === 0) return null;

  return (
    <section aria-labelledby="coming" className={className}>
      <SectionHead id="coming" title="예정 공지" href="/list/?view=upcoming" />
      <ul className="divide-y divide-stroke-neutral-muted">
        {items.map((item) => {
          const still = stills.get(item.id);
          return (
            <li key={item.id} className="min-w-0 py-1.5">
              {still && (
                <UpcomingRow
                  item={item}
                  still={still}
                  showWhen
                  watched={watches.isWatched(item.id)}
                  onSelect={setOpened}
                  onToggleWatch={watches.toggle}
                />
              )}
            </li>
          );
        })}
      </ul>
      <UpcomingSheet
        item={opened}
        watched={opened ? watches.isWatched(opened.id) : false}
        onToggleWatch={watches.toggle}
        onClose={() => setOpened(null)}
      />
      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </section>
  );
}
