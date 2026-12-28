"use client";

import { type JSX, type RefObject, useEffect, useId, useLayoutEffect, useRef } from "react";
import { PRIVACY_CONTACT } from "@/features/privacy/PrivacyContent";
import {
  POLICY_ARTICLES,
  POLICY_EFFECTIVE,
  POLICY_HIGHLIGHTS,
  POLICY_INTRO,
} from "@/features/privacy/policyText";
import { Checkbox } from "@/shared/ui/Checkbox";
import { LegalDocument } from "./LegalDocument";
import { TERMS_ARTICLES, TERMS_EFFECTIVE, TERMS_HIGHLIGHTS } from "./termsText";

export type AgreementView = "consent" | "terms" | "privacy";

const PRIVACY_SUMMARY: readonly [label: string, value: string][] = [
  ["저장하는 정보", "닉네임, 학과, 학년, 재학 상태, 찜한 공지"],
  ["보관 기간", "탈퇴할 때까지 (로그인하지 않으면 31일)"],
  ["받지 않는 정보", "실명, 학번, 전화번호"],
];

export function AgreementBody({
  open,
  busy = false,
  view,
  onChangeView,
  termsAgreed,
  onChangeTermsAgreed,
  ageAgreed,
  onChangeAgeAgreed,
  backBtnRef,
}: {
  open: boolean;
  busy?: boolean;
  view: AgreementView;
  onChangeView: (next: AgreementView) => void;
  termsAgreed: boolean;
  onChangeTermsAgreed: (next: boolean) => void;
  ageAgreed: boolean;
  onChangeAgeAgreed: (next: boolean) => void;
  backBtnRef: RefObject<HTMLButtonElement | null>;
}): JSX.Element {
  const idBase = useId();
  const termsBtnRef = useRef<HTMLButtonElement | null>(null);
  const privacyBtnRef = useRef<HTMLButtonElement | null>(null);
  const returnFocusRef = useRef<"terms" | "privacy" | null>(null);

  const allAgreed = termsAgreed && ageAgreed;

  useEffect(() => {
    if (!open) {
      returnFocusRef.current = null;
    }
  }, [open]);

  // 창 안의 약관/처리방침 보기에서 돌아오면 열었던 단추로 초점을 돌려준다.
  useLayoutEffect(() => {
    if (!open) return;
    if (view !== "consent") {
      backBtnRef.current?.focus({ preventScroll: true });
      return;
    }
    const target = returnFocusRef.current;
    if (!target) return;
    returnFocusRef.current = null;
    const btn = target === "terms" ? termsBtnRef.current : privacyBtnRef.current;
    if (btn?.isConnected) btn.focus({ preventScroll: true });
  }, [backBtnRef, open, view]);

  // 문서 보기 중 Esc를 누르면 창 전체를 닫지 않고 동의 화면으로 돌아온다.
  useEffect(() => {
    if (!open || view === "consent") return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      onChangeView("consent");
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onChangeView, open, view]);

  const openDoc = (next: "terms" | "privacy") => {
    returnFocusRef.current = next;
    onChangeView(next);
  };

  const toggleAll = (next: boolean) => {
    onChangeTermsAgreed(next);
    onChangeAgeAgreed(next);
  };

  if (view === "terms") {
    return (
      <div
        key="terms"
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-[calc(16px+var(--safe-bottom))] md:px-6 md:pb-6"
      >
        <LegalDocument
          title="이용약관"
          effectiveDate={TERMS_EFFECTIVE}
          highlights={TERMS_HIGHLIGHTS}
          highlightColumns={4}
          highlightsLabel="주요 이용약관"
          articles={TERMS_ARTICLES}
          embedded
          idPrefix={`${idBase}-terms-`}
        />
      </div>
    );
  }

  if (view === "privacy") {
    return (
      <div
        key="privacy"
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-[calc(16px+var(--safe-bottom))] md:px-6 md:pb-6"
      >
        <LegalDocument
          title="개인정보 처리방침"
          effectiveDate={POLICY_EFFECTIVE}
          highlights={POLICY_HIGHLIGHTS}
          highlightColumns={3}
          highlightsLabel="주요 개인정보 처리 표시"
          intro={POLICY_INTRO}
          articles={POLICY_ARTICLES}
          contactEmail={PRIVACY_CONTACT}
          contactArticleId="officer"
          embedded
          idPrefix={`${idBase}-privacy-`}
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3 pb-1">
      <div className="border-b border-stroke-neutral-muted pb-3">
        <Checkbox
          id={`${idBase}-all`}
          size="lg"
          checked={allAgreed}
          disabled={busy}
          onChange={toggleAll}
          label="전체 동의"
        />
      </div>

      <div className="flex flex-col">
        <Checkbox
          id={`${idBase}-terms`}
          checked={termsAgreed}
          disabled={busy}
          onChange={onChangeTermsAgreed}
          label={
            <>
              <span className="font-semibold text-fg-neutral-subtle">[필수]</span> 이용약관
            </>
          }
          trailing={
            <button
              ref={termsBtnRef}
              type="button"
              onClick={() => openDoc("terms")}
              aria-label="이용약관 보기"
              className="pressable -me-2 inline-flex min-h-11 min-w-11 items-center justify-end rounded-[8px] px-2 text-[13px] font-semibold text-fg-neutral-subtle underline underline-offset-4 hover:text-fg-neutral"
            >
              보기
            </button>
          }
        />
        <Checkbox
          id={`${idBase}-age`}
          checked={ageAgreed}
          disabled={busy}
          onChange={onChangeAgeAgreed}
          label={
            <>
              <span className="font-semibold text-fg-neutral-subtle">[필수]</span> 만 14세
              이상이에요
            </>
          }
        />
      </div>

      <div className="border-t border-stroke-neutral-muted pt-3">
        <dl className="divide-y divide-stroke-neutral-muted text-[13px] leading-[1.5]">
          {PRIVACY_SUMMARY.map(([label, value]) => (
            <div key={label} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2">
              <dt className="min-w-[6.5em] shrink-0 font-semibold text-fg-neutral">{label}</dt>
              <dd className="min-w-[10em] flex-1 break-keep text-fg-neutral-muted [overflow-wrap:anywhere]">
                {value}
              </dd>
            </div>
          ))}
        </dl>
        <button
          ref={privacyBtnRef}
          type="button"
          onClick={() => openDoc("privacy")}
          className="pressable -mx-2 mt-1 inline-flex min-h-11 items-center rounded-[8px] px-2 text-[13px] font-semibold text-fg-neutral-muted underline underline-offset-4 hover:text-fg-neutral"
        >
          개인정보 처리방침 보기
        </button>
      </div>
    </div>
  );
}
