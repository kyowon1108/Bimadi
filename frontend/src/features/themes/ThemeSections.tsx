"use client";

import { CaretDown, CaretUp } from "@phosphor-icons/react";
import Link from "next/link";
import { useId } from "react";
import { NoticeRow } from "@/features/notices/NoticeRow";
import type { Still } from "@/features/notices/sources";
import { UpcomingRow } from "@/features/notices/UpcomingRow";
import { upcomingMascots } from "@/features/notices/upcoming";
import { questionHref } from "@/features/questions/questionLinks";
import type { NoticeSummary, UpcomingNoticeItem } from "@/shared/api/types";
import { ListRow, ListSection } from "@/shared/ui/List";
import { SectionHead } from "@/shared/ui/SectionHead";
import type { ThemeDateItem, ThemeQuestionGroup } from "./themeApi";
import { formatThemeDateCompact, themeDateScheduleHref } from "./themeMeta";

const GROUP_FOLD_LIMIT = 5;

/** 주제 화면 > 신청할 공지. NoticeRow(thumb)를 쓴다. */
export function ThemeNoticesSection({
  notices,
  activeNoticeId,
  onOpenNotice,
}: {
  notices: NoticeSummary[];
  activeNoticeId: string | null;
  onOpenNotice: (id: string) => void;
}) {
  const headingId = useId();
  if (notices.length === 0) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="신청할 공지" count={notices.length} />
      <div>
        {notices.map((notice) => (
          <NoticeRow
            key={notice.id}
            notice={notice}
            thumb
            selected={activeNoticeId === notice.id}
            onOpen={onOpenNotice}
          />
        ))}
      </div>
    </section>
  );
}

/** 주제 화면 > 날짜. 왼쪽에 짧은 날짜, 오른쪽에 일정 이름을 한 줄로 놓는다. */
export function ThemeDatesSection({ dates }: { dates: ThemeDateItem[] }) {
  const headingId = useId();
  const items = dates.slice(0, 3);
  if (items.length === 0) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="날짜" />
      <div className="divide-y divide-stroke-neutral-muted">
        {items.map((item, idx) => {
          const span = formatThemeDateCompact(item);
          return (
            <div key={`${item.name}-${item.starts_on}-${idx}`}>
              <Link
                href={themeDateScheduleHref(item)}
                className="-mx-3 flex min-h-[52px] w-[calc(100%+24px)] items-baseline gap-4 rounded-[8px] px-3 py-3.5 text-start transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 motion-reduce:transition-none"
              >
                {span && (
                  <span className="w-[6.5rem] max-w-[38%] shrink-0 text-[13px] leading-[1.45] text-fg-neutral-muted tnum">
                    {span}
                  </span>
                )}
                <span className="min-w-0 flex-1 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  {item.name}
                </span>
              </Link>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** 주제 화면 > 질문. 묶음(label)마다 13px 소제목과 다섯 줄, 나머지는 `더 보기`로 편다. */
export function ThemeQuestionsSection({
  groups,
  expandedGroups,
  onToggleGroup,
}: {
  groups: ThemeQuestionGroup[];
  expandedGroups: Readonly<Record<string, boolean>>;
  onToggleGroup: (key: string) => void;
}) {
  const headingId = useId();
  const validGroups = groups.filter((g) => Array.isArray(g.items) && g.items.length > 0);
  const totalCount = validGroups.reduce((sum, g) => sum + g.items.length, 0);
  if (totalCount === 0) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="질문" count={totalCount} />
      <div className="flex flex-col gap-4">
        {validGroups.map((group, idx) => {
          const label = group.label?.trim() ?? "";
          const groupKey = `${idx}:${label}`;
          const expanded = Boolean(expandedGroups[groupKey]);
          const canFold = group.items.length > GROUP_FOLD_LIMIT;
          const visible = canFold && !expanded ? group.items.slice(0, GROUP_FOLD_LIMIT) : group.items;

          return (
            <div key={groupKey}>
              {label && (
                <h3 className="pb-1 pt-2 text-[13px] font-semibold leading-[1.4] text-fg-neutral-subtle">
                  {label}
                </h3>
              )}
              <div className="divide-y divide-stroke-neutral-muted">
                {visible.map((item) => (
                  <ListRow
                    key={item.id}
                    href={questionHref(item.id)}
                    title={item.question}
                    description={item.past ? "지난 학기" : undefined}
                  />
                ))}
                {canFold && (
                  <div>
                    <button
                      type="button"
                      aria-expanded={expanded}
                      aria-label={label ? `${label} ${expanded ? "접기" : "더 보기"}` : undefined}
                      onClick={() => onToggleGroup(groupKey)}
                      className="-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-center gap-1.5 rounded-[8px] px-3 py-3 text-[15px] font-semibold leading-[1.4] text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral active:bg-layer-fill-pressed focus-visible:-outline-offset-2"
                    >
                      {expanded ? (
                        <>
                          <span>접기</span>
                          <CaretUp size={15} weight="bold" aria-hidden />
                        </>
                      ) : (
                        <>
                          <span>더 보기</span>
                          <CaretDown size={15} weight="bold" aria-hidden />
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** 주제 화면 > 예정 공지. */
export function ThemeComingSection({
  items,
  isWatched,
  onSelect,
  onToggleWatch,
}: {
  items: UpcomingNoticeItem[];
  isWatched: (id: string) => boolean;
  onSelect: (item: UpcomingNoticeItem) => void;
  onToggleWatch: (id: string) => void;
}) {
  if (items.length === 0) return null;
  const stills = upcomingMascots(items);

  return (
    <ListSection title="예정 공지">
      {items.map((item) => (
        <UpcomingRow
          key={item.id}
          item={item}
          still={stills.get(item.id) as Still}
          showWhen
          watched={isWatched(item.id)}
          onSelect={onSelect}
          onToggleWatch={onToggleWatch}
        />
      ))}
    </ListSection>
  );
}
