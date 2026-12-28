"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { KAKAO_LOGIN_ATTEMPT_KEY } from "@/shared/lib/lastSeen";
import { api } from "@/shared/api/client";
import { BUTTON_TEXT } from "@/shared/ui/buttons";


function withKakaoOkParam(rawPath: string): string {
  const safe = rawPath.startsWith("/") && !rawPath.startsWith("//") ? rawPath : "/";
  const hashIndex = safe.indexOf("#");
  const withoutHash = hashIndex >= 0 ? safe.slice(0, hashIndex) : safe;
  const hash = hashIndex >= 0 ? safe.slice(hashIndex) : "";
  const queryIndex = withoutHash.indexOf("?");
  const pathname = queryIndex >= 0 ? withoutHash.slice(0, queryIndex) : withoutHash;
  const sp = new URLSearchParams(queryIndex >= 0 ? withoutHash.slice(queryIndex + 1) : "");
  sp.set("kakao", "ok");
  return `${pathname}?${sp.toString()}${hash}`;
}

function kakaoLoginHref(next = "/"): string {
  const dest = withKakaoOkParam(next);
  return `/api/v1/auth/kakao/login?next=${encodeURIComponent(dest)}`;
}

function KakaoSymbol() {
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 18 18"
      aria-hidden="true"
      className="shrink-0 text-fg-kakao"
    >
      <path
        fill="currentColor"
        d="M9 2.4C4.86 2.4 1.5 5.02 1.5 8.26c0 2.11 1.42 3.96 3.56 4.99l-.88 3.22c-.08.28.25.51.5.34l3.93-2.74c.13.01.26.01.39.01 4.14 0 7.5-2.62 7.5-5.82S13.14 2.4 9 2.4Z"
      />
    </svg>
  );
}

function SpinnerSymbol() {
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 18 18"
      aria-hidden="true"
      className="shrink-0 animate-spin text-fg-kakao motion-reduce:animate-none"
    >
      <circle
        cx="9"
        cy="9"
        r="6.5"
        fill="none"
        stroke="currentColor"
        strokeOpacity="0.25"
        strokeWidth="2.2"
      />
      <path
        fill="none"
        stroke="currentColor"
        strokeLinecap="round"
        strokeWidth="2.2"
        d="M9 2.5a6.5 6.5 0 0 1 6.5 6.5"
      />
    </svg>
  );
}

/**
 * 카카오 로그인 링크 버튼.
 * 서버에 카카오 설정이 켜져 있고 아직 카카오로 로그인하지 않았을 때만 보인다.
 */
export function KakaoLoginButton({
  next,
  variant = "official",
  className = "",
}: {
  next?: string;
  variant?: "official" | "solid" | "text";
  className?: string;
}) {
  const pathname = usePathname() || "/";
  const [currentUrl, setCurrentUrl] = useState<string>(pathname);
  const [pending, setPending] = useState(false);
  const lockedRef = useRef(false);

  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: api.getMeta });
  const { data: me, isPending: mePending } = useQuery({ queryKey: ["me"], queryFn: api.getMe });

  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    sp.delete("kakao");
    const qs = sp.toString();
    setCurrentUrl(`${window.location.pathname || pathname}${qs ? `?${qs}` : ""}`);
  }, [pathname]);

  useEffect(() => {
    const reset = () => {
      lockedRef.current = false;
      setPending(false);
    };
    window.addEventListener("pageshow", reset);
    return () => window.removeEventListener("pageshow", reset);
  }, []);

  if (!meta?.kakao_configured || mePending || me?.student?.is_kakao_linked) {
    return null;
  }

  const href = kakaoLoginHref(next ?? currentUrl);

  const handleClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    if (lockedRef.current) {
      e.preventDefault();
      return;
    }
    lockedRef.current = true;
    setPending(true);
    try {
      window.sessionStorage.setItem(KAKAO_LOGIN_ATTEMPT_KEY, "1");
    } catch {
      // sessionStorage를 쓸 수 없는 환경에서도 로그인 이동은 진행한다.
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLAnchorElement>) => {
    if (lockedRef.current && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
    }
  };

  if (variant === "text") {
    return (
      <a
        href={href}
        aria-busy={pending || undefined}
        aria-disabled={pending || undefined}
        onClick={handleClick}
        onKeyDown={handleKeyDown}
        className={`${BUTTON_TEXT} px-3 transition-[color,transform,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 ${pending ? "pointer-events-none opacity-60" : ""} ${className}`.trim()}
      >
        카카오 로그인
      </a>
    );
  }

  return (
    <a
      href={href}
      aria-busy={pending || undefined}
      aria-disabled={pending || undefined}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      className={`flex min-h-12 w-full items-center justify-center gap-2 rounded-[8px] ps-3.5 pe-4 text-[16px] font-bold leading-[1.35] text-fg-kakao transition-[background-color,transform,opacity] duration-150 ease-out motion-reduce:transition-none motion-reduce:active:scale-100 ${
        pending
          ? "pointer-events-none scale-[0.98] bg-kakao-pressed opacity-80 motion-reduce:scale-100"
          : "bg-kakao hover:bg-kakao-pressed active:scale-[0.98] active:bg-kakao-pressed"
      } ${className}`.trim()}
    >
      {pending ? <SpinnerSymbol /> : <KakaoSymbol />}
      <span className="text-fg-kakao/85">카카오 로그인</span>
    </a>
  );
}
