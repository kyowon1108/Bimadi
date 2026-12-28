"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { UpcomingSheet } from "@/features/notices/UpcomingSheet";
import { UpcomingTimeline, UpcomingTimelineSkeleton } from "@/features/notices/UpcomingTimeline";
import { useUpcomingWatches } from "@/features/notices/useUpcomingWatches";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { api } from "@/shared/api/client";
import type { NoticeScope, StudentProfile, UpcomingNoticeItem } from "@/shared/api/types";
import { upcomingMatchesFilters } from "./listParams";

/** 공지 > 예정 공지. 해마다 올라오지만 올해 아직 안 올라온 공지(usual)를 분류와 올린 곳에 맞춰 보여 준다. */
export function UpcomingTabResults({
  purpose = "all",
  scope = "all",
  department = "",
  colleges,
  needsDepartment = false,
  student,
}: {
  purpose?: string;
  scope?: NoticeScope;
  department?: string;
  colleges?: Record<string, string[]>;
  needsDepartment?: boolean;
  student?: StudentProfile | null;
}) {
  const [opened, setOpened] = useState<UpcomingNoticeItem | null>(null);
  const watches = useUpcomingWatches();
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["notices", "upcoming"],
    queryFn: api.getUpcomingNotices,
  });

  const items = useMemo(
    () =>
      (data?.items ?? []).filter(
        (item) =>
          item.kind === "usual" &&
          upcomingMatchesFilters(item, { purpose, scope, department, student, colleges }),
      ),
    [colleges, data?.items, department, purpose, scope, student],
  );

  if (isPending) {
    return <UpcomingTimelineSkeleton />;
  }

  if (isError && !data) {
    return (
      <StateMessage
        kind="error"
        title="예정 공지를 불러오지 못했어요"
        action={
          <button type="button" className={`${STATE_BUTTON} pressable`} onClick={() => refetch()}>
            다시 시도
          </button>
        }
      />
    );
  }

  if (needsDepartment) {
    return (
      <StateMessage
        kind="empty"
        title="아직 학과를 고르지 않았어요"
        action={
          <Link href="/me/" className={`${STATE_BUTTON} pressable`}>
            학과 고르기
          </Link>
        }
      />
    );
  }

  if (items.length === 0) {
    return <StateMessage kind="empty" title="예정 공지가 없어요" />;
  }

  return (
    <>
      <UpcomingTimeline
        items={items}
        student={student}
        isWatched={watches.isWatched}
        onSelect={setOpened}
        onToggleWatch={watches.toggle}
      />

      <UpcomingSheet
        item={opened}
        watched={opened ? watches.isWatched(opened.id) : false}
        onToggleWatch={watches.toggle}
        onClose={() => setOpened(null)}
      />
      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </>
  );
}
