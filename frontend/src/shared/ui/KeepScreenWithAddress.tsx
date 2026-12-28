"use client";

import { usePathname, useRouter, useSelectedLayoutSegments } from "next/navigation";
import { useEffect, useState } from "react";

const GIVE_UP_MS = 4000;

/**
 * 새로고침한 뒤 뒤로 갔다가 곧바로 앞으로 가면, 늦게 받아 온 앞 화면을 Next가 지금 주소에 덮어씌운다.
 * 주소와 화면이 어긋나면 주소의 화면을 다시 연다. 방문 기록에는 쌓지 않는다.
 * `router.replace`가 씹히면 새로고침한다. 그 전에 다른 것을 누르면 누른 대로 간다.
 */
export function KeepScreenWithAddress() {
  const router = useRouter();
  const address = (usePathname() ?? "").replace(/\/+$/, "") || "/";
  const screen = `/${useSelectedLayoutSegments().join("/")}`;
  // 짧은 주소(`/n/…`)와 없는 주소는 처음부터 화면의 이름과 다르다
  const [landed] = useState({ address, screen });

  useEffect(() => {
    if (address === screen || (address === landed.address && screen === landed.screen)) return;
    router.replace(window.location.pathname + window.location.search, { scroll: false });
    const timer = window.setTimeout(() => window.location.reload(), GIVE_UP_MS);
    const stop = () => window.clearTimeout(timer);
    window.addEventListener("click", stop, { capture: true, once: true });
    return () => {
      stop();
      window.removeEventListener("click", stop, { capture: true });
    };
  }, [address, landed, router, screen]);

  return null;
}
