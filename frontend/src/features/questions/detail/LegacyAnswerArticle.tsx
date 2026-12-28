"use client";

import { type RefObject, useId, useMemo } from "react";
import { AskCopyBox } from "@/features/guide/OfficeCall";
import type { QuestionDetail } from "@/shared/api/types";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SectionHead } from "@/shared/ui/SectionHead";
import { hasBoldSegment, isTitleOnlyConclusion, normalizeRich, segmentsText } from "../answerRich";
import { klasMenusFor } from "../klasMenus";
import { sanitizeTel } from "../questionLinks";
import {
  AnswerAnnouncementBlock,
  announcementInsertIndex,
  hasAnnouncementContent,
  hasOutdatedContent,
} from "./AnswerAnnouncement";
import { ConditionsSection } from "./ConditionsSection";
import { HowToSection } from "./HowToSection";
import { ConflictCallButton, OfficeSection } from "./OfficeSection";
import { LinkedNoticesSection, RelatedQuestionsSection } from "./RelatedSections";
import { DiffersParagraphs, ParagraphBlocks, RichInline } from "./RichText";
import { SourcesSection } from "./SourcesSection";
import { BODY_PROSE, SECTION_DIVIDER, TWO_COL_GRID } from "./styles";

const LONG_CONCLUSION_CHARS = 48;
const VERY_LONG_CONCLUSION_CHARS = 72;

