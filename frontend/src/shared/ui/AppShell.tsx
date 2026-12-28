"use client";

import {
  CalendarBlank,
  CaretLeft,
  Compass,
  House,
  ListBullets,
  User,
} from "@phosphor-icons/react";
import Link from "next/link";
import { type ReactNode, useContext, useEffect, useState } from "react";
import { useActiveNavHref } from "@/shared/lib/navOrigin";
import { Logo } from "./Logo";
import { RailFoot } from "./railFoot";

/** 한 메뉴가 한 가지 일을 맡는다. */
const NAV_ITEMS = [
  { href: "/", label: "홈", icon: House },
  { href: "/list/", label: "공지", icon: ListBullets },
  { href: "/ask/", label: "가이드", icon: Compass },
  { href: "/schedule/", label: "일정", icon: CalendarBlank },
  { href: "/me/", label: "마이", icon: User },
] as const;

/** 메뉴에 없는 화면이 속한 메뉴 */
const HOME_OF: Record<string, string> = { "/saved/": "/me/", "/meals/": "/", "/theme/": "/ask/" };

export const TOP_BAR_ICON_BUTTON =
  "inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-[8px] text-fg-neutral hover:bg-layer-fill-pressed";

const RAIL_ITEM =
  "flex min-h-[56px] w-full flex-col items-center justify-center gap-1 rounded-[8px] text-[11px] font-semibold transition-colors lg:min-h-11 lg:flex-row lg:justify-start lg:gap-3 lg:px-3 lg:text-[15px]";

/** `relative`가 있어야 안의 `absolute`와 `sr-only`까지 화면 높이에서 잘린다. */
const FIT_CLASSES = {
  lg: "relative [@media(min-width:1024px)_and_(min-height:700px)]:h-[100dvh] [@media(min-width:1024px)_and_(min-height:700px)]:overflow-hidden [@media(min-width:1024px)_and_(min-height:700px)]:pb-0",
  xl: "relative [@media(min-width:1280px)_and_(min-height:700px)]:h-[100dvh] [@media(min-width:1280px)_and_(min-height:700px)]:overflow-hidden [@media(min-width:1280px)_and_(min-height:700px)]:pb-0",
} as const;

