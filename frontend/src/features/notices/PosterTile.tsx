import type { NoticeSummary } from "@/shared/api/types";
import { FitLine } from "@/shared/ui/FitLine";
import { SKELETON_W, Skeleton } from "@/shared/ui/Skeleton";
import { DueText } from "./DueText";
import { NoticeCover } from "./NoticeCover";
import { NoticeLink } from "./NoticeLink";
import { cardTitle, noticeFacts } from "./noticeFacts";
import { SaveButton } from "./SaveButton";
import { sourceName } from "./sources";

/** 홈은 화면 높이에 맞춰 --tile을 준다. */
const TILE = "relative w-[150px] md:w-[var(--tile,166px)]";
const DUE_ROW = "-mb-1 mt-0.5 flex h-10 items-center justify-between";

/** 포스터가 주인공인 칸. 그림 위에는 아무것도 얹지 않는다. */
export function PosterTile({ notice, onOpen }: { notice: NoticeSummary; onOpen?: (id: string) => void }) {
  const { amountText } = noticeFacts(notice);
  return (
    <article
      data-notice-card={notice.id}
      className={`rounded-[8px] [[data-kbd]_&]:has-[a:focus-visible]:outline [[data-kbd]_&]:has-[a:focus-visible]:outline-2 [[data-kbd]_&]:has-[a:focus-visible]:outline-offset-4 [[data-kbd]_&]:has-[a:focus-visible]:outline-stroke-brand-solid ${TILE}`}
    >
      <NoticeCover notice={notice} />
      <div className={DUE_ROW}>
        {/* 데스크톱의 좁은 칸에 다 안 들면 누구의 날인지만 아랫줄로 간다. 두 줄도 이 높이에 든다 */}
        <DueText notice={notice} className="min-w-0 text-[13px] leading-[1.4]" />
        <SaveButton notice={notice} plain className="z-10 -mr-2.5 ml-auto shrink-0" />
      </div>
      <h3 className="line-clamp-2 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
        <NoticeLink id={notice.id} onOpen={onOpen}>
          {cardTitle(notice)}
        </NoticeLink>
      </h3>
      {/* 안 들면 올린 곳을 먼저 빼고, 금액도 안 들면 올린 곳만 둔다 */}
      <FitLine
        parts={[amountText, sourceName(notice)]}
        className="mt-1 text-[13px] leading-[1.45] text-fg-neutral-muted tnum"
      />
    </article>
  );
}

export function PosterTileSkeleton() {
  return (
    <div className={TILE}>
      <Skeleton className="aspect-[3/4] w-full !rounded-[8px]" />
      <div className={DUE_ROW}>
        <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
      </div>
      <div className="flex h-[21px] items-center">
        <Skeleton className={`h-4 ${SKELETON_W.long}`} />
      </div>
      <div className="flex h-[21px] items-center">
        <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
      </div>
      <div className="mt-1 flex h-[19px] items-center">
        <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
      </div>
    </div>
  );
}
