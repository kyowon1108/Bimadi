"use client";

import { CaretDown, CaretUp } from "@phosphor-icons/react";
import { useId } from "react";
import { NoticeRow } from "@/features/notices/NoticeRow";
import { questionHref } from "@/features/questions/questionLinks";
import type { NoticeSummary, QuestionRow } from "@/shared/api/types";
import { ListRow } from "@/shared/ui/List";
import { SectionHead } from "@/shared/ui/SectionHead";

const NOTICE_FOLD_LIMIT = 3;
const QUESTION_FOLD_LIMIT = 5;
const FOLD_BUTTON =
  "-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-center gap-1.5 rounded-[8px] px-3 py-3 text-[15px] font-semibold leading-[1.4] text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral active:bg-layer-fill-pressed focus-visible:-outline-offset-2";

/** 상황 화면의 관련 공지 묶음. 세 개 넘게 있으면 `더 보기`로 접는다. */
export function RelatedNoticesSection({
  notices,
  expanded,
  onToggle,
  activeNoticeId,
  onOpenNotice,
}: {
  notices: readonly NoticeSummary[];
  expanded: boolean;
  onToggle: () => void;
  activeNoticeId: string | null;
  onOpenNotice: (id: string) => void;
}) {
  const headingId = useId();
  if (notices.length === 0) return null;

  const canFold = notices.length > NOTICE_FOLD_LIMIT;
  const visible = canFold && !expanded ? notices.slice(0, NOTICE_FOLD_LIMIT) : notices;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="관련 공지" count={notices.length} />
      <div>
        {visible.map((notice) => (
          <NoticeRow
            key={notice.id}
            notice={notice}
            thumb
            selected={activeNoticeId === notice.id}
            onOpen={onOpenNotice}
          />
        ))}
        {canFold && (
          <div className="border-t border-stroke-neutral-muted">
            <button
              type="button"
              aria-expanded={expanded}
              onClick={onToggle}
              className={FOLD_BUTTON}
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
    </section>
  );
}

/** 상황 화면의 관련 질문 묶음. 다섯 개 넘게 있으면 `더 보기`로 접는다. */
export function MoreQuestionsSection({
  questions,
  expanded,
  onToggle,
}: {
  questions: readonly QuestionRow[];
  expanded: boolean;
  onToggle: () => void;
}) {
  const headingId = useId();
  if (questions.length === 0) return null;

  const canFold = questions.length > QUESTION_FOLD_LIMIT;
  const visible = canFold && !expanded ? questions.slice(0, QUESTION_FOLD_LIMIT) : questions;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="관련 질문" count={questions.length} />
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
              onClick={onToggle}
              className={FOLD_BUTTON}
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
    </section>
  );
}
