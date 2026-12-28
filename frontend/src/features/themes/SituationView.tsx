"use client";

import { useMemo, useState } from "react";
import { useSeoulToday } from "@/app/list/useSeoulToday";
import {
  GuideCases,
  GuideFigure,
  GuideSteps,
  GuideWarnings,
  OfficeCall,
} from "@/features/guide";
import type { GuideSituation, RichSegment } from "@/features/guide/types";
import type { NoticeSummary, UpcomingNoticeItem } from "@/shared/api/types";
import { PAGE_READ } from "@/shared/ui/page";
import { TextTabs, type TextTab } from "@/shared/ui/TextTabs";
import { SituationActions } from "./SituationActions";
import { SituationAlert } from "./SituationAlert";
import { SituationHero } from "./SituationHero";
import { heroNoticeHiddenByButton } from "./situationModel";
import { MoreQuestionsSection, RelatedNoticesSection } from "./SituationSections";
import { THEME_TWO_COL_GRID } from "./ThemeDetailSkeleton";
import { ThemeComingSection } from "./ThemeSections";

function hasWarningText(items: readonly RichSegment[][] | undefined): boolean {
  return Boolean(
    items?.some((segs) => Array.isArray(segs) && segs.some(([text]) => text.trim())),
  );
}

/** 상황별 가이드 화면. 대표 날짜와 단추 아래에 돌이킬 수 없는 주의(`first_warn`)를 먼저 둔다. */
export function SituationView({
  themeTitle,
  situations,
  activeSituation,
  onSelectSituation,
  notices,
  coming,
  activeNoticeId,
  onOpenNotice,
  isWatched,
  onSelectUpcoming,
  onToggleWatch,
}: {
  themeTitle: string;
  situations: readonly GuideSituation[];
  activeSituation: GuideSituation;
  onSelectSituation: (id: string) => void;
  notices: readonly NoticeSummary[];
  coming: readonly UpcomingNoticeItem[];
  activeNoticeId: string | null;
  onOpenNotice: (id: string) => void;
  isWatched: (id: string) => boolean;
  onSelectUpcoming: (item: UpcomingNoticeItem) => void;
  onToggleWatch: (id: string) => void;
}) {
  const today = useSeoulToday();
  const [expandedNoticesByCase, setExpandedNoticesByCase] = useState<Record<string, boolean>>({});
  const [expandedQuestionsByCase, setExpandedQuestionsByCase] = useState<Record<string, boolean>>({});

  const tabs: TextTab<string>[] = useMemo(
    () => situations.map((s) => ({ id: s.id, label: s.tab })),
    [situations],
  );

  // 단추 자리에 `공지 보기`가 있을 때만 아래 목록에서 뺀다
  const openedByButton = heroNoticeHiddenByButton(activeSituation);
  const relatedNotices = useMemo(() => {
    const ids = new Set(activeSituation.notice_ids);
    return notices.filter((n) => ids.has(n.id) && n.id !== openedByButton);
  }, [activeSituation.notice_ids, openedByButton, notices]);
  const relatedComing = useMemo(() => {
    const ids = new Set(activeSituation.coming_ids);
    return coming.filter((item) => ids.has(item.id));
  }, [activeSituation.coming_ids, coming]);

  const caseKey = activeSituation.id;
  const noticesExpanded = Boolean(expandedNoticesByCase[caseKey]);
  const questionsExpanded = Boolean(expandedQuestionsByCase[caseKey]);

  const toggleNotices = () =>
    setExpandedNoticesByCase((prev) => ({ ...prev, [caseKey]: !prev[caseKey] }));
  const toggleQuestions = () =>
    setExpandedQuestionsByCase((prev) => ({ ...prev, [caseKey]: !prev[caseKey] }));

  const firstWarn = Array.isArray(activeSituation.first_warn) ? activeSituation.first_warn : [];
  const hasFirstWarn = hasWarningText(firstWarn);
  const hasActionArea = Boolean(
    activeSituation.apply ||
      activeSituation.action?.url ||
      activeSituation.notice ||
      activeSituation.when?.starts_on ||
      activeSituation.when?.ends_at,
  );
  const hasWarn = hasWarningText(activeSituation.warn);
  const hasCases = activeSituation.cases.some((c) => Boolean(c.if?.trim()));
  const hasOffice = Boolean(
    activeSituation.office?.name?.trim() ||
      activeSituation.office?.tel?.trim() ||
      activeSituation.office?.phone?.trim(),
  );
  const hasRightCol = hasActionArea || hasFirstWarn || hasWarn || hasCases || hasOffice;

  const heroBlock = <SituationHero key={`hero-${caseKey}`} situation={activeSituation} today={today} />;
  const firstWarnBlock = hasFirstWarn ? (
    <GuideWarnings items={firstWarn} title="" prominent />
  ) : null;
  const figureBlock = <GuideFigure figure={activeSituation.figure} />;
  const stepsBlock = <GuideSteps key={`steps-${caseKey}`} steps={activeSituation.steps} />;
  const warningsBlock = <GuideWarnings items={activeSituation.warn} />;
  const casesBlock = <GuideCases key={`cases-${caseKey}`} items={activeSituation.cases} />;
  const noticesBlock = (
    <RelatedNoticesSection
      notices={relatedNotices}
      expanded={noticesExpanded}
      onToggle={toggleNotices}
      activeNoticeId={activeNoticeId}
      onOpenNotice={onOpenNotice}
    />
  );
  const questionsBlock = (
    <MoreQuestionsSection
      questions={activeSituation.questions}
      expanded={questionsExpanded}
      onToggle={toggleQuestions}
    />
  );
  const comingBlock =
    relatedComing.length > 0 ? (
      <ThemeComingSection
        items={relatedComing}
        isWatched={isWatched}
        onSelect={onSelectUpcoming}
        onToggleWatch={onToggleWatch}
      />
    ) : null;
  const officeBlock = <OfficeCall office={activeSituation.office} />;

  return (
    <div className="flex flex-col gap-6">
      {tabs.length > 1 && (
        <TextTabs
          tabs={tabs}
          value={activeSituation.id}
          onChange={onSelectSituation}
          label={`${themeTitle} 상황`}
        />
      )}

      {!hasRightCol ? (
        <div className={`${PAGE_READ} flex flex-col gap-9`}>
          {heroBlock}
          {figureBlock}
          {stepsBlock}
          {noticesBlock}
          {questionsBlock}
          {comingBlock}
        </div>
      ) : (
        <>
          {/* 모바일(<1280px): 카드 → 단추 → 돌이킬 수 없는 주의 → 도표 → 순서 → 주의 → 상황별 안내 → 공지 → 질문 → 예정 공지 → 전화 */}
          <div className="flex flex-col gap-9 xl:hidden">
            <div className="flex flex-col gap-3">
              {heroBlock}
              {activeSituation.apply ? (
                <SituationAlert key={`alert-mobile-${caseKey}`} apply={activeSituation.apply} />
              ) : (
                <SituationActions
                  key={`actions-mobile-${caseKey}`}
                  situation={activeSituation}
                  onOpenNotice={onOpenNotice}
                />
              )}
              {firstWarnBlock}
            </div>
            {figureBlock}
            {stepsBlock}
            {warningsBlock}
            {casesBlock}
            {noticesBlock}
            {questionsBlock}
            {comingBlock}
            {officeBlock}
          </div>

          {/* 데스크톱(1280px+): 왼쪽에 카드, 도표, 순서, 공지, 질문, 예정 공지 / 오른쪽 360px에 단추, 돌이킬 수 없는 주의, 주의, 상황별 안내, 전화 */}
          <div className={THEME_TWO_COL_GRID}>
            <div className="flex min-w-0 flex-col gap-9">
              {heroBlock}
              {figureBlock}
              {stepsBlock}
              {noticesBlock}
              {questionsBlock}
              {comingBlock}
            </div>

            <aside aria-label="실행과 주의 사항" className="flex min-w-0 flex-col gap-9">
              <div className="flex flex-col gap-3 empty:hidden">
                {activeSituation.apply ? (
                  <SituationAlert key={`alert-desktop-${caseKey}`} apply={activeSituation.apply} />
                ) : (
                  <SituationActions
                    key={`actions-desktop-${caseKey}`}
                    situation={activeSituation}
                    onOpenNotice={onOpenNotice}
                    stacked
                  />
                )}
                {firstWarnBlock}
              </div>
              {warningsBlock}
              {casesBlock}
              {officeBlock}
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
