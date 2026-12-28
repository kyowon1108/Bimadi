"use client";

import { useState } from "react";
import { KakaoLoginButton } from "@/features/auth/KakaoLoginButton";
import type { StudentProfile } from "@/shared/api/types";
import { BUTTON_PRIMARY, BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { ListRow } from "@/shared/ui/List";
import { Sheet } from "@/shared/ui/Sheet";
import { Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { ThemeRow } from "./ThemeRow";
import { useAccountActions } from "./useAccountActions";

const PRESS_MOTION =
  "transition-[background-color,color,transform,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";
const CRITICAL_SOLID_BUTTON = `inline-flex min-h-12 items-center justify-center rounded-[8px] bg-critical-solid px-4 text-[16px] font-bold leading-[1.35] text-fg-on-brand hover:opacity-90 disabled:opacity-50 ${PRESS_MOTION}`;

const QUIET =
  "inline-flex min-h-11 min-w-11 items-center rounded-[6px] text-[13px] hover:text-fg-neutral disabled:pointer-events-none disabled:opacity-50";

/** 카카오 로그인, 화면 테마, 안내(폰에서만). 로그아웃과 회원 탈퇴는 맨 아래에 작은 글자로 둔다. */
export function UtilitySection({
  ready,
  loadFailed,
  student,
  kakaoConfigured,
  onOpenReport,
  onResetLocal,
}: {
  ready: boolean;
  loadFailed: boolean;
  student: StudentProfile | null | undefined;
  kakaoConfigured: boolean;
  onOpenReport: () => void;
  onResetLocal: () => void;
}) {
  const account = useAccountActions(onResetLocal);
  const [askingLogout, setAskingLogout] = useState(false);
  const isKakao = Boolean(student?.is_kakao_linked);
  const hasGuestSavedData = Boolean(student && !isKakao);

  return (
    <>
      <div className="flex flex-col gap-6">
        {!ready && !loadFailed && !isKakao ? (
          <SkeletonGroup>
            <Skeleton className="h-12 w-full !rounded-[8px] md:max-w-[360px]" />
            <div className="mt-2 flex h-5 items-center">
              <Skeleton className="h-3.5 w-44" />
            </div>
          </SkeletonGroup>
        ) : ready && !isKakao && kakaoConfigured ? (
          <div>
            <KakaoLoginButton className="md:max-w-[360px]" />
            <p className="mt-2 text-[13px] leading-[20px] tracking-[-0.015em] text-fg-neutral-muted">
              다른 기기에서도 찜과 일정 보기
            </p>
          </div>
        ) : null}

        <div className="border-t border-stroke-neutral-muted">
          <ThemeRow />
          {/* 1024px부터는 왼쪽 메뉴 아래(RailLinks)에 같은 것이 있다 */}
          <div className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted lg:hidden">
            <ListRow title="의견 보내기" onClick={onOpenReport} />
            <ListRow title="이용약관" href="/terms/" />
            <ListRow title="개인정보 처리방침" href="/privacy/" />
          </div>
        </div>

        {isKakao && (
          <div className="flex items-center gap-3 border-t border-stroke-neutral-muted pt-3">
            <button
              type="button"
              aria-haspopup="dialog"
              disabled={account.logoutPending}
              onClick={() => setAskingLogout(true)}
              className={`${QUIET} text-fg-neutral-muted`}
            >
              로그아웃
            </button>
            <span aria-hidden className="h-3 w-px bg-stroke-neutral-weak" />
            <button
              type="button"
              aria-haspopup="dialog"
              disabled={account.deletePending}
              onClick={account.openLeave}
              className={`${QUIET} text-fg-neutral-subtle`}
            >
              회원 탈퇴
            </button>
          </div>
        )}
        {hasGuestSavedData && (
          <div className="border-t border-stroke-neutral-muted pt-3">
            <button
              type="button"
              aria-haspopup="dialog"
              disabled={account.deletePending}
              onClick={account.openLeave}
              className={`${QUIET} text-fg-neutral-subtle`}
            >
              내 정보 지우기
            </button>
          </div>
        )}
      </div>

      <Sheet
        open={askingLogout}
        onClose={() => setAskingLogout(false)}
        title="로그아웃할까요?"
        footer={
          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() => setAskingLogout(false)}
              className={`${BUTTON_SECONDARY} w-full ${PRESS_MOTION}`}
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => {
                setAskingLogout(false);
                account.logout();
              }}
              className={`${BUTTON_PRIMARY} w-full`}
            >
              로그아웃
            </button>
          </div>
        }
      >
        <p className="text-[16px] leading-[1.5] text-fg-neutral-muted">이 기기의 마감 알림도 꺼져요.</p>
      </Sheet>

      {/* 되돌릴 수 없는 삭제/탈퇴 확인만 데스크톱에서도 전체 확인 창으로 연다. */}
      <Sheet
        open={account.leaving}
        onClose={account.closeLeave}
        title={isKakao ? "탈퇴할까요?" : "내 정보를 지울까요?"}
        footer={
          <div className="grid grid-cols-[3fr_7fr] gap-3">
            <button
              type="button"
              onClick={account.closeLeave}
              className={`${BUTTON_SECONDARY} w-full ${PRESS_MOTION}`}
            >
              취소
            </button>
            <button
              type="button"
              disabled={account.deletePending}
              onClick={account.confirmDelete}
              className={`${CRITICAL_SOLID_BUTTON} w-full`}
            >
              {isKakao ? "탈퇴" : "지우기"}
            </button>
          </div>
        }
      >
        <p className="text-[16px] leading-[1.5] text-fg-neutral-muted">
          내 정보와 찜한 공지가 지워지고 되돌릴 수 없어요.
        </p>
      </Sheet>
    </>
  );
}
