"use client";

import { ArrowLeft, X } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { applySavedProfile } from "@/features/profile/profileSaved";
import { NotAgreed, agreeBeforeStoring } from "@/features/terms/agreement";
import { api } from "@/shared/api/client";
import type { Enrollment } from "@/shared/lib/profile";
import { BUTTON_ICON } from "@/shared/ui/buttons";
import { DepartmentStep, GradeStep } from "./steps";

const SURVEY_STORAGE_KEY = "bimadi-survey";

const STEP_TITLES = ["학과", "내 정보"] as const;

type StepIndex = 0 | 1;

function hasSurveyDone(): boolean {
  try {
    if (typeof window === "undefined") return false;
    return Boolean(window.localStorage.getItem(SURVEY_STORAGE_KEY));
  } catch {
    return false;
  }
}

function markSurveyDone(): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(SURVEY_STORAGE_KEY, "done");
  } catch {
    // localStorage를 쓸 수 없는 환경에서도 오류를 내지 않는다.
  }
}

/**
 * 학과와 학년을 묻는 창. 홈을 먼저 보게 저절로 뜨지 않고, `학과 고르기`를 누르면 열린다.
 * 카카오로 막 로그인했는데 학과가 없을 때만 한 번 먼저 묻는다.
 */
export function FirstSurvey({
  requested,
  onOpenChange,
}: {
  requested: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const qc = useQueryClient();
  const titleId = useId();
  const stepStatusId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const pressedBackdrop = useRef(false);

  const [mounted, setMounted] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [step, setStep] = useState<StepIndex>(0);
  const [department, setDepartment] = useState<string | null>(null);
  const [enrollment, setEnrollment] = useState<Enrollment>("");
  const [grade, setGrade] = useState<number>(0);

  useEffect(() => {
    if (hasSurveyDone()) setDismissed(true);
    setMounted(true);
  }, []);

  const meQuery = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const student = meQuery.data?.student;
  const asksFirst = Boolean(student?.is_kakao_linked && !student.department);

  useEffect(() => {
    if (student?.is_kakao_linked && student.department) {
      markSurveyDone();
    }
  }, [student]);

  const open =
    mounted && meQuery.data !== undefined && (requested || (!dismissed && asksFirst && !hasSurveyDone()));

  useEffect(() => {
    if (open) onOpenChange(true);
  }, [onOpenChange, open]);

  // 열 때마다 저장된 값에서 시작한다. 빈 값으로 덮어쓰지 않는다
  const saved = useRef(student);
  saved.current = student;
  useEffect(() => {
    if (!open) return;
    setStep(0);
    setDepartment(saved.current?.department || null);
    setEnrollment(saved.current?.enrollment ?? "");
    setGrade(saved.current?.grade ?? 0);
  }, [open]);

  const dismiss = useCallback(() => {
    markSurveyDone();
    setDismissed(true);
    onOpenChange(false);
  }, [onOpenChange]);

  const saveMut = useMutation({
    mutationFn: async () => {
      const current = meQuery.data?.student;
      const agreed = await agreeBeforeStoring(qc, current);
      const patch = {
        department: department ?? "",
        enrollment,
        grade,
      };
      return current
        ? api.updateProfile(patch)
        : api.quickStart({
            nickname: "광운 학우",
            ...patch,
            agreed_terms: agreed,
          });
    },
    onSuccess: ({ student: next }) => {
      dismiss();
      applySavedProfile(qc, next);
    },
  });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.focus({ preventScroll: true });
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    headingRef.current?.focus({ preventScroll: true });
  }, [open, step]);

  const handleSelectDepartment = (nextDepartment: string) => {
    saveMut.reset();
    setDepartment(nextDepartment);
    setStep(1);
  };

  const handlePrev = () => {
    saveMut.reset();
    setStep(0);
  };

  return (
    <dialog
      ref={dialogRef}
      tabIndex={-1}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
      onClose={() => {
        if (open) dismiss();
      }}
      onPointerDown={(e) => {
        pressedBackdrop.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (pressedBackdrop.current && e.target === e.currentTarget) dismiss();
      }}
      className="sheet m-0 mt-auto w-full max-w-none overflow-hidden rounded-t-[12px] border border-[var(--edge-card)] bg-layer-floating p-0 text-fg-neutral shadow-[var(--shadow-floating)] outline-none md:m-auto md:w-[440px] md:max-w-[calc(100%-32px)] md:rounded-[12px]"
    >
      {open && (
        <div className={`flex max-h-[88dvh] flex-col ${step === 0 ? "h-[min(600px,85dvh)]" : ""}`}>
          <div className="shrink-0 px-4 pt-5 md:px-6">
            <span id={stepStatusId} className="sr-only">
              {`2개 중 ${step + 1}번째`}
            </span>
            <div aria-hidden="true" className="grid grid-cols-2 gap-2">
              {[0, 1].map((idx) => (
                <span
                  key={idx}
                  className={`h-1 rounded-full transition-colors duration-150 motion-reduce:transition-none ${
                    idx <= step ? "bg-brand-solid" : "bg-stroke-neutral-weak"
                  }`}
                />
              ))}
            </div>
          </div>

          <div className="flex shrink-0 items-center justify-between gap-2 pb-4 pt-3 ps-4 pe-2 md:ps-6 md:pe-3">
            <div className="flex min-w-0 flex-1 items-center gap-1">
              {step > 0 && (
                <button
                  type="button"
                  onClick={handlePrev}
                  aria-label="이전"
                  className={`${BUTTON_ICON} -ms-2 transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
                >
                  <ArrowLeft size={20} weight="bold" aria-hidden="true" className="rtl:-scale-x-100" />
                </button>
              )}
              <h2
                id={titleId}
                ref={headingRef}
                tabIndex={-1}
                aria-describedby={stepStatusId}
                className="truncate text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral"
              >
                {STEP_TITLES[step]}
              </h2>
            </div>
            <button
              type="button"
              onClick={dismiss}
              aria-label="닫기"
              className={`${BUTTON_ICON} transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
            >
              <X size={20} weight="bold" aria-hidden="true" />
            </button>
          </div>

          {step === 0 ? (
            <DepartmentStep selected={department} onSelect={handleSelectDepartment} />
          ) : (
            <GradeStep
              enrollment={enrollment}
              grade={grade}
              isSaving={saveMut.isPending}
              isError={saveMut.isError && !(saveMut.error instanceof NotAgreed)}
              onEnrollment={setEnrollment}
              onGrade={setGrade}
              onSubmit={() => saveMut.mutate()}
            />
          )}
        </div>
      )}
    </dialog>
  );
}
