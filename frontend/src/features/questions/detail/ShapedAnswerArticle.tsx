"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { type RefObject, useId, useMemo } from "react";
import { GuideCases } from "@/features/guide/GuideCases";
import { GuideFigure } from "@/features/guide/GuideFigure";
import { guideHref } from "@/features/guide/guideLinks";
import { GuideWarnings } from "@/features/guide/GuideWarnings";
import { AskCopyBox, type GuideContact, OfficeCall } from "@/features/guide/OfficeCall";
import type { AnswerShape, QuestionDetail } from "@/shared/api/types";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SectionHead } from "@/shared/ui/SectionHead";
import { normalizeRich } from "../answerRich";
import { klasMenuById } from "../klasMenus";
import {
  AnswerAnnouncementBlock,
  announcementInsertIndex,
  hasAnnouncementContent,
  hasOutdatedContent,
} from "./AnswerAnnouncement";
import { AnswerStepsSection } from "./AnswerStepsSection";
import { NextStepLink } from "./NextStepLink";
import { ConflictCallButton } from "./OfficeSection";
import { LinkedNoticesSection, RelatedQuestionsSection } from "./RelatedSections";
import { DiffersParagraphs, renderTypographyText, RichInline } from "./RichText";
import { CollapsedSourcesSection } from "./SourcesSection";
import { BODY_PROSE, SECTION_DIVIDER, TWO_COL_GRID } from "./styles";

type ShapedData = AnswerShape & { contacts?: readonly GuideContact[] };

