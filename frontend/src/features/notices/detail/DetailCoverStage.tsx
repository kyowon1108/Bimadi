"use client";

import { X } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import type { NoticeDetail } from "@/shared/api/types";
import { MascotArt } from "@/shared/ui/MascotArt";
import { Skeleton } from "@/shared/ui/Skeleton";
import { stillFor } from "../sources";
import {
  COVER_STAGE_HEIGHT,
  hasPosterStage,
  IMAGE_OUTLINE,
  PRESS_MOTION,
  resolveHeroCandidate,
} from "./detailHelpers";
import { type HeroState, type LoadedImageAsset, loadImageAsset } from "./imageLoader";

/** 폰에서는 작은 표지로 충분하다. 원본은 크게 볼 때 받는다. */
const PHONE = "(max-width: 767px)";
/** 서버는 폭의 1.5배까지만 작은 표지에 담는다(image_prep.py의 CARD_MAX_RATIO). */
const UNCUT_CARD_RATIO = 1.49;

/**
 * 상단 표지 무대.
 * 진짜 포스터면 흐린 바탕 위에 온전한 비율로 가운데에 띄우고(누르면 크게), 없으면 마스코트를 놓는다.
 */
export function ProductCoverStage({
  detail,
  standalone,
  onHeroStateChange,
  onZoom,
}: {
  detail: NoticeDetail;
  standalone: boolean;
  onHeroStateChange: (state: HeroState) => void;
  onZoom: (url: string, alt: string, quick: string) => void;
}) {
  const detailRef = useRef(detail);
  detailRef.current = detail;

  const candidate = resolveHeroCandidate(detail);
  const candidateUrl = candidate?.url ?? "";
  const candidateAlt = candidate?.alt ?? detail.title;
  const explicitPosterFlag = (detail as NoticeDetail & { is_poster?: boolean }).is_poster;
  const still = stillFor(detail);

  const [mode, setMode] = useState<"checking" | "poster" | "cover">(
    candidateUrl ? "checking" : "cover",
  );
  const [posterAsset, setPosterAsset] = useState<LoadedImageAsset | null>(null);
  const [blurFailed, setBlurFailed] = useState(false);

  useEffect(() => {
    setBlurFailed(false);
  }, [posterAsset?.src]);

  useEffect(() => {
    const ownedUrls: string[] = [];
    setPosterAsset(null);
    if (!candidateUrl) {
      setMode("cover");
      onHeroStateChange({ mode: "cover", posterUrl: "" });
      return;
    }

    const controller = new AbortController();
    const load = async (url: string) => {
      const result = await loadImageAsset(url, controller.signal, detailRef.current);
      if (result.status === "ready" && result.asset.objectUrl) {
        if (controller.signal.aborted) URL.revokeObjectURL(result.asset.objectUrl);
        else ownedUrls.push(result.asset.objectUrl);
      }
      return result;
    };
    const showPoster = (asset: LoadedImageAsset) => {
      setPosterAsset(asset);
      setMode("poster");
      onHeroStateChange({ mode: "poster", posterUrl: candidateUrl });
    };
    setMode("checking");
    onHeroStateChange({ mode: "checking", posterUrl: "" });

    void (async () => {
      let quickShown = false;
      if (hasPosterStage(detailRef.current) && detailRef.current.cover_image_url) {
        const quick = await load(detailRef.current.cover_image_url);
        if (controller.signal.aborted) return;
        // 세로로 아주 긴 포스터의 작은 표지는 아래가 잘려 있다
        if (quick.status === "ready" && quick.asset.height < quick.asset.width * UNCUT_CARD_RATIO) {
          quickShown = true;
          showPoster(quick.asset);
          if (window.matchMedia(PHONE).matches) return;
        }
      }

      const result = await load(candidateUrl);
      if (controller.signal.aborted) return;
      if (result.status === "ready" && (quickShown || result.asset.isPoster)) {
        showPoster(result.asset);
        return;
      }
      if (quickShown) return;
      setPosterAsset(null);
      setMode("cover");
      onHeroStateChange({
        mode: "cover",
        posterUrl: "",
        ...(result.status === "ready"
          ? { preloadedDoc: { url: candidateUrl, asset: result.asset } }
          : { failedHero: { url: candidateUrl, permanent: result.status === "broken" } }),
      });
    })();

    return () => {
      controller.abort();
      for (const url of ownedUrls) URL.revokeObjectURL(url);
    };
  }, [detail.id, candidateUrl, explicitPosterFlag, onHeroStateChange]);

  const bleedClass = standalone ? "-mx-5 md:mx-0 md:rounded-[12px]" : "";
  const stagePad = standalone ? "py-4 md:py-8" : "py-5";
  const showPosterStage = mode === "poster" || (mode === "checking" && hasPosterStage(detail));

  if (!showPosterStage) {
    return (
      <div
        data-detail-cover="ready"
        data-detail-cover-id={detail.id}
        style={{ backgroundColor: still.backdrop }}
        className={`cover relative overflow-hidden bg-layer-fill ${COVER_STAGE_HEIGHT.standaloneCover} ${bleedClass}`}
      >
        <MascotArt src={still.src} />
      </div>
    );
  }

  const stageMinHeight = standalone
    ? COVER_STAGE_HEIGHT.standalonePoster
    : COVER_STAGE_HEIGHT.drawerPoster;

  return (
    <div
      style={{ backgroundColor: still.backdrop }}
      className={`relative flex items-center justify-center overflow-hidden px-4 ${stagePad} ${stageMinHeight} ${bleedClass}`}
    >
      {!blurFailed && posterAsset && (
        <img
          src={posterAsset.src}
          alt=""
          aria-hidden
          onError={() => setBlurFailed(true)}
          className="pointer-events-none absolute inset-0 h-full w-full scale-125 object-cover opacity-50 blur-2xl dark:opacity-35"
        />
      )}
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-layer-basement/25" />

      {mode === "poster" && posterAsset && candidateUrl ? (
        <button
          type="button"
          data-detail-cover="ready"
          data-detail-cover-id={detail.id}
          onClick={() => onZoom(candidateUrl, candidateAlt, posterAsset.src)}
          aria-label="포스터 크게 보기"
          className={`relative z-10 block max-w-full overflow-hidden rounded-[8px] shadow-[var(--shadow-floating)] ${PRESS_MOTION}`}
        >
          <img
            src={posterAsset.src}
            alt={candidateAlt}
            width={posterAsset.width}
            height={posterAsset.height}
            onError={() => {
              setPosterAsset(null);
              setMode("cover");
              onHeroStateChange({ mode: "cover", posterUrl: "" });
            }}
            style={{ aspectRatio: `${posterAsset.width} / ${posterAsset.height}` }}
            className={`block w-auto rounded-[8px] bg-layer-default object-contain dark:brightness-95 ${
              standalone
                ? "max-h-[min(248px,36dvh)] max-w-[min(100%,260px)] md:max-h-[420px] md:max-w-[300px]"
                : "max-h-[300px] max-w-[min(100%,230px)]"
            } ${IMAGE_OUTLINE}`}
          />
        </button>
      ) : (
        <div
          data-detail-cover="skeleton"
          data-detail-cover-id={detail.id}
          className="relative z-10"
        >
          <Skeleton
            className={
              standalone
                ? "aspect-[5/7] h-[min(248px,36dvh)] w-auto max-w-[min(100%,260px)] !rounded-[8px] md:h-[420px] md:max-w-[300px]"
                : "aspect-[5/7] h-[300px] w-auto max-w-[min(100%,230px)] !rounded-[8px]"
            }
          />
        </div>
      )}
    </div>
  );
}

