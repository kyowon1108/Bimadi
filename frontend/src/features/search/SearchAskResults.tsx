"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useReducer } from "react";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { questionHref } from "@/features/questions/questionLinks";
import { BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import type { SearchQuestionItem, SearchSituationItem } from "./searchApi";
import { SituationRow } from "./SituationRows";
import { cleanOneLineAnswer } from "./searchUtils";

const FIRST_COUNT = 4; // 질문이 한꺼번에 쏟아지면 무엇을 눌러야 할지 모른다
const NEXT_COUNT = 20;
const MAX_SITUATIONS = 2;

/** 편 만큼. 답을 읽고 뒤로 오면 화면이 새로 그려지므로 밖에 적어 둔다. */
let unfolded = { query: "", count: FIRST_COUNT };

export function SearchAskSkeleton() {
  return (
    <SkeletonGroup label="질문 불러오는 중" className="divide-y divide-stroke-neutral-muted">
      {[1, 2, 3, 4].map((k) => (
        <div key={k} className="py-3">
          <div className="flex h-[20px] items-center">
            <Skeleton className={`h-4 ${k % 2 === 0 ? SKELETON_W.mid : SKELETON_W.long}`} />
          </div>
          <div className="mt-1 flex h-[18px] items-center">
            <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
          </div>
        </div>
      ))}
    </SkeletonGroup>
  );
}

/**
 * 찾기 > 질문 탭.
 * 맨 위에 가장 잘 맞는 가이드 상황을 두 줄까지 두고, 그 아래에 질문과 한 줄 답을 놓는다.
 * 질문은 가장 맞는 넷만 먼저 보인다. 분류 글자는 빼고, 확인이 필요한 질문은 제목만 보인다.
 */
export function SearchAskResults({
  situations,
  questions,
  query,
  isPending,
  isError,
  onRetry,
}: {
  situations: SearchSituationItem[];
  questions: SearchQuestionItem[];
  query: string;
  isPending: boolean;
  isError: boolean;
  onRetry: () => void;
}) {
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const shownSituations = situations.slice(0, MAX_SITUATIONS);
  const count = unfolded.query === query ? unfolded.count : FIRST_COUNT;
  // 하나만 남으면 접지 않는다. 단추가 그 줄보다 크다
  const shownQuestions = questions.length <= count + 1 ? questions : questions.slice(0, count);
  const rest = questions.length - shownQuestions.length;
  const showMore = () => {
    unfolded = { query, count: count + NEXT_COUNT };
    redraw();
  };

  if (isPending) {
    return <SearchAskSkeleton />;
  }

  if (isError) {
    return (
      <StateMessage
        kind="error"
        title="질문을 불러오지 못했어요"
        action={
          <button type="button" className={`${STATE_BUTTON} pressable`} onClick={onRetry}>
            다시 시도
          </button>
        }
      />
    );
  }

  if (shownSituations.length === 0 && questions.length === 0) {
    return <StateMessage kind="empty" title={`${query} 질문이 없어요`} />;
  }

  return (
    <div className="flex flex-col gap-4">
      <ul className="divide-y divide-stroke-neutral-muted">
        {shownSituations.map((sit) => (
          <li key={`${sit.theme}/${sit.id}`}>
            <SituationRow item={sit} />
          </li>
        ))}
        {shownQuestions.map((item) => {
          const answerLine = cleanOneLineAnswer(item.short);
          return (
            <li key={item.id}>
              <Link
                href={questionHref(item.id)}
                className="pressable group/q flex min-h-[52px] w-full items-center justify-between gap-3 py-3 text-start [[data-kbd]_&]:focus-visible:outline [[data-kbd]_&]:focus-visible:outline-2 [[data-kbd]_&]:focus-visible:outline-stroke-brand-solid"
              >
                <span className="min-w-0 flex-1">
                  <span className="block break-keep text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                    {item.question}
                  </span>
                  {(item.past || answerLine) && (
                    <span className="mt-0.5 block break-keep text-[13px] font-normal leading-[1.4] [overflow-wrap:anywhere] tracking-[-0.015em] text-fg-neutral-muted">
                      <MetaLine oneLine parts={[item.past && "지난 학기", answerLine]} />
                    </span>
                  )}
                </span>
                <CaretRight
                  size={16}
                  weight="bold"
                  aria-hidden
                  className="shrink-0 translate-x-px text-fg-neutral-subtle transition-colors duration-150 group-hover/q:text-fg-neutral"
                />
              </Link>
            </li>
          );
        })}
      </ul>
      {rest > 0 && (
        <button
          type="button"
          onClick={showMore}
          className={`${BUTTON_SECONDARY} pressable w-full`}
        >
          질문 {rest}개 더 보기
        </button>
      )}
    </div>
  );
}
