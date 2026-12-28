"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { useId, useMemo } from "react";
import type {
  MergedSourceItem,
  NoticeDetail,
  NoticeSummary,
  PastNoticeItem,
} from "@/shared/api/types";
import { formatPosted, formatShortDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { PAGE_READ } from "@/shared/ui/page";
import { SectionHead } from "@/shared/ui/SectionHead";
import { factsCardSurface } from "../NoticeFacts";
import { NoticeRow } from "../NoticeRow";
import { OriginalRow } from "../OriginalRow";
import { PosterShelf } from "../PosterShelf";
import { PosterTile } from "../PosterTile";
import { sourceName } from "../sources";
import { upcomingBenefitLabel } from "../upcoming";
import { pastNoticeYear, PRESS_MOTION } from "./detailHelpers";

const SAME_SOURCE_LIMIT = 5;

/** 같은 글이 여러 게시판에 올라온 경우 출처 목록 */
export function MergedSourcesSection({
  mergedSources,
  sourceUrl,
  inDrawer,
}: {
  mergedSources: MergedSourceItem[];
  sourceUrl: string;
  inDrawer: boolean;
}) {
  const show =
    mergedSources.length >= 2 || mergedSources.some((s) => s.source_url !== sourceUrl);
  if (!show) return null;

  return (
    <section aria-label="올라온 곳" className={factsCardSurface(inDrawer)}>
      <h3 className="mb-2 text-[14px] font-bold leading-[20px] text-fg-neutral">올라온 곳</h3>
      <ul className="-mb-2 divide-y divide-stroke-neutral-muted">
        {mergedSources.map((src) => (
          <li key={src.notice_id}>
            <a
              href={src.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className={`-mx-2 flex min-h-12 items-center justify-between gap-3 rounded-[8px] px-2 py-2 text-[14px] font-medium text-fg-neutral hover:bg-layer-default ${PRESS_MOTION}`}
            >
              <span className="min-w-0 truncate">{src.board_label}</span>
              <span className="shrink-0 text-[13px] text-fg-neutral-muted tnum">
                {formatPosted(src.posted_at)}
              </span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** 해마다 올라온 지난 공고 묶음(최대 3건) */
export function PastNoticesSection({
  items,
  inDrawer,
}: {
  items: PastNoticeItem[];
  inDrawer: boolean;
}) {
  const valid = items.slice(0, 3);
  if (valid.length === 0) return null;

  return (
    <section aria-label="지난 공고" className={factsCardSurface(inDrawer)}>
      <h3 className="mb-2 text-[14px] font-bold leading-[20px] text-fg-neutral">지난 공고</h3>
      <ul className="-mb-2 divide-y divide-stroke-neutral-muted">
        {valid.map((item) => {
          const year = pastNoticeYear(item);
          const endsDay = item.ends_at?.slice(0, 10) ?? "";
          const endsLabel = /^\d{4}-\d{2}-\d{2}$/.test(endsDay)
            ? `~${formatShortDate(endsDay)}`
            : "";
          const benefitLabel = upcomingBenefitLabel(item.benefit_text, true);
          const hasMeta = Boolean(endsLabel || benefitLabel);
          return (
            <li key={item.id}>
              <OriginalRow
                href={item.source_url}
                label={year ? `${year} ${item.title}` : item.title}
                className="-mx-2 flex min-h-12 items-start gap-3 rounded-[8px] px-2 py-2.5"
                linkClassName={`hover:bg-layer-default ${PRESS_MOTION}`}
                icon={<ArrowSquareOut size={18} aria-hidden className="shrink-0 self-center text-fg-neutral-muted" />}
              >
                <span className="w-10 shrink-0 pt-0.5 text-[14px] font-bold leading-[20px] text-fg-neutral tnum">
                  {year}
                </span>
                <span className="min-w-0 flex-1">
                  <span
                    className={`block text-[14px] font-medium leading-[20px] text-fg-neutral ${
                      hasMeta ? "truncate" : "break-keep [overflow-wrap:anywhere]"
                    }`}
                  >
                    {item.title}
                  </span>
                  {hasMeta && (
                    <span className="relative mt-0.5 block truncate text-[13px] leading-[18px] text-fg-neutral-muted tnum">
                      <MetaLine
                        parts={[endsLabel, { text: benefitLabel, tone: "font-semibold text-fg-neutral" }]}
                        oneLine
                      />
                    </span>
                  )}
                </span>
              </OriginalRow>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** 비슷한 공지(PosterShelf + PosterTile)와 같은 곳에서 올린 공지(NoticeRow 5줄). */
export function RelatedShelvesSection({
  detail,
  similar,
  sameSource,
  standalone,
  onSelectRelated,
}: {
  detail: NoticeDetail;
  similar: NoticeSummary[];
  sameSource: NoticeSummary[];
  standalone: boolean;
  onSelectRelated?: (id: string) => void;
}) {
  const similarId = useId();
  const sameSourceId = useId();
  const sameSourceRows = useMemo(() => sameSource.slice(0, SAME_SOURCE_LIMIT), [sameSource]);

  if (similar.length === 0 && sameSourceRows.length === 0) return null;

  const srcName = sourceName(detail);
  const similarHref = detail.purpose ? `/list/?purpose=${encodeURIComponent(detail.purpose)}` : "/list/";
  const sameSourceHref = detail.college
    ? detail.department
      ? `/list/?scope=dept&department=${encodeURIComponent(detail.department)}`
      : `/list/?scope=college&department=${encodeURIComponent(detail.college)}`
    : srcName
      ? `/list/?q=${encodeURIComponent(srcName)}`
      : "/list/";

  return (
    <div className={standalone ? "mt-2 flex flex-col gap-9" : "mt-4 flex flex-col gap-7"}>
      {similar.length > 0 && (
        <section aria-labelledby={similarId} className="border-t border-stroke-neutral-muted pt-6">
          <SectionHead id={similarId} title="비슷한 공지" href={similarHref} />
          <div
            className={
              standalone
                ? "-mx-5 mt-2 md:-mx-10"
                : "-mx-4 mt-2 [&_ul]:!scroll-px-4 [&_ul]:!px-4"
            }
          >
            <PosterShelf label="비슷한 공지">
              {similar.map((n) => (
                <li key={n.id}>
                  <PosterTile notice={n} onOpen={onSelectRelated} />
                </li>
              ))}
            </PosterShelf>
          </div>
        </section>
      )}

      {sameSourceRows.length > 0 && (
        <section
          aria-labelledby={sameSourceId}
          className={`border-t border-stroke-neutral-muted pt-6 ${standalone ? PAGE_READ : ""}`}
        >
          <SectionHead
            id={sameSourceId}
            title={srcName ? `${srcName}의 다른 공지` : "같은 곳에서 올린 공지"}
            href={sameSourceHref}
          />
          <div className="mt-1">
            {sameSourceRows.map((n) => (
              <NoticeRow key={n.id} notice={n} onOpen={onSelectRelated} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
