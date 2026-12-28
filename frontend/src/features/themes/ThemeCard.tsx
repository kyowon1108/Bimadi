"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { MascotArt } from "@/shared/ui/MascotArt";
import { SKELETON_W, Skeleton } from "@/shared/ui/Skeleton";
import type { GuideThemeRowItem } from "./home/guideHomeModel";
import { themePhoto } from "./themeMeta";

const ROW = "flex min-h-[64px] items-center gap-3.5 py-1";
const THUMB = "relative size-14 shrink-0 overflow-hidden rounded-[6px]";
const TEXT = "min-w-0 flex-1";

/** 가이드 첫 화면의 주제 한 줄. 56px 그림, 이름, 한 줄 요약. */
export function ThemeCard({ item }: { item: GuideThemeRowItem }) {
  const photo = themePhoto(item.id);
  return (
    <Link
      href={item.href}
      className={`pressable -mx-3 w-[calc(100%+24px)] rounded-[8px] px-3 transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 motion-reduce:transition-none ${ROW}`}
    >
      <span className={`cover block ${THUMB}`} style={{ backgroundColor: photo.backdrop }}>
        <MascotArt src={photo.src} />
      </span>
      <span className={TEXT}>
        <span className="block truncate text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral">
          {item.title}
        </span>
        {item.summary && (
          <span className="mt-0.5 block truncate text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted">
            {item.summary}
          </span>
        )}
      </span>
      <CaretRight
        size={16}
        weight="bold"
        aria-hidden
        className="shrink-0 text-fg-neutral-subtle rtl:-scale-x-100"
      />
    </Link>
  );
}

export function ThemeCardSkeleton() {
  return (
    <div className={ROW}>
      <Skeleton className={`${THUMB} !rounded-[6px]`} />
      <div className={TEXT}>
        <Skeleton className="my-0.5 h-4 w-24" />
        <Skeleton className={`mt-1 h-3.5 ${SKELETON_W.mid}`} />
      </div>
    </div>
  );
}
