"use client";

import type { RefObject } from "react";
import type { QuestionDetail } from "@/shared/api/types";
import { LegacyAnswerArticle } from "./LegacyAnswerArticle";
import { ShapedAnswerArticle } from "./ShapedAnswerArticle";

export { QuestionDetailSkeleton } from "./QuestionDetailSkeleton";

/** shape 유무에 따라 알맞은 답 본문 화면을 고른다. */
export function AnswerArticle({
  detail,
  titleRef,
  onOpenNotice,
}: {
  detail: QuestionDetail;
  titleRef: RefObject<HTMLHeadingElement | null>;
  onOpenNotice: (id: string) => void;
}) {
  if (detail.shape) {
    return (
      <ShapedAnswerArticle
        detail={detail}
        shape={detail.shape}
        titleRef={titleRef}
        onOpenNotice={onOpenNotice}
      />
    );
  }

  return (
    <LegacyAnswerArticle
      detail={detail}
      titleRef={titleRef}
      onOpenNotice={onOpenNotice}
    />
  );
}
