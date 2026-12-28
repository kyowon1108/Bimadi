"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { NoticeDetail, NoticeImageItem } from "@/shared/api/types";
import type { ImageWithPosterFlag } from "./detailHelpers";
import {
  type HeroState,
  IMAGE_SKELETON_DELAY_MS,
  type LoadedImageAsset,
  loadImageAsset,
  permanentlyBrokenImageUrls,
} from "./imageLoader";

type SlotStatus = "idle" | "loading" | "ready" | "broken" | "retryable";

/** 추가 포스터와 접힌 공고문 이미지를 학교 서버에 한 장씩 순차 요청해 관리한다. */
export function useRemainingImages(detail: NoticeDetail, heroState: HeroState) {
  const detailRef = useRef(detail);
  detailRef.current = detail;

  const [posterStatus, setPosterStatus] = useState<Record<string, SlotStatus>>({});
  const [posterAssets, setPosterAssets] = useState<Record<string, LoadedImageAsset>>({});
  const [posterSlow, setPosterSlow] = useState(false);

  const [docStatus, setDocStatus] = useState<Record<string, SlotStatus>>({});
  const [docAssets, setDocAssets] = useState<Record<string, LoadedImageAsset>>({});
  const [docOpen, setDocOpen] = useState(false);
  const [docChecking, setDocChecking] = useState(false);
  const [docSlow, setDocSlow] = useState(false);
  const [docTriedAll, setDocTriedAll] = useState(false);

  const docAbortRef = useRef<AbortController | null>(null);
  const docSlowTimerRef = useRef<number | null>(null);
  const ownedObjectUrlsRef = useRef<Set<string>>(new Set());

  const revokeOwnedObjectUrls = useCallback(() => {
    for (const url of ownedObjectUrlsRef.current) URL.revokeObjectURL(url);
    ownedObjectUrlsRef.current.clear();
  }, []);

  const clearDocTimers = useCallback(() => {
    docAbortRef.current?.abort();
    docAbortRef.current = null;
    if (docSlowTimerRef.current !== null) {
      window.clearTimeout(docSlowTimerRef.current);
      docSlowTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    clearDocTimers();
    revokeOwnedObjectUrls();
    setPosterStatus({});
    setPosterAssets({});
    setPosterSlow(false);
    setDocStatus({});
    setDocAssets({});
    setDocOpen(false);
    setDocChecking(false);
    setDocSlow(false);
    setDocTriedAll(false);
  }, [clearDocTimers, detail.id, revokeOwnedObjectUrls]);

  useEffect(
    () => () => {
      clearDocTimers();
      revokeOwnedObjectUrls();
    },
    [clearDocTimers, revokeOwnedObjectUrls],
  );

  const imagesKey = detail.images
    .map((img) => {
      const flag = (img as ImageWithPosterFlag).is_poster;
      return `${img.id}\0${img.view_url}\0${img.alt}\0${typeof flag === "boolean" ? flag : ""}`;
    })
    .join("\n");

  const stableImages = useMemo(
    () => detailRef.current.images,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [detail.id, imagesKey],
  );

  const heroMode = heroState.mode;
  const heroPosterUrl = heroState.posterUrl;
  const permanentFailedHeroUrl = heroState.failedHero?.permanent ? heroState.failedHero.url : "";

  const { extraPosters, docImages } = useMemo(() => {
    if (stableImages.length === 0 || heroMode === "checking") {
      return { extraPosters: [] as NoticeImageItem[], docImages: [] as NoticeImageItem[] };
    }
    const remaining =
      heroMode === "poster" && heroPosterUrl
        ? stableImages.filter((img) => img.view_url !== heroPosterUrl)
        : stableImages;

    const posters: NoticeImageItem[] = [];
    const docs: NoticeImageItem[] = [];
    for (const img of remaining) {
      if (permanentlyBrokenImageUrls.has(img.view_url)) continue;
      if (permanentFailedHeroUrl && img.view_url === permanentFailedHeroUrl) continue;
      if ((img as ImageWithPosterFlag).is_poster === true) posters.push(img);
      else docs.push(img);
    }
    return { extraPosters: posters, docImages: docs };
  }, [stableImages, heroMode, heroPosterUrl, permanentFailedHeroUrl]);

  useEffect(() => {
    const pre = heroState.preloadedDoc;
    if (!pre) return;
    const matched = docImages.find((img) => img.view_url === pre.url);
    if (!matched) return;
    setDocStatus((prev) => (prev[matched.id] === "ready" ? prev : { ...prev, [matched.id]: "ready" }));
    setDocAssets((prev) => (prev[matched.id] ? prev : { ...prev, [matched.id]: pre.asset }));
  }, [docImages, heroState.preloadedDoc]);

  useEffect(() => {
    if (extraPosters.length === 0) return;
    const controller = new AbortController();
    const slowTimer = window.setTimeout(() => setPosterSlow(true), IMAGE_SKELETON_DELAY_MS);

    void (async () => {
      for (const img of extraPosters) {
        if (controller.signal.aborted) break;
        setPosterStatus((prev) => ({ ...prev, [img.id]: "loading" }));
        const result = await loadImageAsset(img.view_url, controller.signal, detailRef.current);
        if (controller.signal.aborted) {
          if (result.status === "ready" && result.asset.objectUrl) URL.revokeObjectURL(result.asset.objectUrl);
          break;
        }
        if (result.status === "ready") {
          if (result.asset.objectUrl) ownedObjectUrlsRef.current.add(result.asset.objectUrl);
          setPosterAssets((prev) => ({ ...prev, [img.id]: result.asset }));
          setPosterStatus((prev) => ({ ...prev, [img.id]: "ready" }));
        } else {
          setPosterStatus((prev) => ({ ...prev, [img.id]: result.status }));
        }
      }
      window.clearTimeout(slowTimer);
    })();

    return () => {
      controller.abort();
      window.clearTimeout(slowTimer);
    };
  }, [detail.id, extraPosters]);

  const stopDocLoading = useCallback(() => {
    clearDocTimers();
    setDocChecking(false);
    setDocSlow(false);
    setDocStatus((prev) => {
      let changed = false;
      const next: Record<string, SlotStatus> = {};
      for (const [id, st] of Object.entries(prev)) {
        if (st === "loading") {
          next[id] = "idle";
          changed = true;
        } else {
          next[id] = st;
        }
      }
      return changed ? next : prev;
    });
  }, [clearDocTimers]);

  const toggleDocs = useCallback(() => {
    if (docOpen) {
      stopDocLoading();
      setDocOpen(false);
      return;
    }
    if (docChecking) return;

    const alreadyReady = docImages.filter((img) => docStatus[img.id] === "ready");
    const toFetch = docImages.filter((img) => {
      const st = docStatus[img.id] ?? "idle";
      return st === "idle" || st === "retryable";
    });

    if (toFetch.length === 0) {
      if (alreadyReady.length > 0) setDocOpen(true);
      return;
    }

    stopDocLoading();
    const controller = new AbortController();
    docAbortRef.current = controller;

    let opened = alreadyReady.length > 0;
    if (opened) setDocOpen(true);
    else setDocChecking(true);

    void (async () => {
      let readyCount = alreadyReady.length;
      for (const img of toFetch) {
        if (controller.signal.aborted) break;
        setDocSlow(false);
        if (docSlowTimerRef.current !== null) window.clearTimeout(docSlowTimerRef.current);
        docSlowTimerRef.current = window.setTimeout(() => {
          if (controller.signal.aborted) return;
          setDocSlow(true);
          if (!opened) {
            opened = true;
            setDocOpen(true);
          }
        }, IMAGE_SKELETON_DELAY_MS);

        setDocStatus((prev) => ({ ...prev, [img.id]: "loading" }));
        const result = await loadImageAsset(img.view_url, controller.signal, detailRef.current);
        if (controller.signal.aborted) {
          if (result.status === "ready" && result.asset.objectUrl) URL.revokeObjectURL(result.asset.objectUrl);
          break;
        }
        if (docSlowTimerRef.current !== null) {
          window.clearTimeout(docSlowTimerRef.current);
          docSlowTimerRef.current = null;
        }
        setDocSlow(false);
        if (result.status === "ready") {
          if (result.asset.objectUrl) ownedObjectUrlsRef.current.add(result.asset.objectUrl);
          readyCount += 1;
          setDocAssets((prev) => ({ ...prev, [img.id]: result.asset }));
          setDocStatus((prev) => ({ ...prev, [img.id]: "ready" }));
          if (!opened) {
            opened = true;
            setDocChecking(false);
            setDocOpen(true);
          }
        } else {
          setDocStatus((prev) => ({ ...prev, [img.id]: result.status }));
        }
      }

      if (!controller.signal.aborted) {
        if (docSlowTimerRef.current !== null) {
          window.clearTimeout(docSlowTimerRef.current);
          docSlowTimerRef.current = null;
        }
        if (docAbortRef.current === controller) docAbortRef.current = null;
        setDocChecking(false);
        setDocSlow(false);
        setDocTriedAll(true);
        if (readyCount === 0) setDocOpen(false);
      }
    })();
  }, [docChecking, docImages, docOpen, docStatus, stopDocLoading]);

  const markPosterBroken = useCallback((id: string) => {
    setPosterStatus((prev) => ({ ...prev, [id]: "broken" }));
  }, []);

  const markDocBroken = useCallback((id: string) => {
    setDocStatus((prev) => ({ ...prev, [id]: "broken" }));
  }, []);

  const readyPosters = extraPosters.filter((img) => posterStatus[img.id] === "ready" && posterAssets[img.id]);
  const loadingPoster = extraPosters.some((img) => {
    const st = posterStatus[img.id];
    return !st || st === "idle" || st === "loading";
  });
  const usableDocs = docImages.filter((img) => {
    const st = docStatus[img.id];
    return st !== "broken" && st !== "retryable";
  });
  const readyDocs = docImages.filter((img) => docStatus[img.id] === "ready" && docAssets[img.id]);
  const loadingDoc = docImages.some((img) => docStatus[img.id] === "loading");
  const visibleDocCount = docTriedAll ? readyDocs.length : usableDocs.length;

  return {
    readyPosters,
    posterAssets,
    showPosterSection: readyPosters.length > 0 || (loadingPoster && posterSlow),
    loadingPoster: loadingPoster && posterSlow,
    markPosterBroken,
    readyDocs,
    docAssets,
    docOpen,
    docChecking,
    loadingDoc: loadingDoc && docSlow,
    visibleDocCount,
    showDocSection: visibleDocCount > 0,
    toggleDocs,
    markDocBroken,
  };
}
