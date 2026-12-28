import type { NoticeDetail } from "@/shared/api/types";
import { checkRealPosterElement } from "../NoticeCover";

export interface LoadedImageAsset {
  src: string;
  objectUrl: string | null;
  width: number;
  height: number;
  isPoster?: boolean;
}

export type ImageLoadResult =
  | { status: "ready"; asset: LoadedImageAsset }
  | { status: "broken" }
  | { status: "retryable" };

export interface HeroState {
  mode: "checking" | "poster" | "cover";
  posterUrl: string;
  preloadedDoc?: { url: string; asset: LoadedImageAsset };
  failedHero?: { url: string; permanent: boolean };
}

/** 404·권한 오류 등 영구적으로 열리지 않는 주소만 세션 동안 기억한다(503은 넣지 않는다). */
export const permanentlyBrokenImageUrls = new Set<string>();
export const IMAGE_SKELETON_DELAY_MS = 300;

function isSameOriginUrl(url: string): boolean {
  if (url.startsWith("/")) return true;
  if (typeof window === "undefined") return false;
  try {
    return new URL(url, window.location.origin).origin === window.location.origin;
  } catch {
    return false;
  }
}

function decodeImageElement(src: string, signal: AbortSignal): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    if (signal.aborted) {
      resolve(null);
      return;
    }
    const img = new Image();
    let settled = false;
    const finish = (value: HTMLImageElement | null) => {
      if (settled) return;
      settled = true;
      signal.removeEventListener("abort", onAbort);
      img.onload = null;
      img.onerror = null;
      resolve(value);
    };
    const onAbort = () => {
      img.src = "";
      finish(null);
    };
    signal.addEventListener("abort", onAbort, { once: true });
    img.onload = () => finish(img.naturalWidth > 0 && img.naturalHeight > 0 ? img : null);
    img.onerror = () => finish(null);
    img.src = src;
  });
}

export async function loadImageAsset(
  url: string,
  signal: AbortSignal,
  detail?: NoticeDetail,
): Promise<ImageLoadResult> {
  if (!url || permanentlyBrokenImageUrls.has(url)) return { status: "broken" };
  if (signal.aborted) return { status: "retryable" };

  if (url.startsWith("data:") || url.startsWith("blob:")) {
    const decoded = await decodeImageElement(url, signal);
    if (!decoded) return signal.aborted ? { status: "retryable" } : { status: "broken" };
    return {
      status: "ready",
      asset: {
        src: url,
        objectUrl: null,
        width: decoded.naturalWidth,
        height: decoded.naturalHeight,
        isPoster: detail ? checkRealPosterElement(decoded, detail) : undefined,
      },
    };
  }

  if (isSameOriginUrl(url)) {
    try {
      const res = await fetch(url, { signal, credentials: "same-origin" });
      if (signal.aborted) return { status: "retryable" };
      if (res.status === 503 || res.status === 429 || res.status >= 500) {
        return { status: "retryable" };
      }
      if (!res.ok) {
        permanentlyBrokenImageUrls.add(url);
        return { status: "broken" };
      }
      const ct = (res.headers.get("content-type") ?? "").toLowerCase();
      if (ct && !ct.startsWith("image/") && !ct.includes("octet-stream")) {
        permanentlyBrokenImageUrls.add(url);
        return { status: "broken" };
      }
      const blob = await res.blob();
      if (signal.aborted) return { status: "retryable" };
      if (blob.size === 0) {
        permanentlyBrokenImageUrls.add(url);
        return { status: "broken" };
      }
      const objectUrl = URL.createObjectURL(blob);
      const decoded = await decodeImageElement(objectUrl, signal);
      if (!decoded) {
        URL.revokeObjectURL(objectUrl);
        if (signal.aborted) return { status: "retryable" };
        permanentlyBrokenImageUrls.add(url);
        return { status: "broken" };
      }
      return {
        status: "ready",
        asset: {
          src: objectUrl,
          objectUrl,
          width: decoded.naturalWidth,
          height: decoded.naturalHeight,
          isPoster: detail ? checkRealPosterElement(decoded, detail) : undefined,
        },
      };
    } catch {
      return { status: "retryable" };
    }
  }

  const decoded = await decodeImageElement(url, signal);
  if (!decoded) return { status: "retryable" };
  return {
    status: "ready",
    asset: {
      src: url,
      objectUrl: null,
      width: decoded.naturalWidth,
      height: decoded.naturalHeight,
      isPoster: detail ? checkRealPosterElement(decoded, detail) : undefined,
    },
  };
}
