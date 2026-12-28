"use client";

import Link from "next/link";
import { useId } from "react";
import { DepartmentList } from "@/features/profile/DepartmentList";
import { type Enrollment, ENROLLMENT_OPTIONS, GRADE_OPTIONS } from "@/shared/lib/profile";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { Choice } from "@/shared/ui/Choice";
import { Field } from "@/shared/ui/Field";

export function DepartmentStep({
  selected,
  onSelect,
}: {
  selected: string | null;
  onSelect: (department: string) => void;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <DepartmentList selected={selected} onSelect={onSelect} />
    </div>
  );
}

export function GradeStep({
  enrollment,
  grade,
  isSaving,
  isError,
  onEnrollment,
  onGrade,
  onSubmit,
}: {
  enrollment: Enrollment;
  grade: number;
  isSaving: boolean;
  isError: boolean;
  onEnrollment: (value: Enrollment) => void;
  onGrade: (grade: number) => void;
  onSubmit: () => void;
}) {
  const id = useId();
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="relative flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto overscroll-contain px-4 pb-6 md:px-6">
        <Field label="학년" labelId={`${id}-grade`}>
          <Choice<number>
            shape="box"
            labelledBy={`${id}-grade`}
            options={GRADE_OPTIONS}
            value={grade}
            clearValue={0}
            disabled={isSaving}
            onChange={onGrade}
          />
        </Field>
        <Field label="재학 상태" labelId={`${id}-enrollment`}>
          <Choice
            shape="box"
            labelledBy={`${id}-enrollment`}
            options={ENROLLMENT_OPTIONS}
            value={enrollment}
            clearValue=""
            disabled={isSaving}
            onChange={onEnrollment}
          />
        </Field>
      </div>
      <div className="shrink-0 px-4 pb-[calc(16px+var(--safe-bottom))] pt-3 md:px-6 md:pb-6">
        {isError && (
          <p role="alert" className="pb-2 text-[13px] font-semibold leading-[1.4] text-fg-critical">
            저장하지 못했어요
          </p>
        )}
        <button
          type="button"
          disabled={isSaving}
          onClick={onSubmit}
          className={`${BUTTON_PRIMARY} w-full transition-[background-color,transform,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
        >
          시작하기
        </button>
        <Link
          href="/privacy/"
          target="_blank"
          className="mx-auto mt-2 flex min-h-11 w-fit items-center rounded-[8px] px-3 text-[13px] font-semibold text-fg-neutral-subtle hover:text-fg-neutral"
        >
          개인정보 처리방침
        </Link>
      </div>
    </div>
  );
}
