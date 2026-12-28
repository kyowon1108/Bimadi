"use client";

import {
  type ComponentType,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useSchedulePickerPane } from "@/features/notices/SchedulePicker";
import {
  closeSchedulePicker,
  openSchedulePicker,
  takePendingTermsScheduleNotice,
  useSchedulePickerRequest,
} from "@/features/notices/schedulePickerStore";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { Sheet } from "@/shared/ui/Sheet";
import type { AgreementBody, AgreementView } from "./AgreementSheet";
import { registerAsker } from "./agreement";

type BodyProps = Parameters<typeof AgreementBody>[0];

const TERMS_TITLES: Record<AgreementView, string> = {
  consent: "약관 동의",
  terms: "이용약관",
  privacy: "개인정보 처리방침",
};

/**
 * 약관 동의와 일정 고르기를 한 창(`Sheet`)에서 이어 보여 주는 자리.
 * 손님이 첫 찜에서 약관에 동의하면 창을 닫았다 다시 열지 않고 제목과 내용만 일정 고르기로 바꾼다.
 */
export function TermsGate() {
  const [Body, setBody] = useState<ComponentType<BodyProps> | null>(null);
  const [termsOpen, setTermsOpen] = useState(false);
  const [termsAgreed, setTermsAgreed] = useState(false);
  const [ageAgreed, setAgeAgreed] = useState(false);
  const [view, setView] = useState<AgreementView>("consent");
  const backBtnRef = useRef<HTMLButtonElement | null>(null);
  const answer = useRef<((agreed: boolean) => void) | null>(null);
  const wasTermsOpenRef = useRef(false);
  const leftAt = useRef(0); // 화면을 떠난 횟수

  const pickerRequest = useSchedulePickerRequest();

  useEffect(
    () =>
      registerAsker(async () => {
        const asked = leftAt.current;
        const loaded = await import("./AgreementSheet");
        if (asked !== leftAt.current) return false; // 받는 사이에 다른 화면으로 갔다
        setBody(() => loaded.AgreementBody);
        setTermsAgreed(false);
        setAgeAgreed(false);
        setView("consent");
        return new Promise<boolean>((resolve) => {
          answer.current = resolve;
          setTermsOpen(true);
        });
      }),
    [],
  );

  const finishTerms = useCallback((agreed: boolean) => {
    const nextNoticeId = takePendingTermsScheduleNotice();
    setTermsOpen(false);
    if (agreed && nextNoticeId) {
      openSchedulePicker({ noticeId: nextNoticeId, initial: true });
    }
    answer.current?.(agreed);
    answer.current = null;
  }, []);

  const closePicker = useCallback(() => {
    closeSchedulePicker();
  }, []);

  // 창을 둔 채 뒤로 가면 창도 닫는다. 앞 화면의 창이 다른 화면 위에 남지 않게 한다
  useEffect(() => {
    const leave = () => {
      leftAt.current += 1;
      if (answer.current) finishTerms(false);
      closeSchedulePicker();
    };
    window.addEventListener("popstate", leave);
    return () => window.removeEventListener("popstate", leave);
  }, [finishTerms]);

  const showingTerms = termsOpen && Body !== null;
  const showingPicker = !showingTerms && pickerRequest !== null;
  const sheetOpen = showingTerms || showingPicker;

  // 약관 동의에서 일정 고르기로 같은 창 안에서 넘어갈 때 초점을 열린 창 안에 유지한다.
  useLayoutEffect(() => {
    if (wasTermsOpenRef.current && !showingTerms && showingPicker) {
      const modal = document.querySelector<HTMLElement>("dialog:modal");
      modal?.focus({ preventScroll: true });
    }
    wasTermsOpenRef.current = showingTerms;
  }, [showingPicker, showingTerms]);

  const pickerPane = useSchedulePickerPane({
    noticeId: pickerRequest?.noticeId ?? "",
    seq: pickerRequest?.seq ?? 0,
    active: showingPicker,
    initial: pickerRequest?.initial ?? false,
    onClose: closePicker,
  });

  const viewingDoc = showingTerms && view !== "consent";
  const canAgree = termsAgreed && ageAgreed;

  const title = showingTerms ? TERMS_TITLES[view] : pickerPane.title;
  const footer = showingTerms ? (
    viewingDoc ? undefined : (
      <button
        type="button"
        disabled={!canAgree}
        onClick={() => finishTerms(true)}
        className={`${BUTTON_PRIMARY} pressable w-full`}
      >
        동의하고 계속하기
      </button>
    )
  ) : showingPicker ? (
    pickerPane.footer
  ) : undefined;

  return (
    <Sheet
      open={sheetOpen}
      onClose={showingTerms ? () => finishTerms(false) : closePicker}
      title={title}
      onBack={viewingDoc ? () => setView("consent") : undefined}
      backRef={viewingDoc ? backBtnRef : undefined}
      tall={viewingDoc}
      step={showingTerms ? view : pickerPane.step}
      footer={footer}
    >
      {showingTerms && Body ? (
        <Body
          open={showingTerms}
          view={view}
          onChangeView={setView}
          termsAgreed={termsAgreed}
          onChangeTermsAgreed={setTermsAgreed}
          ageAgreed={ageAgreed}
          onChangeAgeAgreed={setAgeAgreed}
          backBtnRef={backBtnRef}
        />
      ) : showingPicker ? (
        pickerPane.body
      ) : null}
    </Sheet>
  );
}