/** shape가 아직 없는 예전 답 본문 화면. */
export function LegacyAnswerArticle({
  detail,
  titleRef,
  onOpenNotice,
}: {
  detail: QuestionDetail;
  titleRef: RefObject<HTMLHeadingElement | null>;
  onOpenNotice: (id: string) => void;
}) {
  const conditionsHeadingId = useId();
  const howToHeadingId = useId();
  const differsHeadingId = useId();

  const rich = useMemo(() => normalizeRich(detail), [detail]);
  const isConflict = !detail.sure;
  const conclusionPlain = segmentsText(rich.conclusion).trim();
  const conclusionChars = Array.from(conclusionPlain).length;
  const conclusionHasBold = hasBoldSegment(rich.conclusion);
  const titleOnlyConclusion =
    !isConflict && isTitleOnlyConclusion(rich.conclusion) && rich.paragraphs.length > 0;
  const promoteQuestion = isConflict ? rich.differs.length === 0 : !conclusionPlain;
  const hasAnnouncementBlock =
    hasAnnouncementContent(detail.announcement) || hasOutdatedContent(detail.outdated);
  const insertAt = announcementInsertIndex(detail.announcement, detail.outdated, rich.paragraphs.length);
  const paragraphsBefore = hasAnnouncementBlock ? rich.paragraphs.slice(0, insertAt) : rich.paragraphs;
  const paragraphsAfter = hasAnnouncementBlock ? rich.paragraphs.slice(insertAt) : [];

  const sources = Array.isArray(detail.sources) ? detail.sources : [];
  const validSourceCount = sources.filter(
    (s) => s && typeof s.title === "string" && s.title.trim().length > 0,
  ).length;
  const notices = Array.isArray(detail.notices) ? detail.notices : [];
  const related = Array.isArray(detail.related) ? detail.related : [];
  const checkedLabel = detail.checked_on?.trim() ? `${formatDotDate(detail.checked_on)} 확인` : "";

  const hasOffice = Boolean(detail.office?.name?.trim() || sanitizeTel(detail.office?.tel || ""));
  const showCheckedOnOffice = !isConflict && hasOffice;
  const showCheckedOnSources = !showCheckedOnOffice && validSourceCount > 0;
  const showStandaloneChecked =
    !showCheckedOnOffice && !showCheckedOnSources && Boolean(checkedLabel);

  const metaParts = [
    isConflict ? "자료가 서로 다름" : "",
    detail.past ? "지난 학기" : "",
    detail.revised ? "규정 개정됨" : "",
    detail.category?.trim() ?? "",
  ].filter(Boolean);

  // 답(결론)은 길이에 따라 24px / 20px / 16px 굵게로 맞춘다.
  const conclusionClass = titleOnlyConclusion
    ? "break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral-muted text-pretty [overflow-wrap:anywhere]"
    : conclusionChars > VERY_LONG_CONCLUSION_CHARS
      ? "break-keep text-[16px] font-bold leading-[1.55] tracking-[-0.015em] text-fg-neutral text-pretty [overflow-wrap:anywhere]"
      : conclusionChars > LONG_CONCLUSION_CHARS
        ? conclusionHasBold
          ? "break-keep text-[20px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral text-pretty [overflow-wrap:anywhere]"
          : "break-keep text-[20px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-pretty [overflow-wrap:anywhere]"
        : conclusionHasBold
          ? "break-keep text-[24px] font-semibold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-pretty [overflow-wrap:anywhere]"
          : "break-keep text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-pretty [overflow-wrap:anywhere]";

  const mainArticle = (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-2">
        {metaParts.length > 0 && (
          <p className="text-[13px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted">
            <MetaLine parts={metaParts} />
          </p>
        )}

        <h1
          ref={titleRef}
          className={
            promoteQuestion
              ? "mt-0.5 break-keep text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-balance [overflow-wrap:anywhere]"
              : "break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral-muted text-balance [overflow-wrap:anywhere]"
          }
        >
          {detail.question}
        </h1>

        {isConflict ? (
          <div className="flex flex-col gap-3 pt-1">
            {rich.differs.length > 0 && <DiffersParagraphs lines={rich.differs} />}
            {detail.office && <ConflictCallButton office={detail.office} />}
            <AskCopyBox ask={detail.ask} />
          </div>
        ) : (
          conclusionPlain && (
            <p className={conclusionClass}>
              <RichInline segments={rich.conclusion} linkUrls />
            </p>
          )
        )}
      </header>

      {isConflict ? (
        (conclusionPlain || rich.paragraphs.length > 0 || hasAnnouncementBlock) && (
          <div className={`flex flex-col gap-4 ${SECTION_DIVIDER}`}>
            {(conclusionPlain || paragraphsBefore.length > 0) && (
              <div className="flex flex-col gap-3">
                {conclusionPlain && (
                  <p
                    className={
                      conclusionHasBold
                        ? BODY_PROSE
                        : "break-keep text-[16px] font-semibold leading-[1.6] text-fg-neutral text-pretty [overflow-wrap:anywhere]"
                    }
                  >
                    <RichInline segments={rich.conclusion} linkUrls />
                  </p>
                )}
                {paragraphsBefore.length > 0 && <ParagraphBlocks paragraphs={paragraphsBefore} />}
              </div>
            )}
            {hasAnnouncementBlock && (
              <AnswerAnnouncementBlock
                key={detail.id}
                announcement={detail.announcement}
                outdated={detail.outdated}
                onOpenNotice={onOpenNotice}
              />
            )}
            {paragraphsAfter.length > 0 && (
              <div className="flex flex-col gap-3">
                <ParagraphBlocks paragraphs={paragraphsAfter} />
              </div>
            )}
          </div>
        )
      ) : (
        (rich.paragraphs.length > 0 || hasAnnouncementBlock) && (
          <div className="flex flex-col gap-4">
            {paragraphsBefore.length > 0 && (
              <div className="flex flex-col gap-3">
                <ParagraphBlocks
                  paragraphs={paragraphsBefore}
                  promoteFirstBlock={titleOnlyConclusion}
                />
              </div>
            )}
            {hasAnnouncementBlock && (
              <AnswerAnnouncementBlock
                key={detail.id}
                announcement={detail.announcement}
                outdated={detail.outdated}
                onOpenNotice={onOpenNotice}
              />
            )}
            {paragraphsAfter.length > 0 && (
              <div className="flex flex-col gap-3">
                <ParagraphBlocks
                  paragraphs={paragraphsAfter}
                  promoteFirstBlock={titleOnlyConclusion && paragraphsBefore.length === 0}
                />
              </div>
            )}
          </div>
        )
      )}

      {rich.conditions.length > 0 && (
        <ConditionsSection
          key={detail.id}
          conditions={rich.conditions}
          headingId={conditionsHeadingId}
        />
      )}

      {rich.howTo.length > 0 && (
        <HowToSection
          lines={rich.howTo}
          headingId={howToHeadingId}
          menus={klasMenusFor(detail.id, detail.how_to ?? "")}
        />
      )}

      {!isConflict && rich.differs.length > 0 && (
        <section aria-labelledby={differsHeadingId} className={`flex flex-col gap-2 ${SECTION_DIVIDER}`}>
          <SectionHead id={differsHeadingId} title="자료마다 다른 점" />
          <DiffersParagraphs lines={rich.differs} className={BODY_PROSE} />
        </section>
      )}
    </article>
  );

  return (
    <div className={TWO_COL_GRID}>
      <div className="flex min-w-0 flex-col gap-9">
        {mainArticle}
        {notices.length > 0 && (
          <div className="hidden xl:block">
            <LinkedNoticesSection notices={notices} onOpenNotice={onOpenNotice} />
          </div>
        )}
      </div>

      {/* 1280px 미만: 근거 → 문의처 → 관련 공지 → 관련 질문 */}
      <div className="flex min-w-0 flex-col gap-9 xl:hidden">
        <SourcesSection
          key={`src-m-${detail.id}`}
          sources={sources}
          checkedLabel={showCheckedOnSources ? checkedLabel : undefined}
        />
        {!isConflict && (
          <OfficeSection
            office={detail.office}
            checkedLabel={showCheckedOnOffice ? checkedLabel : ""}
            ask={detail.ask}
          />
        )}
        {showStandaloneChecked && (
          <p className="text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle tnum">
            {checkedLabel}
          </p>
        )}
        <LinkedNoticesSection notices={notices} onOpenNotice={onOpenNotice} />
        <RelatedQuestionsSection items={related} />
      </div>

      {/* 1280px 이상 오른쪽 열: 근거 → 문의처 → 관련 질문 */}
      <aside
        aria-label="참고 정보"
        className="hidden xl:sticky xl:top-6 xl:flex xl:min-w-0 xl:flex-col xl:gap-9"
      >
        <SourcesSection
          key={`src-d-${detail.id}`}
          sources={sources}
          checkedLabel={showCheckedOnSources ? checkedLabel : undefined}
        />
        {!isConflict && (
          <OfficeSection
            office={detail.office}
            checkedLabel={showCheckedOnOffice ? checkedLabel : ""}
            ask={detail.ask}
          />
        )}
        {showStandaloneChecked && (
          <p className="text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle tnum">
            {checkedLabel}
          </p>
        )}
        <RelatedQuestionsSection items={related} />
      </aside>
    </div>
  );
}
