"use client";

import { useQueryClient } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { api } from "@/shared/api/client";
import { NotAgreed, askTerms } from "@/features/terms/agreement";
import { useToast } from "@/shared/ui/Toast";
import { KAKAO_LOGIN_ATTEMPT_KEY } from "@/shared/lib/lastSeen";

const REFRESH_KEYS = ["me", "bookmarks", "notices", "search", "calendar", "term"] as const;

/** 주소에서 로그인 결과를 지운다. 다시 열었을 때 또 알리지 않게 한다. */
function forgetStatus() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("kakao")) return;
  url.searchParams.delete("kakao");
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

/** 카카오 로그인 콜백 뒤 주소의 kakao 값을 읽어 토스트로 한 번 알리고 관련 데이터를 다시 읽는다. */
export function KakaoAuthToast() {
  const qc = useQueryClient();
  const pathname = usePathname();
  const toast = useToast();
  const joining = useRef(false);

  useEffect(() => {
    const refreshAll = () => {
      for (const key of REFRESH_KEYS) {
        qc.invalidateQueries({ queryKey: [key] });
      }
    };

    const url = new URL(window.location.href);
    const status = url.searchParams.get("kakao");

    if (status) {
      // 약관을 묻는 동안에는 남겨 둔다. 새로고침해도 이어서 가입할 수 있다
      if (status !== "terms") forgetStatus();
      try {
        window.sessionStorage.removeItem(KAKAO_LOGIN_ATTEMPT_KEY);
      } catch {
        // ignore
      }

      if (status === "ok") {
        refreshAll();
      } else if (status === "terms") {
        // 카카오로 처음 온 사람이다. 동의해야 계정이 생긴다
        if (joining.current) return;
        joining.current = true;
        askTerms()
          .then((version) => api.joinWithKakao(version))
          .then(refreshAll)
          .catch((error: unknown) => {
            if (error instanceof NotAgreed) {
              toast("로그인을 취소했어요");
              void api.cancelKakaoJoin().catch(() => {});
            } else toast("로그인하지 못했어요", { failed: true });
          })
          .finally(() => {
            joining.current = false;
            forgetStatus();
          });
      } else if (status === "cancel") {
        toast("로그인을 취소했어요");
      } else if (status === "error") {
        toast("로그인하지 못했어요", { failed: true });
      }
      return;
    }

    let hadAttempt = false;
    try {
      hadAttempt = window.sessionStorage.getItem(KAKAO_LOGIN_ATTEMPT_KEY) === "1";
      if (hadAttempt) window.sessionStorage.removeItem(KAKAO_LOGIN_ATTEMPT_KEY);
    } catch {
      // ignore
    }
    if (!hadAttempt) return;

    qc.fetchQuery({ queryKey: ["me"], queryFn: api.getMe, staleTime: 0 })
      .then((me) => {
        if (me?.student?.is_kakao_linked) {
          refreshAll();
        }
      })
      .catch(() => {
        // ignore
      });
  }, [pathname, qc, toast]);

  return null;
}
