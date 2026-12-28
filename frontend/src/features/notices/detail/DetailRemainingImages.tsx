"use client";

import { CaretDown } from "@phosphor-icons/react";
import { useId } from "react";
import type { NoticeDetail } from "@/shared/api/types";
import { Skeleton } from "@/shared/ui/Skeleton";
import { factsCardSurface } from "../NoticeFacts";
import { IMAGE_OUTLINE, PRESS_MOTION } from "./detailHelpers";
import type { HeroState } from "./imageLoader";
import { useRemainingImages } from "./useRemainingImages";

/** 상단에 이미 쓴 대표 포스터는 빼고, 나머지 이미지는 포스터와 공고문(접힘)으로 나눈다. */
export function RemainingImagesSection({
  detail,
  heroState,
  inDrawer,
  onZoom,
}: {
  detail: NoticeDetail;
  heroState: HeroState;
  inDrawer: boolean;
  onZoom: (url: string, alt: string) => void;
}) {
  const docContentId = useId();
  const state = useRemainingImages(detail, heroState);

  if (detail.images.length === 0 || heroState.mode === "checking") return null;
  if (!state.showPosterSection && !state.showDocSection) return null;

  return (
    <>
      {state.showPosterSection && (
        <section aria-label="포스터" className={factsCardSurface(inDrawer)}>
          <h3 className="mb-2 text-[14px] font-bold leading-[20px] text-fg-neutral">포스터</h3>
          <div className="flex flex-col gap-3">
            {state.readyPosters.map((img) => {
              const asset = state.posterAssets[img.id];
              const alt = img.alt || detail.title;
              return (
                <button
                  key={img.id}
                  type="button"
                  onClick={() => onZoom(asset.src, alt)}
                  aria-label={`${alt} 크게 보기`}
                  className={`block w-full overflow-hidden rounded-[8px] bg-layer-default text-left ${PRESS_MOTION}`}
                >
                  <img
                    src={asset.src}
                    alt={alt}
                    width={asset.width}
                    height={asset.height}
                    onError={() => state.markPosterBroken(img.id)}
                    style={{ aspectRatio: `${asset.width} / ${asset.height}` }}
                    className={`w-full rounded-[8px] object-contain dark:brightness-95 ${IMAGE_OUTLINE}`}
                  />
                </button>
              );
            })}
            {state.loadingPoster && <Skeleton className="aspect-[4/5] w-full !rounded-[8px]" />}
          </div>
        </section>
      )}

      {state.showDocSection && (
        <section aria-label="공고문" className={factsCardSurface(inDrawer)}>
          <button
            type="button"
            aria-expanded={state.docOpen}
            aria-controls={docContentId}
            onClick={state.toggleDocs}
            className={`-my-1 flex min-h-11 w-full cursor-pointer items-center justify-between gap-2 text-left text-[14px] font-bold text-fg-neutral transition-opacity ${
              state.docChecking ? "opacity-65" : ""
            }`}
          >
            <span className="flex items-center gap-1.5">
              <span>공고문</span>
              <span className="text-[13px] font-medium text-fg-neutral-muted tnum">
                {`${state.visibleDocCount}장`}
              </span>
            </span>
            <CaretDown
              size={16}
              aria-hidden
              className={`shrink-0 text-fg-neutral-muted transition-transform duration-150 motion-reduce:transition-none ${
                state.docOpen ? "rotate-180" : ""
              }`}
            />
          </button>
          {state.docOpen && (
            <div id={docContentId} className="mt-3 flex flex-col gap-3">
              {state.readyDocs.map((img) => {
                const asset = state.docAssets[img.id];
                const alt = img.alt || `${detail.title} 공고문`;
                return (
                  <button
                    key={img.id}
                    type="button"
                    onClick={() => onZoom(asset.src, alt)}
                    aria-label={`${alt} 크게 보기`}
                    className={`block w-full overflow-hidden rounded-[8px] bg-layer-default text-left ${PRESS_MOTION}`}
                  >
                    <img
                      src={asset.src}
                      alt={alt}
                      width={asset.width}
                      height={asset.height}
                      onError={() => state.markDocBroken(img.id)}
                      style={{ aspectRatio: `${asset.width} / ${asset.height}` }}
                      className={`w-full rounded-[8px] object-contain dark:brightness-95 ${IMAGE_OUTLINE}`}
                    />
                  </button>
                );
              })}
              {state.loadingDoc && <Skeleton className="aspect-[3/4] w-full !rounded-[8px]" />}
            </div>
          )}
        </section>
      )}
    </>
  );
}
