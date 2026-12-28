"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { NoticeSummary } from "@/shared/api/types";
import { currentParams, pushAddress, replaceAddress } from "@/shared/lib/addressOnly";
import { withQuery } from "@/shared/lib/withQuery";

const PANEL_CLOSE_MS = 200;

/** 목록에서 연 창의 방문 기록에 남기는 표시. 새로고침해도 남아서 뒤로 닫을 수 있다. */
const OPENED_HERE = { panelFromList: true };

function wasOpenedHere(): boolean {
  return Boolean(window.history.state?.panelFromList);
}

export interface SidePanelControlProps {
  open: boolean;
  closing: boolean;
  label: string;
  onClose: () => void;
}

export interface UseNoticePanelOptions {
  /** 현재 화면의 목록 공지들(넘기면 열자마자 표지와 제목을 미리 보여 준다). */
  items?: NoticeSummary[];
  /** 주소 경로가 usePathname()과 다를 때만 지정한다. */
  basePath?: string;
  /** ?open= 을 주소에 넣기 전에 함께 맞출 쿼리 파라미터(예: 검색어 q). */
  beforeOpen?: (nextParams: URLSearchParams) => void;
}

export interface UseNoticePanelResult {
  /** 패널 안에 그릴 공지 id. 닫히는 200ms 동안도 유지되어 내용이 비지 않는다. */
  noticeId: string | null;
  /** 현재 주소에 열려 있는 공지 id(닫히는 중이면 null). */
  activeId: string | null;
  /** 목록에서 찾은 미리보기 공지(없으면 null). */
  preview: NoticeSummary | null;
  /** 패널이 화면에 마운트되어 있는지(닫히는 중 포함). */
  isOpen: boolean;
  /** 닫힘 애니메이션 진행 중 여부. */
  closing: boolean;
  /** 공지 열기. 카드·줄의 onOpen에 바로 넘긴다. */
  open: (id: string) => void;
  /** Esc, X, 바깥 누르기, 브라우저 뒤로가기가 모두 지나는 단일 닫기 함수. */
  close: () => void;
  /** 상세 응답을 받은 뒤 다이얼로그 이름(aria-label)을 공지 제목으로 맞춘다. */
  setTitle: (title: string) => void;
  /** 패널이 열린 채 필터·검색을 바꿀 때 호출하면 닫을 때 뒤로가지 않고 ?open 만 지운다. */
  detachHistory: () => void;
  /** <SidePanel {...panel.panelProps}> 에 바로 넘긴다. */
  panelProps: SidePanelControlProps;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function findNoticeLinkInMain(noticeId: string): HTMLAnchorElement | null {
  const targetHref = `/notice/?id=${encodeURIComponent(noticeId)}`;
  const root = document.querySelector("main") ?? document;
  const links = root.querySelectorAll<HTMLAnchorElement>("a[href]");
  const found = [...links].filter((link) => link.getAttribute("href") === targetHref);
  // 폰용과 데스크톱용을 함께 그린 화면에서는 숨은 쪽에 초점을 줄 수 없다
  return found.find((link) => link.getClientRects().length > 0) ?? null;
}

function setShellInert(inert: boolean) {
  const shells = document.querySelectorAll<HTMLElement>("[data-app-shell]");
  for (const el of shells) {
    el.inert = inert;
  }
}

/**
 * 1280px 이상에서 ?open=ID 로 옆 창(SidePanel)을 여닫는 공용 훅.
 * /list/, /saved/, /schedule/ 에서 같은 주소·히스토리·움직임·막·초점·inert 동작을 공유한다.
 */
export function useNoticePanel(options: UseNoticePanelOptions = {}): UseNoticePanelResult {
  const { items, basePath, beforeOpen } = options;
  const router = useRouter();
  const pathname = usePathname() || "/list/";
  const params = useSearchParams();

  const resolvedBasePath = useMemo(() => {
    const raw = basePath ?? pathname;
    return raw.endsWith("/") ? raw : `${raw}/`;
  }, [basePath, pathname]);

  const openParam = params.get("open")?.trim() || null;

  const [isXl, setIsXl] = useState<boolean | null>(null);
  const [renderedId, setRenderedId] = useState<string | null>(null);
  const [closing, setClosing] = useState(false);
  const [loadedTitle, setLoadedTitle] = useState("");

  const renderedIdRef = useRef<string | null>(null);
  const closingRef = useRef(false);
  const closeTimerRef = useRef<number | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const initialOpenedIdRef = useRef<string | null>(null);
  const lastOpenedIdRef = useRef<string | null>(null);
  const scrollLockRef = useRef<{
    locked: boolean;
    prevOverflow: string;
    prevPaddingRight: string;
  }>({ locked: false, prevOverflow: "", prevPaddingRight: "" });

  renderedIdRef.current = renderedId;

  const lockBackground = useCallback(() => {
    setShellInert(true);
    if (scrollLockRef.current.locked) return;
    const html = document.documentElement;
    const scrollbarWidth = Math.max(0, window.innerWidth - html.clientWidth);
    scrollLockRef.current = {
      locked: true,
      prevOverflow: html.style.overflow,
      prevPaddingRight: html.style.paddingRight,
    };
    html.style.overflow = "hidden";
    if (scrollbarWidth > 0) {
      html.style.paddingRight = `${scrollbarWidth}px`;
    }
  }, []);

  const unlockBackground = useCallback(() => {
    setShellInert(false);
    if (!scrollLockRef.current.locked) return;
    const html = document.documentElement;
    html.style.overflow = scrollLockRef.current.prevOverflow;
    html.style.paddingRight = scrollLockRef.current.prevPaddingRight;
    scrollLockRef.current.locked = false;
  }, []);

  const restoreFocus = useCallback(() => {
    const initialId = initialOpenedIdRef.current;
    const closedId = lastOpenedIdRef.current;
    const opener = openerRef.current;
    initialOpenedIdRef.current = null;
    lastOpenedIdRef.current = null;
    openerRef.current = null;

    window.requestAnimationFrame(() => {
      // 처음 연 공지와 닫을 때 본 공지가 같고 열었던 요소(예: 달력 알약)가 살아 있으면 그 요소로 돌려준다.
      if (initialId && closedId === initialId && opener?.isConnected) {
        opener.focus({ preventScroll: true });
        return;
      }
      if (closedId) {
        const link = findNoticeLinkInMain(closedId);
        if (link) {
          link.focus({ preventScroll: true });
          return;
        }
      }
      if (opener?.isConnected) {
        opener.focus({ preventScroll: true });
      }
    });
  }, []);

  const finishClose = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    closingRef.current = false;
    renderedIdRef.current = null;
    setClosing(false);
    setRenderedId(null);
    setLoadedTitle("");
    unlockBackground();
    restoreFocus();
  }, [restoreFocus, unlockBackground]);

  const startCloseTransition = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    if (!renderedIdRef.current) {
      closingRef.current = false;
      setClosing(false);
      unlockBackground();
      return;
    }
    if (prefersReducedMotion()) {
      finishClose();
      return;
    }
    closingRef.current = true;
    setClosing(true);
    closeTimerRef.current = window.setTimeout(() => {
      closeTimerRef.current = null;
      finishClose();
    }, PANEL_CLOSE_MS);
  }, [finishClose, unlockBackground]);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const sync = () => setIsXl(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  // 1280px 미만에서 ?open= 주소로 들어오거나 창이 좁아지면 단독 상세(/notice/)로 보낸다.
  useEffect(() => {
    if (isXl === false && openParam) {
      unlockBackground();
      router.replace(`/notice/?id=${encodeURIComponent(openParam)}`);
    }
  }, [isXl, openParam, router, unlockBackground]);

  const activeId = isXl ? openParam : null;

  // 주소의 ?open= 변화(직접 진입, 새로고침, 브라우저 뒤로가기·앞으로가기)를 패널 상태에 반영한다.
  useEffect(() => {
    if (activeId) {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
      closingRef.current = false;
      setClosing(false);
      lastOpenedIdRef.current = activeId;
      setRenderedId(activeId);
      lockBackground();
      return;
    }

    if (renderedIdRef.current && !closingRef.current) startCloseTransition();
  }, [activeId, lockBackground, startCloseTransition]);

  // 페이지 이동("크게 보기" 등)으로 언마운트될 때 배경 잠금을 반드시 푼다.
  useEffect(
    () => () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
      unlockBackground();
    },
    [unlockBackground],
  );

  const open = useCallback(
    (id: string) => {
      const now = currentParams();
      const openNow = now.get("open")?.trim() || null;
      if (openNow === id && !closingRef.current) return;

      if (!renderedIdRef.current || closingRef.current) {
        const active = document.activeElement;
        if (active instanceof HTMLElement && active.closest("[data-app-shell]")) {
          openerRef.current = active;
        }
        initialOpenedIdRef.current = id;
      }
      lastOpenedIdRef.current = id;

      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
      closingRef.current = false;
      setClosing(false);
      setLoadedTitle("");

      const baseParams = new URLSearchParams(now);
      beforeOpen?.(baseParams);
      baseParams.delete("focus");

      const next = new URLSearchParams(baseParams.toString());
      next.set("open", id);
      const href = `${resolvedBasePath}?${next}`;

      if (!openNow) {
        // 아직 주소에 반영되지 않은 조건(예: 0.32초 안의 검색어)이 있으면 현재 기록에 먼저 반영한 뒤 연다.
        now.delete("focus");
        if (baseParams.toString() !== now.toString()) {
          const baseHref = withQuery(resolvedBasePath, baseParams);
          window.history.replaceState(window.history.state, "", baseHref);
        }
        pushAddress(href, OPENED_HERE);
      } else {
        replaceAddress(href, wasOpenedHere() ? OPENED_HERE : null);
      }
    },
    [beforeOpen, resolvedBasePath],
  );

  const close = useCallback(() => {
    // 빠르게 두 번 닫아도 history.back()이 두 번 실행되지 않게 막는다.
    if (closingRef.current || !renderedIdRef.current) return;
    closingRef.current = true;

    startCloseTransition();

    if (wasOpenedHere()) {
      window.history.back();
      return;
    }
    const next = currentParams();
    if (next.has("open")) {
      next.delete("open");
      replaceAddress(withQuery(resolvedBasePath, next));
    }
  }, [resolvedBasePath, startCloseTransition]);

  const detachHistory = useCallback(() => {
    if (!wasOpenedHere()) return;
    window.history.replaceState({ ...window.history.state, panelFromList: false }, "");
  }, []);

  const setTitle = useCallback((title: string) => {
    setLoadedTitle(title);
  }, []);

  const preview = useMemo(() => {
    if (!renderedId || !items?.length) return null;
    return items.find((item) => item.id === renderedId) ?? null;
  }, [items, renderedId]);

  const label = loadedTitle || preview?.title || "공지 상세";
  const isOpen = renderedId !== null;

  const panelProps = useMemo<SidePanelControlProps>(
    () => ({
      open: isOpen,
      closing,
      label,
      onClose: close,
    }),
    [close, closing, isOpen, label],
  );

  return {
    noticeId: renderedId,
    activeId,
    preview,
    isOpen,
    closing,
    open,
    close,
    setTitle,
    detachHistory,
    panelProps,
  };
}