export interface ZoomTarget {
  url: string;
  alt: string;
  /** 원본이 올 때까지 보여 줄 작은 그림 */
  quick?: string;
}

/** 포스터·공고문 크게 보기 창 */
export function PosterZoomDialog({
  zoom,
  onClose,
}: {
  zoom: ZoomTarget | null;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const [loadedUrl, setLoadedUrl] = useState("");
  const waiting = Boolean(zoom?.quick) && loadedUrl !== zoom?.url;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (zoom && !el.open) {
      openerRef.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
      el.showModal();
      el.focus({ preventScroll: true });
    }
    if (!zoom && el.open) el.close();
  }, [zoom]);

  return (
    <dialog
      ref={ref}
      tabIndex={-1}
      aria-label="포스터 크게 보기"
      onClose={(e) => {
        e.stopPropagation();
        const opener = openerRef.current;
        openerRef.current = null;
        if (
          opener?.isConnected &&
          (document.activeElement === document.body || !document.activeElement)
        ) {
          opener.focus({ preventScroll: true });
        }
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
      className="sheet m-auto max-h-[92dvh] max-w-[94vw] overflow-hidden overscroll-contain rounded-[8px] bg-transparent p-0 text-fg-neutral outline-none backdrop:bg-[var(--color-bg-overlay)]"
    >
      {zoom && (
        <div className="relative flex max-h-[92dvh] flex-col items-center">
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="floating-surface absolute right-2 top-2 z-10 inline-flex h-11 w-11 items-center justify-center rounded-full border border-[var(--edge-card-hover)] text-fg-neutral hover:bg-layer-fill-pressed"
          >
            <X size={20} aria-hidden />
          </button>
          {waiting && <img src={zoom.url} alt="" hidden onLoad={() => setLoadedUrl(zoom.url)} />}
          <img
            src={waiting ? zoom.quick : zoom.url}
            alt={zoom.alt}
            onError={onClose}
            className={`max-h-[90dvh] w-auto max-w-[94vw] rounded-[8px] bg-layer-default object-contain ${IMAGE_OUTLINE}`}
          />
        </div>
      )}
    </dialog>
  );
}
