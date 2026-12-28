"use client";

import Link from "next/link";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import type { NoticeSummary, UpcomingNoticeItem } from "@/shared/api/types";
import { PAGE_READ } from "@/shared/ui/page";
import type { ThemeDetailResponse } from "./themeApi";
import { THEME_TWO_COL_GRID } from "./ThemeDetailSkeleton";
import {
  ThemeComingSection,
  ThemeDatesSection,
  ThemeNoticesSection,
  ThemeQuestionsSection,
} from "./ThemeSections";

/** 상황 탭이 없는 주제의 본문 배치. 한 열로 끝낼지 두 열로 나눌지 정한다. */
export function ThemeDetailLayout({
  detail,
  notices,
  activeNoticeId,
  onOpenNotice,
  expandedGroups,
  onToggleGroup,
  isWatched,
  onSelectUpcoming,
  onToggleWatch,
}: {
  detail: ThemeDetailResponse;
  notices: NoticeSummary[];
  activeNoticeId: string | null;
  onOpenNotice: (id: string) => void;
  expandedGroups: Readonly<Record<string, boolean>>;
  onToggleGroup: (key: string) => void;
  isWatched: (id: string) => boolean;
  onSelectUpcoming: (item: UpcomingNoticeItem) => void;
  onToggleWatch: (id: string) => void;
}) {
  const questionGroups = Array.isArray(detail.questions) ? detail.questions : [];
  const dates = Array.isArray(detail.dates) ? detail.dates.slice(0, 3) : [];
  const coming = Array.isArray(detail.coming) ? detail.coming : [];

  const hasNotices = notices.length > 0;
  const hasQuestions = questionGroups.some((g) => Array.isArray(g.items) && g.items.length > 0);
  const hasDates = dates.length > 0;
  const hasComing = coming.length > 0;

  if (!hasNotices && !hasQuestions && !hasDates && !hasComing) {
    return (
      <StateMessage
        kind="empty"
        title="지금 볼 공지가 없어요"
        action={
          <Link href="/list/" className={`${STATE_BUTTON} pressable`}>
            전체 공지
          </Link>
        }
      />
    );
  }

  const noticesBlock = hasNotices ? (
    <ThemeNoticesSection
      notices={notices}
      activeNoticeId={activeNoticeId}
      onOpenNotice={onOpenNotice}
    />
  ) : null;
  const datesBlock = hasDates ? <ThemeDatesSection dates={dates} /> : null;
  const questionsBlock = hasQuestions ? (
    <ThemeQuestionsSection
      groups={questionGroups}
      expandedGroups={expandedGroups}
      onToggleGroup={onToggleGroup}
    />
  ) : null;
  const comingBlock = hasComing ? (
    <ThemeComingSection
      items={coming}
      isWatched={isWatched}
      onSelect={onSelectUpcoming}
      onToggleWatch={onToggleWatch}
    />
  ) : null;

  const noticesFirst = Boolean(detail.notices_first);
  const hasRightCol = noticesFirst
    ? (hasNotices || hasQuestions) && (hasDates || hasComing)
    : hasQuestions && (hasDates || hasNotices || hasComing);

  if (!hasRightCol) {
    return (
      <div className={`${PAGE_READ} flex flex-col gap-9`}>
        {noticesFirst ? (
          <>
            {noticesBlock}
            {datesBlock}
            {questionsBlock}
          </>
        ) : (
          <>
            {datesBlock}
            {questionsBlock}
            {noticesBlock}
          </>
        )}
        {comingBlock}
      </div>
    );
  }

  return (
    <>
      <div className="flex flex-col gap-9 xl:hidden">
        {noticesFirst ? (
          <>
            {noticesBlock}
            {datesBlock}
            {questionsBlock}
            {comingBlock}
          </>
        ) : (
          <>
            {datesBlock}
            {questionsBlock}
            {noticesBlock}
            {comingBlock}
          </>
        )}
      </div>

      <div className={THEME_TWO_COL_GRID}>
        <div className="flex min-w-0 flex-col gap-9">
          {noticesFirst ? (
            <>
              {noticesBlock}
              {questionsBlock}
            </>
          ) : (
            questionsBlock
          )}
        </div>

        <aside
          aria-label="날짜와 안내"
          className="xl:sticky xl:top-6 xl:flex xl:min-w-0 xl:flex-col xl:gap-9"
        >
          {datesBlock}
          {!noticesFirst && noticesBlock}
          {comingBlock}
        </aside>
      </div>
    </>
  );
}
