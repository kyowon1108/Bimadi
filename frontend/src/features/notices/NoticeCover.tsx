"use client";

import { useCallback, useEffect, useState } from "react";
import type { NoticeSummary } from "@/shared/api/types";
import { hasExplicitPosterFlag } from "./groupNotices";
import { type Still, stillFor } from "./sources";

type Poster = "loading" | "ok" | "none";

/**
 * 글이 빽빽한 흰 문서·표 캡처(A4 비율)는 진짜 포스터가 아니므로 걸러낸다.
 * 같은 출처 이미지면 작은 캔버스에 그려 무채색 흰 바탕 비율을 확인하고, CORS 등으로 읽지 못하면 비율만 본다.
 */
export function checkRealPosterElement(
  img: HTMLImageElement,
  notice: NoticeSummary,
  allowLandscape = false,
): boolean {
  const explicit = hasExplicitPosterFlag(notice);
  if (explicit === false) return false;
  if (!img.naturalWidth || !img.naturalHeight) return false;
  if (explicit === true) return true;

  const ratio = img.naturalHeight / img.naturalWidth;
  const minRatio = allowLandscape ? 0.45 : 1.2;
  const maxRatio = allowLandscape ? 1.75 : 1.7;
  if (ratio < minRatio || ratio > maxRatio) return false;

  try {
    const w = 48;
    const h = 64;
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return true;
    ctx.drawImage(img, 0, 0, w, h);
    const { data } = ctx.getImageData(0, 0, w, h);
    let nearWhite = 0;
    let colorful = 0;
    const total = w * h;
    for (let i = 0; i < data.length; i += 4) {
      const a = data[i + 3];
      if (a < 32) {
        nearWhite += 1;
        continue;
      }
      const r = data[i];
      const g = data[i + 1];
      const b = data[i + 2];
      const sat = Math.max(r, g, b) - Math.min(r, g, b);
      if (r > 235 && g > 235 && b > 235 && sat < 18) nearWhite += 1;
      if (sat >= 30) colorful += 1;
    }
    if (nearWhite / total > 0.8 && colorful / total < 0.045) return false;
  } catch {
    // 교차 출처 이미지면 비율 규칙(1.2~1.7)을 따른다.
  }
  return true;
}

/** 포스터가 없을 때 놓는 마스코트 그림. 사진이 늦거나 없으면 같은 색 바탕만 보인다. */
function StillPhoto({ still }: { still: Still }) {
  const [failed, setFailed] = useState(false);
  if (failed) return null;
  return (
    <img
      src={still.src}
      alt=""
      loading="lazy"
      fetchPriority="low"
      decoding="async"
      onError={() => setFailed(true)}
      className="cover-poster pointer-events-none absolute inset-0 h-full w-full select-none object-cover"
    />
  );
}

function initialPosterState(notice: NoticeSummary): Poster {
  if (!notice.cover_image_url) return "none";
  const known = hasExplicitPosterFlag(notice);
  if (known === false) return "none";
  return known ? "ok" : "loading";
}

/** 진짜 포스터가 있으면 포스터를, 없으면 분류에 맞는 마스코트 그림을 놓는다. 글자는 올리지 않는다. */
function Cover({ notice, className }: { notice: NoticeSummary; className: string }) {
  const still = stillFor(notice);
  const [poster, setPoster] = useState<Poster>(() => initialPosterState(notice));

  useEffect(() => {
    setPoster(initialPosterState(notice));
  }, [notice]);

  const updateFromImage = useCallback(
    (img: HTMLImageElement) => {
      if (!img.naturalWidth) return;
      setPoster(checkRealPosterElement(img, notice) ? "ok" : "none");
    },
    [notice],
  );

  const imgRef = useCallback(
    (el: HTMLImageElement | null) => {
      if (el && el.complete && el.naturalWidth > 0) updateFromImage(el);
    },
    [updateFromImage],
  );

  return (
    <div
      data-cover={notice.id}
      style={poster === "ok" ? undefined : { backgroundColor: still.backdrop }}
      className={`cover relative overflow-hidden bg-layer-fill ${className}`}
    >
      {poster === "none" && <StillPhoto key={still.src} still={still} />}
      {poster !== "none" && (
        <img
          ref={imgRef}
          src={notice.cover_image_url}
          alt=""
          loading="lazy"
          fetchPriority="low"
          decoding="async"
          onLoad={(e) => updateFromImage(e.currentTarget)}
          onError={() => setPoster("none")}
          className={`cover-poster absolute inset-0 h-full w-full object-cover object-top ${
            poster === "ok" ? "" : "opacity-0"
          }`}
        />
      )}
    </div>
  );
}

/** 포스터 칸의 표지 */
export function NoticeCover({ notice }: { notice: NoticeSummary }) {
  return <Cover notice={notice} className="aspect-[3/4] w-full rounded-[8px]" />;
}

/** 줄 앞의 작은 표지 */
export function NoticeThumb({ notice, className }: { notice: NoticeSummary; className: string }) {
  return <Cover notice={notice} className={`shrink-0 rounded-[6px] ${className}`} />;
}
