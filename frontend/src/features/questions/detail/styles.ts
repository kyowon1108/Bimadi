/** 질문 답 화면의 공통 틀과 글자 모양 상수. 상자 없이 여백과 선으로만 나눈다. */
export const TWO_COL_GRID =
  "flex flex-col gap-9 xl:grid xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start xl:gap-12";
export const SECTION_DIVIDER = "border-t border-stroke-neutral-muted pt-6";
export const PROMOTED_VALUE_PROSE =
  "break-keep text-[20px] font-semibold leading-[1.45] tracking-[-0.02em] text-fg-neutral text-pretty [overflow-wrap:anywhere]";
export const BODY_PROSE =
  "break-keep text-[16px] font-normal leading-[1.6] text-fg-neutral-muted text-pretty [overflow-wrap:anywhere]";
export const FLAT_ROW =
  "group/row -mx-3 flex min-h-[52px] w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3.5 text-start transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2";
export const FOLD_TOGGLE_ROW =
  "-mx-3 flex min-h-11 w-[calc(100%+24px)] items-center justify-center gap-1 rounded-[8px] px-3 py-2.5 text-[15px] font-semibold leading-[1.4] text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral active:bg-layer-fill-pressed focus-visible:-outline-offset-2";
