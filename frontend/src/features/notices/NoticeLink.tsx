"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import type { MouseEvent, ReactNode } from "react";

const TRANSITION_NAME = "notice-cover";
const MAX_WAIT_MS = 400;

interface ViewTransitionLike {
  finished: Promise<void>;
}

type DocumentWithVT = Document & {
  startViewTransition?: (updateCallback: () => void | Promise<void>) => ViewTransitionLike;
};

let activeNamedEl: HTMLElement | null = null;

function setCoverTransitionName(el: HTMLElement | null) {
  if (activeNamedEl && activeNamedEl !== el) {
    activeNamedEl.style.viewTransitionName = "";
  }
  if (el) {
    el.style.viewTransitionName = TRANSITION_NAME;
    activeNamedEl = el;
  } else {
    activeNamedEl = null;
  }
}

function findDetailCover(noticeId: string, requireReady: boolean): HTMLElement | null {
  const candidates = document.querySelectorAll<HTMLElement>("[data-detail-cover-id]");
  for (const el of candidates) {
    if (el.getAttribute("data-detail-cover-id") !== noticeId) continue;
    if (!requireReady || el.getAttribute("data-detail-cover") === "ready") {
      return el;
    }
  }
  return null;
}

function waitForDetailCover(noticeId: string, timeoutMs: number): Promise<HTMLElement | null> {
  const immediate = findDetailCover(noticeId, true);
  if (immediate) return Promise.resolve(immediate);

  return new Promise((resolve) => {
    let done = false;
    const finish = (el: HTMLElement | null) => {
      if (done) return;
      done = true;
      window.clearTimeout(timer);
      observer.disconnect();
      resolve(el);
    };

    const observer = new MutationObserver(() => {
      const ready = findDetailCover(noticeId, true);
      if (ready) finish(ready);
    });

    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-detail-cover", "data-detail-cover-id"],
    });

    const timer = window.setTimeout(() => {
      finish(findDetailCover(noticeId, false));
    }, timeoutMs);
  });
}

/** 공지 제목 링크. 카드 전체를 누를 수 있게 넓히고, 넓은 목록 화면에서는 옆 패널로 연다. */
export function NoticeLink({
  id,
  onOpen,
  selected,
  children,
}: {
  id: string;
  onOpen?: (id: string) => void;
  selected?: boolean;
  children: ReactNode;
}) {
  const router = useRouter();
  const href = `/notice/?id=${encodeURIComponent(id)}`;

  const handleClick = (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.defaultPrevented) return;
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;

    if (onOpen && window.matchMedia("(min-width: 1280px)").matches) {
      e.preventDefault();
      onOpen(id);
      return;
    }

    const doc = document as DocumentWithVT;
    if (typeof doc.startViewTransition !== "function") return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const sourceCover = e.currentTarget.closest("article")?.querySelector<HTMLElement>("[data-cover]") ?? null;
    if (!sourceCover) return;

    e.preventDefault();
    setCoverTransitionName(sourceCover);

    let targetCover: HTMLElement | null = null;
    try {
      const transition = doc.startViewTransition(async () => {
        router.push(href);
        targetCover = await waitForDetailCover(id, MAX_WAIT_MS);
        setCoverTransitionName(targetCover);
      });
      void transition.finished.finally(() => {
        sourceCover.style.viewTransitionName = "";
        if (targetCover) targetCover.style.viewTransitionName = "";
        if (activeNamedEl === sourceCover || activeNamedEl === targetCover) {
          activeNamedEl = null;
        }
      });
    } catch {
      setCoverTransitionName(null);
      router.push(href);
    }
  };

  return (
    <Link
      href={href}
      aria-current={selected ? "true" : undefined}
      onClick={handleClick}
      className="focus-visible:!outline-none after:absolute after:inset-0 after:content-['']"
    >
      {children}
    </Link>
  );
}
