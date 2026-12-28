"use client";

import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

const STORAGE_KEY = "bimadi-nav-origin";
const HISTORY_BACK_KEY = "__bimadiCanGoBack";

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

type HistoryPlan = { data: unknown; commit: () => void };
type HistoryListener = (op: "push" | "replace", data: unknown) => HistoryPlan;
let historyPatched = false;
let historyListener: HistoryListener | null = null;

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSameOriginReferrer(): boolean {
  if (typeof document === "undefined" || !document.referrer) return false;
  try {
    return new URL(document.referrer).origin === window.location.origin;
  } catch {
    return false;
  }
}

function readHistoryMark(state: unknown): boolean | null {
  if (!isPlainRecord(state)) return null;
  const value = state[HISTORY_BACK_KEY];
  return typeof value === "boolean" ? value : null;
}

function withHistoryMark(data: unknown, canGoBack: boolean): unknown {
  if (data === null || data === undefined) return { [HISTORY_BACK_KEY]: canGoBack };
  if (!isPlainRecord(data)) return data;
  return { ...data, [HISTORY_BACK_KEY]: canGoBack };
}

/** Next는 화면을 다시 받으면 같은 주소의 기록을 새로 적으면서 우리가 남긴 표시를 지운다. */
function keepMarks(data: unknown, url: string | URL | null | undefined): unknown {
  const before: unknown = window.history.state;
  if (!isPlainRecord(data) || !isPlainRecord(before)) return data;
  if (url && new URL(url, window.location.href).href !== window.location.href) return data;
  return { ...before, ...data };
}

function installHistoryObserver() {
  if (historyPatched || typeof window === "undefined") return;
  historyPatched = true;
  const nativePush = window.history.pushState.bind(window.history);
  const nativeReplace = window.history.replaceState.bind(window.history);

  window.history.pushState = function pushState(data, unused, url) {
    const plan = historyListener ? historyListener("push", data) : null;
    const nextData = plan ? plan.data : data;
    const result =
      arguments.length >= 3 ? nativePush(nextData, unused, url) : nativePush(nextData, unused);
    plan?.commit();
    return result;
  };

  window.history.replaceState = function replaceState(data, unused, url) {
    const kept = keepMarks(data, url);
    const plan = historyListener ? historyListener("replace", kept) : null;
    const nextData = plan ? plan.data : kept;
    const result =
      arguments.length >= 3
        ? nativeReplace(nextData, unused, url)
        : nativeReplace(nextData, unused);
    plan?.commit();
    return result;
  };
}

function isNoticeDetailPath(pathname: string): boolean {
  return (
    pathname === "/notice" ||
    pathname.startsWith("/notice/") ||
    pathname.startsWith("/notices/") ||
    pathname.startsWith("/n/")
  );
}

function isQuestionDetailPath(pathname: string): boolean {
  return pathname === "/ask/view" || pathname.startsWith("/ask/view/");
}

function isSearchPath(pathname: string): boolean {
  return pathname === "/search" || pathname.startsWith("/search/");
}

function matchPrimaryNav(pathname: string): string | null {
  if (pathname === "/upcoming" || pathname.startsWith("/upcoming/")) return "/list/";
  if (pathname === "/") return "/";
  if (pathname === "/list" || pathname.startsWith("/list/")) return "/list/";
  if (pathname === "/ask" || pathname === "/ask/" || pathname.startsWith("/theme")) return "/ask/";
  if (pathname === "/saved" || pathname.startsWith("/saved/")) {
    return "/saved/";
  }
  if (pathname === "/schedule" || pathname.startsWith("/schedule/")) {
    return "/schedule/";
  }
  if (
    pathname === "/meals" ||
    pathname.startsWith("/meals/") ||
    pathname === "/campus" ||
    pathname.startsWith("/campus/") ||
    pathname === "/reservations" ||
    pathname.startsWith("/reservations/")
  ) {
    return "/meals/";
  }
  if (
    pathname === "/me" ||
    pathname.startsWith("/me/") ||
    pathname.startsWith("/privacy") ||
    pathname.startsWith("/terms")
  ) {
    return "/me/";
  }
  return null;
}

interface NavOriginState {
  activeNav: string | null;
  canGoBack: boolean;
}

const NavOriginContext = createContext<NavOriginState>({ activeNav: null, canGoBack: false });

