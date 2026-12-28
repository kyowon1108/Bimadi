/** 버튼 모양은 이 네 가지만 쓴다. 높이는 모두 44px 이상. */
const BASE =
  "inline-flex items-center justify-center gap-1.5 rounded-[8px] font-semibold transition-colors disabled:opacity-50";

export const BUTTON_PRIMARY = `${BASE} h-12 px-4 text-[16px] bg-brand-solid text-fg-on-brand hover:bg-brand-solid-pressed`;
export const BUTTON_SECONDARY = `${BASE} h-12 px-4 text-[16px] border border-stroke-neutral-weak bg-layer-default text-fg-neutral hover:bg-layer-fill`;
export const BUTTON_TEXT = `${BASE} h-11 min-w-11 px-2 text-[15px] text-fg-neutral-muted hover:text-fg-neutral`;
export const BUTTON_ICON = `${BASE} h-11 w-11 shrink-0 text-fg-neutral-muted hover:bg-layer-fill`;
