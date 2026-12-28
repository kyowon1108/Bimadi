import { PAGE_READ } from "@/shared/ui/page";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";

export const THEME_TWO_COL_GRID =
  "hidden xl:grid xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start xl:gap-12";

/** 상황 탭 없이 질문 목록만 있는 주제(app/domain/themes.py의 MORE 중 journeys가 없는 항목). */
const QUESTION_ONLY_THEMES = new Set(["campus", "office"]);
const SITUATION_TAB_WIDTHS = ["w-10", "w-14", "w-16", "w-14"] as const;

function ThemeStepsSkeleton() {
  return (
    <div>
      <div className="flex min-h-11 w-40 items-center">
        <Skeleton className={`h-6 ${SKELETON_W.short}`} />
      </div>
      <ol className="pt-1">
        {[0, 1, 2].map((idx) => (
          <li key={idx} className="flex items-stretch gap-3.5">
            <div className="flex w-6 shrink-0 flex-col items-center">
              <Skeleton className="mt-0.5 h-6 w-6 shrink-0 !rounded-full" />
              {idx < 2 && <span className="my-1.5 w-px flex-1 bg-stroke-neutral-muted" />}
            </div>
            <div className={`min-w-0 flex-1 ${idx === 2 ? "pb-1" : "pb-6"}`}>
              <div className="flex h-[22px] items-center justify-between gap-3">
                <Skeleton className={`h-4 ${SKELETON_W.short}`} />
                <Skeleton className="h-3.5 w-16 shrink-0" />
              </div>
              <div className="mt-1 flex h-[23px] items-center">
                <Skeleton className={`h-4 ${idx % 2 === 0 ? SKELETON_W.long : SKELETON_W.mid}`} />
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** 주제 상세 화면의 로딩 뼈대. 실제 화면과 같은 열과 치수를 유지한다. */
export function ThemeDetailSkeleton({ themeId = "" }: { themeId?: string }) {
  if (QUESTION_ONLY_THEMES.has(themeId)) {
    return (
      <SkeletonGroup label="주제 불러오는 중" className="flex flex-col gap-9">
        <div className="flex h-[31px] w-full max-w-[280px] items-center">
          <Skeleton className={`h-7 ${SKELETON_W.mid}`} />
        </div>
        <div className={`${PAGE_READ} flex flex-col gap-9`}>
          <div>
            <div className="flex min-h-11 w-40 items-center">
              <Skeleton className={`h-6 ${SKELETON_W.short}`} />
            </div>
            <div className="divide-y divide-stroke-neutral-muted">
              {[0, 1, 2, 3, 4, 5].map((idx) => (
                <div key={idx} className="flex min-h-[52px] items-center py-3.5">
                  <Skeleton className={`h-4 ${idx % 2 === 0 ? SKELETON_W.long : SKELETON_W.mid}`} />
                </div>
              ))}
            </div>
          </div>
        </div>
      </SkeletonGroup>
    );
  }

  return (
    <SkeletonGroup label="주제 불러오는 중" className="flex flex-col gap-3">
      <div className="flex h-[31px] w-full max-w-[280px] items-center">
        <Skeleton className={`h-7 ${SKELETON_W.mid}`} />
      </div>

      <div className="flex flex-col gap-6">
        <div className="flex min-h-11 items-center gap-5 overflow-hidden border-b border-stroke-neutral-muted">
          {SITUATION_TAB_WIDTHS.map((w, idx) => (
            <Skeleton key={idx} className={`h-4 shrink-0 ${w}`} />
          ))}
        </div>

        {/* 모바일(<1280px): 날짜 카드, 단추, 순서 */}
        <div className="flex flex-col gap-9 xl:hidden">
          <div className="flex flex-col gap-3">
            <Skeleton className="h-[144px] w-full !rounded-[12px] md:h-[172px]" />
            <Skeleton className="h-12 w-full !rounded-[8px]" />
          </div>
          <ThemeStepsSkeleton />
        </div>

        {/* 데스크톱(1280px+): 왼쪽에 날짜 카드와 순서, 오른쪽 360px에 단추와 주의 사항 */}
        <div className={THEME_TWO_COL_GRID}>
          <div className="flex min-w-0 flex-col gap-9">
            <Skeleton className="h-[172px] w-full !rounded-[12px]" />
            <ThemeStepsSkeleton />
          </div>
          <div className="flex min-w-0 flex-col gap-9">
            <div className="flex flex-col gap-2.5">
              <Skeleton className="h-12 w-full !rounded-[8px]" />
              <Skeleton className="h-12 w-full !rounded-[8px]" />
            </div>
            <div>
              <div className="flex min-h-11 w-48 items-center">
                <Skeleton className={`h-6 ${SKELETON_W.mid}`} />
              </div>
              <div className="flex flex-col gap-3 pt-1">
                <div className="flex h-[22px] items-center">
                  <Skeleton className={`h-4 ${SKELETON_W.long}`} />
                </div>
                <div className="flex h-[22px] items-center">
                  <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </SkeletonGroup>
  );
}
