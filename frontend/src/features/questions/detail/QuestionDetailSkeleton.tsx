import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { TWO_COL_GRID } from "./styles";

/** 질문 답 화면의 로딩 뼈대. 실제 화면과 같은 열과 높이를 유지한다. */
export function QuestionDetailSkeleton() {
  return (
    <SkeletonGroup label="답 불러오는 중" className={TWO_COL_GRID}>
      <div className="flex min-w-0 flex-col gap-8">
        <div className="flex flex-col gap-1.5">
          <div className="flex h-[18px] w-56 items-center">
            <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
          </div>
          <div className="flex h-[21px] items-center">
            <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
          </div>
          <div className="mt-0.5 flex h-[32px] items-center">
            <Skeleton className={`h-7 ${SKELETON_W.long}`} />
          </div>
        </div>

        <div>
          <div className="flex min-h-11 w-48 items-center">
            <Skeleton className={`h-6 ${SKELETON_W.mid}`} />
          </div>
          <div className="divide-y divide-stroke-neutral-muted rounded-[8px] bg-layer-fill px-4">
            {[0, 1, 2, 3].map((idx) => (
              <div key={idx} className="flex items-center justify-between gap-4 py-3">
                <div className="flex h-[21px] w-40 items-center">
                  <Skeleton className={`h-4 ${idx % 2 === 0 ? SKELETON_W.mid : SKELETON_W.short}`} />
                </div>
                <div className="flex h-[21px] w-24 items-center justify-end">
                  <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex flex-col gap-3">
          <div>
            <div className="flex h-[26px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.long}`} />
            </div>
            <div className="flex h-[26px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
            </div>
          </div>
          <div className="flex h-[26px] items-center">
            <Skeleton className={`h-4 ${SKELETON_W.long}`} />
          </div>
          <div>
            <div className="flex h-[26px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.long}`} />
            </div>
            <div className="flex h-[26px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.short}`} />
            </div>
          </div>
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-8">
        <div className="flex min-h-[60px] flex-col justify-center rounded-[8px] bg-layer-fill px-4 py-3.5">
          <div className="flex h-[18px] items-center">
            <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
          </div>
          <div className="mt-0.5 flex h-[21px] items-center">
            <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
          </div>
        </div>

        <div className="border-t border-stroke-neutral-muted pt-1">
          <div className="flex min-h-11 items-center">
            <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
          </div>
        </div>
      </div>
    </SkeletonGroup>
  );
}
