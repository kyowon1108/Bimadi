"use client";

import { ThemeCard, ThemeCardSkeleton } from "../ThemeCard";
import { GUIDE_THEME_SKELETON_IDS, type GuideThemeRowItem } from "./guideHomeModel";

export const GUIDE_THEME_GRID = "grid grid-cols-1 md:grid-cols-2 md:gap-x-8";
const GUIDE_THEME_ITEM = "min-w-0 border-b border-stroke-neutral-muted last:border-b-0";

/** 가이드 첫 화면의 주제 아홉 줄. 폰은 한 열, 768px부터 두 열이며 순서는 같다. */
export function GuideThemeList({ items }: { items: readonly GuideThemeRowItem[] }) {
  if (items.length === 0) return null;
  const oddCount = items.length % 2 === 1;
  return (
    <ul aria-label="주제" className={GUIDE_THEME_GRID}>
      {items.map((item, idx) => {
        const noDesktopBottomBorder = oddCount && idx === items.length - 2;
        return (
          <li
            key={item.id}
            className={`${GUIDE_THEME_ITEM} ${noDesktopBottomBorder ? "md:border-b-0" : ""}`}
          >
            <ThemeCard item={item} />
          </li>
        );
      })}
    </ul>
  );
}

export function GuideThemeListSkeleton() {
  const oddCount = GUIDE_THEME_SKELETON_IDS.length % 2 === 1;
  return (
    <div className={GUIDE_THEME_GRID}>
      {GUIDE_THEME_SKELETON_IDS.map((id, idx) => {
        const noDesktopBottomBorder = oddCount && idx === GUIDE_THEME_SKELETON_IDS.length - 2;
        return (
          <div
            key={id}
            className={`${GUIDE_THEME_ITEM} ${noDesktopBottomBorder ? "md:border-b-0" : ""}`}
          >
            <ThemeCardSkeleton />
          </div>
        );
      })}
    </div>
  );
}