export function NavOriginProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const [origin, setOrigin] = useState<string | null>(null);
  const [canGoBack, setCanGoBack] = useState(false);
  const currentCanGoBackRef = useRef(false);

  const directNav = isSearchPath(pathname) ? "/search/" : matchPrimaryNav(pathname);
  const isNoticeDetail = isNoticeDetailPath(pathname);
  const isQuestionDetail = isQuestionDetailPath(pathname);
  const isDetail = isNoticeDetail || isQuestionDetail;

  useBeforePaint(() => {
    let mounted = true;
    // Next의 HistoryUpdater는 useInsertionEffect에서 history를 갱신하므로 상태 반영은 마이크로태스크로 미룬다.
    const syncCanGoBack = (next: boolean) => {
      currentCanGoBackRef.current = next;
      queueMicrotask(() => {
        if (mounted) setCanGoBack(currentCanGoBackRef.current);
      });
    };

    const existing = readHistoryMark(window.history.state);
    const initial = existing !== null ? existing : isSameOriginReferrer();

    currentCanGoBackRef.current = initial;
    setCanGoBack(initial);

    if (existing === null) {
      try {
        window.history.replaceState(withHistoryMark(window.history.state, initial), "");
      } catch {
        // history.state를 쓸 수 없는 환경에서는 메모리 상태만 쓴다.
      }
    }

    installHistoryObserver();
    historyListener = (op, data) => {
      if (op === "push") {
        return {
          data: withHistoryMark(data, true),
          commit: () => syncCanGoBack(true),
        };
      }
      const incoming = readHistoryMark(data);
      const next = incoming ?? currentCanGoBackRef.current;
      return {
        data: incoming !== null ? data : withHistoryMark(data, next),
        commit: () => syncCanGoBack(next),
      };
    };

    const onPopState = (event: PopStateEvent) => {
      const mark = readHistoryMark(event.state ?? window.history.state);
      const next = mark ?? false;
      currentCanGoBackRef.current = next;
      setCanGoBack(next);
    };

    const onPageShow = () => {
      const mark = readHistoryMark(window.history.state);
      if (mark !== null) {
        currentCanGoBackRef.current = mark;
        setCanGoBack(mark);
      }
    };

    window.addEventListener("popstate", onPopState);
    window.addEventListener("pageshow", onPageShow);

    return () => {
      mounted = false;
      historyListener = null;
      window.removeEventListener("popstate", onPopState);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, []);

  useEffect(() => {
    if (!isDetail) {
      setOrigin(directNav);
      try {
        if (directNav) window.sessionStorage.setItem(STORAGE_KEY, directNav);
        else window.sessionStorage.removeItem(STORAGE_KEY);
      } catch {
        // sessionStorage를 쓸 수 없는 환경에서는 메모리 상태만 쓴다.
      }
      return;
    }

    setOrigin((prev) => {
      if (prev !== null) return prev;
      try {
        return window.sessionStorage.getItem(STORAGE_KEY);
      } catch {
        return null;
      }
    });
  }, [directNav, isDetail]);

  const activeNav = isNoticeDetail
    ? origin === "/search/"
      ? null
      : (origin ?? "/")
    : isQuestionDetail
      ? origin === "/search/"
        ? null
        : (origin ?? "/ask/")
      : directNav === "/search/"
        ? null
        : directNav;

  return <NavOriginContext.Provider value={{ activeNav, canGoBack }}>{children}</NavOriginContext.Provider>;
}

export function useActiveNavHref(): string | null {
  const pathname = usePathname() || "/";
  const { activeNav } = useContext(NavOriginContext);
  if (isSearchPath(pathname)) return null;
  if (isNoticeDetailPath(pathname) || isQuestionDetailPath(pathname)) return activeNav;
  return matchPrimaryNav(pathname);
}

/** 앱 안에서 들어온 화면이면 온 곳으로 돌아가고, 공유 링크로 바로 들어왔으면 fallbackHref로 간다. */
export function useSmartBack(fallbackHref = "/"): () => void {
  const router = useRouter();
  const { canGoBack } = useContext(NavOriginContext);
  return useCallback(() => {
    const mark = typeof window !== "undefined" ? readHistoryMark(window.history.state) : null;
    if ((mark ?? canGoBack) && window.history.length > 1) router.back();
    else router.push(fallbackHref);
  }, [canGoBack, fallbackHref, router]);
}
