"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactNode, useEffect, useLayoutEffect, useState } from "react";
import { isFinalError } from "@/shared/api/client";
import { KakaoAuthToast } from "@/features/auth/KakaoAuthToast";
import { TermsGate } from "@/features/terms/TermsGate";
import { MovedHere } from "@/features/moved/MovedHere";
import { RailLinks } from "@/features/reports/RailLinks";
import { DeviceKeeper } from "@/features/reminders/DeviceKeeper";
import { readTheme } from "@/shared/lib/theme";
import { recallLastSeen, rememberLastSeen } from "@/shared/lib/lastSeen";
import { NavOriginProvider } from "@/shared/lib/navOrigin";
import { KeepBottomInPlace } from "@/shared/ui/KeepBottomInPlace";
import { KeepScreenWithAddress } from "@/shared/ui/KeepScreenWithAddress";
import { RailFoot } from "@/shared/ui/railFoot";
import { ToastProvider } from "@/shared/ui/Toast";

const RAIL_FOOT = <RailLinks />;
const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            // 공지를 오래 읽고 돌아와도 목록이 그대로 있게 한다
            gcTime: 3_600_000,
            // 끊긴 채로 불러오는 척 기다리지 않고 바로 실패를 알린다. 망이 돌아오면 다시 읽는다
            networkMode: "always",
            refetchOnReconnect: true,
            // 어제 열어 둔 화면으로 돌아왔을 때 남은 날짜가 틀리지 않게 한다.
            refetchOnWindowFocus: true,
            // 켜 둔 채 자정을 넘긴 화면도 다시 읽는다. 가려진 화면에서는 쉰다.
            refetchInterval: 600_000,
            retry: (count, error) => count < 1 && !isFinalError(error),
          },
          mutations: { networkMode: "always" },
        },
      }),
  );

  useBeforePaint(() => {
    recallLastSeen(client);
    const remember = () => {
      if (document.visibilityState === "hidden") rememberLastSeen(client);
    };
    const leave = () => rememberLastSeen(client);
    document.addEventListener("visibilitychange", remember);
    window.addEventListener("pagehide", leave);
    return () => {
      document.removeEventListener("visibilitychange", remember);
      window.removeEventListener("pagehide", leave);
    };
  }, [client]);

  useEffect(() => {
    const saved = readTheme();
    if (saved !== "system") document.documentElement.setAttribute("data-theme", saved);
  }, []);

  return (
    <QueryClientProvider client={client}>
      <NavOriginProvider>
        <ToastProvider>
          <TermsGate />
          <KakaoAuthToast />
          <DeviceKeeper />
          <MovedHere />
          <KeepBottomInPlace />
          <KeepScreenWithAddress />
          <RailFoot.Provider value={RAIL_FOOT}>{children}</RailFoot.Provider>
        </ToastProvider>
      </NavOriginProvider>
    </QueryClientProvider>
  );
}
