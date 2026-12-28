"use client";

import Link from "next/link";
import { isPlainClick, replaceAddress } from "@/shared/lib/addressOnly";
import type { SearchTab } from "./searchParams";

export interface SearchTabItem {
  id: SearchTab;
  label: string;
  count: number;
}

const NAV_ROW = "no-scrollbar flex gap-5 overflow-x-auto border-b border-stroke-neutral-muted";
const TAB_BASE =
  "-mb-px inline-flex min-h-11 min-w-11 shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 text-[15px] font-medium tracking-[-0.015em]";

/** 자료가 오기 전 탭 줄. 이름은 바로 그리고 수는 돌아온 뒤 붙인다. */
export function SearchTabBarPending({
  tabs,
  activeTab,
}: {
  tabs: readonly SearchTabItem[];
  activeTab: SearchTab;
}) {
  return (
    <nav aria-label="결과 분류" className={NAV_ROW}>
      {tabs.map((tab) => {
        const selected = activeTab === tab.id;
        return (
          <span
            key={tab.id}
            className={`${TAB_BASE} ${
              selected
                ? "border-fg-neutral text-fg-neutral"
                : "border-transparent text-fg-neutral-subtle"
            }`}
          >
            {tab.label}
          </span>
        );
      })}
    </nav>
  );
}

/** 찾기 칸 바로 아래의 세 탭(`공지`, `질문`, `과거 공지`). 0건 탭은 옅게 두되 누를 수 있다. */
export function SearchTabBar({
  tabs,
  activeTab,
  hrefForTab,
  onSelect,
}: {
  tabs: readonly SearchTabItem[];
  activeTab: SearchTab;
  hrefForTab: (tab: SearchTab) => string;
  onSelect?: () => void;
}) {
  return (
    <nav aria-label="결과 분류" className={NAV_ROW}>
      {tabs.map((tab) => {
        const selected = activeTab === tab.id;
        const empty = tab.count === 0;
        return (
          <Link
            key={tab.id}
            href={hrefForTab(tab.id)}
            aria-current={selected ? "page" : undefined}
            onClick={(e) => {
              if (!isPlainClick(e)) return;
              e.preventDefault();
              onSelect?.();
              replaceAddress(hrefForTab(tab.id));
            }}
            className={`${TAB_BASE} transition-colors ${
              selected
                ? "border-fg-neutral text-fg-neutral"
                : empty
                  ? "border-transparent text-fg-neutral-subtle hover:text-fg-neutral"
                  : "border-transparent text-fg-neutral-muted hover:text-fg-neutral"
            }`}
          >
            <span>{tab.label}</span>
            <span
              className={`text-[13px] tnum ${
                selected ? "font-medium text-fg-neutral" : "font-normal text-fg-neutral-subtle"
              }`}
            >
              {tab.count}
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