export function AppShell({
  children,
  variant = "root",
  title,
  backHref,
  onBack,
  actions,
  hideMobileHeader = false,
  hideMobileNav = false,
  fit = false,
}: {
  children: ReactNode;
  variant?: "root" | "standard";
  title?: string;
  backHref?: string;
  onBack?: () => void;
  actions?: ReactNode;
  hideMobileHeader?: boolean;
  hideMobileNav?: boolean;
  /** 화면 높이에 딱 맞추고 페이지를 넘기지 않는다. "lg"는 1024px부터, "xl"(또는 true)은 1280px부터(높이 700px 이상). */
  fit?: boolean | "lg" | "xl";
}) {
  const railFoot = useContext(RailFoot);
  const origin = useActiveNavHref();
  const activeNav = origin ? (HOME_OF[origin] ?? origin) : origin;
  const fitMode = fit === true ? "xl" : fit || null;
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const topBarBg = scrolled
    ? "bg-[color-mix(in_srgb,var(--color-bg-layer-basement)_94%,transparent)] backdrop-blur-md"
    : "bg-layer-basement";

  return (
    <div data-app-shell className="min-h-[100dvh] bg-layer-basement text-fg-neutral">
      {/* 폰 상단바 (SEED Top Navigation: Root / Standard, 높이 56, 좌우 16, 바탕과 같은 색) */}
      {!hideMobileHeader && (
        <header className={`sticky top-0 z-30 flex min-h-14 items-center justify-between gap-2 px-5 py-1.5 md:hidden ${topBarBg}`}>
          {variant === "standard" ? (
            <>
              {backHref ? (
                <Link href={backHref} aria-label="뒤로가기" className={`-ml-2.5 ${TOP_BAR_ICON_BUTTON}`}>
                  <CaretLeft size={24} aria-hidden />
                </Link>
              ) : (
                <button type="button" onClick={onBack} aria-label="뒤로가기" className={`-ml-2.5 ${TOP_BAR_ICON_BUTTON}`}>
                  <CaretLeft size={24} aria-hidden />
                </button>
              )}
              <div className="min-w-0 flex-1 px-1">
                {title ? (
                  <span className="block truncate text-[16px] font-bold leading-[22px] tracking-[-0.015em] text-fg-neutral">
                    {title}
                  </span>
                ) : null}
              </div>
              {actions ? <div className="-mr-2.5 flex shrink-0 items-center gap-1">{actions}</div> : null}
            </>
          ) : (
            <>
              <div className="flex min-w-0 flex-1 items-center">
                {title ? (
                  <span
                    aria-hidden
                    className="truncate text-[24px] font-bold leading-[32px] tracking-[-0.025em] text-fg-neutral"
                  >
                    {title}
                  </span>
                ) : (
                  <Logo size={28} named />
                )}
              </div>
              <div className="-mr-2.5 flex shrink-0 items-center gap-1">
                {actions}
              </div>
            </>
          )}
        </header>
      )}

      <div className={`flex ${hideMobileHeader ? "min-h-[100dvh]" : "min-h-[calc(100dvh-3.5rem)]"} md:min-h-[100dvh]`}>
        {/* 768px부터 왼쪽 메뉴. 1024px부터 이름을 옆에 둔다 */}
        <div className="hidden w-[76px] shrink-0 md:block lg:w-[200px]">
          <aside
            aria-label="메뉴"
            className="sticky top-0 flex h-[100dvh] flex-col gap-6 overflow-y-auto border-r border-stroke-neutral-muted px-2 py-5 lg:px-4"
          >
            <Link href="/" className="inline-flex min-h-11 items-center justify-center rounded-[8px] lg:justify-start lg:px-3">
              <Logo size={28} className="lg:!hidden" />
              <Logo size={28} named className="!hidden lg:!inline-flex" />
            </Link>
            <nav aria-label="주요 메뉴" className="flex flex-col gap-1">
              {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
                const active = activeNav === href;
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={`${RAIL_ITEM} ${active ? "text-fg-neutral" : "text-fg-neutral-subtle hover:text-fg-neutral"}`}
                  >
                    <Icon size={22} weight={active ? "fill" : "regular"} aria-hidden className="shrink-0" />
                    <span>{label}</span>
                  </Link>
                );
              })}
            </nav>
            {railFoot}
          </aside>
        </div>

        <main
          className={`min-w-0 flex-1 md:pb-8 ${
            hideMobileNav
              ? hideMobileHeader
                ? "pb-[calc(32px+var(--safe-bottom))]"
                : "pb-[calc(88px+var(--safe-bottom))]"
              : "pb-[calc(72px+var(--safe-bottom))]"
          } ${fitMode ? FIT_CLASSES[fitMode] : ""}`}
        >
          {children}
        </main>
      </div>

      {/* 폰 아래 메뉴 */}
      {!hideMobileNav && (
        <nav
          aria-label="하단 메뉴"
          className="keep-bottom fixed inset-x-0 bottom-0 z-30 border-t border-stroke-neutral-muted bg-layer-basement pb-[var(--safe-bottom)] md:hidden"
        >
          <div className="grid h-[60px] grid-cols-5">
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = activeNav === href;
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={`flex min-w-0 flex-col items-center justify-center gap-0.5 px-0.5 text-[11px] font-semibold tracking-[-0.02em] transition-colors ${
                    active ? "text-fg-neutral" : "text-fg-neutral-subtle"
                  }`}
                >
                  <Icon size={22} weight={active ? "fill" : "regular"} aria-hidden />
                  <span className="max-w-full truncate whitespace-nowrap">{label}</span>
                </Link>
              );
            })}
          </div>
        </nav>
      )}
    </div>
  );
}
