import type { ReactNode } from "react";
import type { NoticeSummary } from "@/shared/api/types";
import { MetaLine, type MetaPart } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton } from "@/shared/ui/Skeleton";
import { DueText } from "./DueText";
import { NoticeThumb } from "./NoticeCover";
import { NoticeLink } from "./NoticeLink";
import { cardTitle, noticeDue, noticeFacts } from "./noticeFacts";
import { SaveButton } from "./SaveButton";
import { sourceName } from "./sources";

const ROW_BASE =
  "relative flex items-start gap-3.5 border-t border-stroke-neutral-muted py-3.5 first:border-t-0";
const ROW = `${ROW_BASE} [[data-kbd]_&]:has-[a:focus-visible]:outline [[data-kbd]_&]:has-[a:focus-visible]:outline-2 [[data-kbd]_&]:has-[a:focus-visible]:outline-stroke-brand-solid`;
const THUMB = "h-[76px] w-[60px]";
/** 아랫줄에서 진하게 쓰는 말(신청함, 내 학과) */
export const META_STRONG = "font-semibold text-fg-neutral";

/**
 * 공지 한 줄. 모든 화면이 이 줄 하나를 쓴다. 상자 없이 선으로만 나눈다.
 * 같은 말을 두 번 쓰지 않는다. 날짜로 묶은 목록에서는 due를 끈다.
 */
export function NoticeRow({
  notice,
  thumb = false,
  due = true,
  note = [],
  trailing,
  selected,
  onOpen,
}: {
  notice: NoticeSummary;
  thumb?: boolean;
  due?: boolean;
  /** 이 화면에서만 더할 짧은 말(14:00까지). 남은 날 바로 뒤에 놓는다. */
  note?: readonly MetaPart[];
  /** 있으면 찜 단추 대신 놓는다. */
  trailing?: ReactNode;
  selected?: boolean;
  onOpen?: (id: string) => void;
}) {
  const { amountText } = noticeFacts(notice);
  const facts: MetaPart[] = [
    due && noticeDue(notice).text ? { text: <DueText notice={notice} whose={!note.some(Boolean)} />, tone: "font-bold" } : "",
    ...note,
    amountText,
    // 내 학과나 단과대학의 글은 이름을 진하게 한다. `우리 학과`라고 또 쓰지 않는다
    notice.from_my_department ? { text: sourceName(notice), tone: META_STRONG } : sourceName(notice),
  ];

  return (
    <article data-notice-card={notice.id} className={`${ROW} ${notice.is_closed ? "opacity-60" : ""}`}>
      {thumb && <NoticeThumb notice={notice} className={THUMB} />}
      <div className="min-w-0 flex-1">
        <h3 className="line-clamp-2 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere] [&_a]:scroll-mt-32">
          <NoticeLink id={notice.id} selected={selected} onOpen={onOpen}>
            {cardTitle(notice)}
          </NoticeLink>
        </h3>
        <p className="mt-1 text-[13px] leading-[1.45] tracking-[-0.015em] text-fg-neutral-muted tnum">
          <MetaLine parts={facts} />
        </p>
      </div>
      <div className="relative z-10 -mr-2.5 -mt-2.5 shrink-0">
        {trailing ?? <SaveButton notice={notice} plain className="scroll-mt-32" />}
      </div>
    </article>
  );
}

export function NoticeRowSkeleton({ thumb = false }: { thumb?: boolean }) {
  return (
    <div className={ROW_BASE}>
      {thumb && <Skeleton className={`${THUMB} shrink-0 !rounded-[6px]`} />}
      <div className="min-w-0 flex-1">
        <div className="flex h-[21px] items-center">
          <Skeleton className={`h-4 ${SKELETON_W.long}`} />
        </div>
        <div className="flex h-[21px] items-center">
          <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
        </div>
        <div className="mt-1 flex h-[19px] items-center">
          <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
        </div>
      </div>
    </div>
  );
}