/** shape가 있는 답 화면. 왼쪽에 답, 데스크톱 오른쪽 360px에 다음 단계·공지·전화·근거. */
export function ShapedAnswerArticle({
  detail,
  shape,
  titleRef,
  onOpenNotice,
}: {
  detail: QuestionDetail;
  shape: ShapedData;
  titleRef: RefObject<HTMLHeadingElement | null>;
  onOpenNotice: (id: string) => void;
}) {
  const differsHeadingId = useId();
  const rich = useMemo(() => normalizeRich(detail), [detail]);
  const isConflict = !detail.sure;

  const sources = Array.isArray(detail.sources) ? detail.sources : [];
  const notices = Array.isArray(detail.notices) ? detail.notices : [];
  const related = Array.isArray(detail.related) ? detail.related : [];
  const contacts = Array.isArray(shape.contacts) ? shape.contacts : [];
  const checkedLabel = detail.checked_on?.trim() ? `${formatDotDate(detail.checked_on)} 확인` : "";

  const points = (Array.isArray(shape.points) ? shape.points : []).filter(
    (segs) => Array.isArray(segs) && segs.some(([text]) => text.trim()),
  );
  const warnings = Array.isArray(shape.warn) ? shape.warn : [];
  const steps = Array.isArray(shape.steps) ? shape.steps : [];
  const cases = Array.isArray(shape.cases) ? shape.cases : [];

  const hasSteps = steps.some(
    (step) =>
      (Boolean(step.klas) && Boolean(klasMenuById(step.klas))) ||
      (Array.isArray(step.text) && step.text.some(([text]) => text.trim())),
  );
  const hasFigure = Boolean(shape.figure && shape.figure.rows.length > 0);
  const hasWarn = warnings.some((segs) => Array.isArray(segs) && segs.some(([text]) => text.trim()));
  const hasCases = cases.some((item) => Boolean(item.if?.trim()));
  const hasDiffers = isConflict || rich.differs.length > 0;
  const hasAnnouncementBlock =
    hasAnnouncementContent(detail.announcement) || hasOutdatedContent(detail.outdated);
  const insertAt = announcementInsertIndex(detail.announcement, detail.outdated, points.length);
  const pointsBefore = hasAnnouncementBlock ? points.slice(0, insertAt) : points;
  const pointsAfter = hasAnnouncementBlock ? points.slice(insertAt) : [];
  const shortText = shape.short?.trim() ?? "";
  const contactsOnlyAnswer =
    contacts.length > 0 &&
    !hasFigure &&
    points.length === 0 &&
    !hasAnnouncementBlock &&
    !hasWarn &&
    !hasSteps &&
    !hasCases;

  const statusParts = [
    isConflict ? "자료가 서로 다름" : "",
    detail.past ? "지난 학기" : "",
    detail.revised ? "규정 개정됨" : "",
  ].filter(Boolean);

  const guide = detail.guide ?? null;
  const fallbackMeta = [...statusParts, detail.category?.trim() ?? ""].filter(Boolean);

  const renderReferenceItems = (slot: "m" | "d") => (
    <>
      <CollapsedSourcesSection
        key={`src-${slot}-${detail.id}`}
        sources={sources}
        checkedLabel={checkedLabel}
      />
      {/* 자료가 서로 다르면 전화 단추와 문의 내용 상자가 그 칸에 이미 있다 */}
      {!contactsOnlyAnswer && (
        <OfficeCall
          office={isConflict ? null : detail.office}
          contacts={contacts}
          ask={isConflict ? undefined : detail.ask}
        />
      )}
      <LinkedNoticesSection notices={notices} onOpenNotice={onOpenNotice} />
    </>
  );

  return (
    <div className={TWO_COL_GRID}>
      <div className="flex min-w-0 flex-col gap-9">
        <article className="flex flex-col gap-8">
          <header className="flex flex-col gap-1.5">
            {guide ? (
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <Link
                  href={guideHref(guide.theme, guide.id)}
                  className="pressable -mx-2 -my-2.5 inline-flex min-h-11 max-w-full items-center gap-1 rounded-[8px] px-2 text-[13px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral"
                >
                  <span className="min-w-0 break-keep [overflow-wrap:anywhere]">
                    {guide.theme_title}
                  </span>
                  <CaretRight size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
                  <span className="min-w-0 break-keep [overflow-wrap:anywhere]">{guide.tab}</span>
                </Link>
                {statusParts.length > 0 && (
                  <span className="text-[13px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle">
                    <MetaLine parts={statusParts} />
                  </span>
                )}
              </div>
            ) : (
              fallbackMeta.length > 0 && (
                <p className="text-[13px] font-semibold leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted">
                  <MetaLine parts={fallbackMeta} />
                </p>
              )
            )}

            <h1
              ref={titleRef}
              className={
                shortText
                  ? "break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral-muted text-balance [overflow-wrap:anywhere]"
                  : "mt-0.5 break-keep text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-balance [overflow-wrap:anywhere]"
              }
            >
              {detail.question}
            </h1>

            {shortText && (
              <p className="mt-0.5 break-keep text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral text-pretty [overflow-wrap:anywhere]">
                {renderTypographyText(shortText)}
              </p>
            )}
          </header>

          {hasFigure && <GuideFigure figure={shape.figure} />}

          {(points.length > 0 || hasAnnouncementBlock) && (
            <div className="flex flex-col gap-4">
              {pointsBefore.length > 0 && (
                <ul className="flex flex-col gap-3">
                  {pointsBefore.map((segs, idx) => (
                    <li key={idx} className={BODY_PROSE}>
                      <RichInline segments={segs} linkUrls />
                    </li>
                  ))}
                </ul>
              )}
              {hasAnnouncementBlock && (
                <AnswerAnnouncementBlock
                  key={detail.id}
                  announcement={detail.announcement}
                  outdated={detail.outdated}
                  onOpenNotice={onOpenNotice}
                />
              )}
              {pointsAfter.length > 0 && (
                <ul className="flex flex-col gap-3">
                  {pointsAfter.map((segs, idx) => (
                    <li key={idx} className={BODY_PROSE}>
                      <RichInline segments={segs} linkUrls />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {hasWarn && <GuideWarnings items={warnings} />}

          {/* 폰에서는 `다음` 단계가 방법(KLAS 그림)보다 위에 온다 */}
          {guide?.next && (
            <div className="xl:hidden">
              <NextStepLink guide={guide} />
            </div>
          )}

          {hasSteps && <AnswerStepsSection steps={steps} />}

          {hasCases && <GuideCases key={detail.id} items={cases} />}

          {hasDiffers && (
            <section
              aria-labelledby={differsHeadingId}
              className={`flex flex-col gap-3 ${SECTION_DIVIDER}`}
            >
              <SectionHead id={differsHeadingId} title="자료마다 다른 점" />
              {rich.differs.length > 0 && (
                <DiffersParagraphs lines={rich.differs} className={BODY_PROSE} />
              )}
              {isConflict && detail.office && <ConflictCallButton office={detail.office} />}
              {isConflict && <AskCopyBox ask={detail.ask} />}
            </section>
          )}

          {contactsOnlyAnswer && (
            <OfficeCall office={detail.office} contacts={contacts} ask={detail.ask} />
          )}
        </article>

        <div className="hidden xl:block">
          <RelatedQuestionsSection items={related} />
        </div>
      </div>

      {/* 1280px 미만: 근거 → 문의처 → 관련 공지 → 관련 질문 */}
      <div className="flex min-w-0 flex-col gap-8 xl:hidden">
        {renderReferenceItems("m")}
        <RelatedQuestionsSection items={related} />
      </div>

      {/* 1280px 이상 오른쪽 360px: 다음 단계 → 근거 → 문의처 → 관련 공지 */}
      <aside
        aria-label="참고 정보"
        className="hidden xl:sticky xl:top-6 xl:flex xl:min-w-0 xl:flex-col xl:gap-8"
      >
        <NextStepLink guide={guide} />
        {renderReferenceItems("d")}
      </aside>
    </div>
  );
}
