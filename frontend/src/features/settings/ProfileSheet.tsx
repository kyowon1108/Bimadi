"use client";

import { CaretRight, Check } from "@phosphor-icons/react";
import { type ReactNode, type Ref, useEffect, useLayoutEffect, useRef, useState } from "react";
import { DepartmentList } from "@/features/profile/DepartmentList";
import type { StudentProfile } from "@/shared/api/types";
import { type Enrollment, ENROLLMENT_OPTIONS } from "@/shared/lib/profile";
import { Sheet } from "@/shared/ui/Sheet";
import { NicknameForm } from "./NicknameForm";
import {
  formatEnrollmentLabel,
  formatGradeLabel,
  GRADE_SHEET_OPTIONS,
  isCustomNickname,
  type ProfilePatch,
} from "./profileMeta";

type SheetView = "menu" | "nickname" | "department" | "secondDepartment" | "grade" | "enrollment";
type SubView = Exclude<SheetView, "menu">;

const VIEW_TITLES: Record<SheetView, string> = {
  menu: "내 정보",
  nickname: "닉네임",
  department: "학과",
  secondDepartment: "다전공",
  grade: "학년",
  enrollment: "재학 상태",
};

function renderChosenValue(label: string, emptyLabel = "선택") {
  return label ? <span className="font-semibold text-fg-neutral">{label}</span> : emptyLabel;
}

function OptionList<T extends string | number>({
  options,
  value,
  onSelect,
}: {
  options: readonly { value: T; label: string }[];
  value: T;
  onSelect: (next: T) => void;
}) {
  return (
    <div className="flex flex-col">
      {options.map((opt) => {
        const on = opt.value === value;
        return (
          <button
            key={String(opt.value)}
            type="button"
            aria-pressed={on}
            onClick={() => onSelect(opt.value)}
            className={`-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start text-[15px] leading-[1.4] tnum transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed motion-reduce:transition-none ${
              on ? "font-bold text-fg-neutral" : "text-fg-neutral-muted"
            }`}
          >
            <span>{opt.label}</span>
            {on && <Check size={18} weight="bold" aria-hidden className="shrink-0 text-fg-neutral" />}
          </button>
        );
      })}
    </div>
  );
}

function SettingSheetRow({
  title,
  value,
  buttonRef,
  onPress,
}: {
  title: string;
  value?: ReactNode;
  buttonRef?: Ref<HTMLButtonElement>;
  onPress: () => void;
}) {
  return (
    <div>
      <button
        ref={buttonRef}
        type="button"
        onClick={onPress}
        className="-mx-3 flex min-h-[52px] w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3.5 text-start transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 motion-reduce:transition-none"
      >
        <span className="min-w-0 flex-1 text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral">
          {title}
        </span>
        <span className="flex max-w-[60%] shrink-0 items-center gap-1 text-[15px] leading-[1.4] text-fg-neutral-subtle tnum">
          {value !== undefined && <span className="truncate">{value}</span>}
          <CaretRight
            size={16}
            weight="bold"
            aria-hidden
            className="shrink-0 translate-x-px text-fg-neutral-subtle rtl:-scale-x-100"
          />
        </span>
      </button>
    </div>
  );
}

/** 내 정보 시트. 폰과 데스크톱 모두 같은 시트 안에서 닉네임·학과·다전공·학년·재학 상태를 고친다. */
export function ProfileSheet({
  open,
  onClose,
  student,
  department,
  secondDepartment,
  grade,
  enrollment,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  student: StudentProfile | null | undefined;
  department: string;
  secondDepartment: string;
  grade: number;
  enrollment: Enrollment;
  onSave: (patch: ProfilePatch) => void;
}) {
  const [view, setView] = useState<SheetView>("menu");
  const rowRefs = useRef<Partial<Record<SubView, HTMLButtonElement | null>>>({});
  const backBtnRef = useRef<HTMLButtonElement | null>(null);
  const returnFocusRef = useRef<SubView | null>(null);

  useEffect(() => {
    if (!open) {
      setView("menu");
      returnFocusRef.current = null;
    }
  }, [open]);

  useLayoutEffect(() => {
    if (!open) return;
    if (view !== "menu") {
      backBtnRef.current?.focus({ preventScroll: true });
      return;
    }
    const key = returnFocusRef.current;
    if (!key) return;
    returnFocusRef.current = null;
    const btn = rowRefs.current[key];
    if (btn?.isConnected) btn.focus({ preventScroll: true });
  }, [open, view]);

  const openSubView = (next: SubView) => {
    returnFocusRef.current = next;
    setView(next);
  };

  const backToMenu = () => setView("menu");
  // 저장이 늦게 끝나면 이미 다른 것을 고르고 있을 수 있다
  const leaveNickname = () => setView((now) => (now === "nickname" ? "menu" : now));

  const isKakao = Boolean(student?.is_kakao_linked);
  const currentNickname = student?.nickname?.trim() ?? "";
  const hasNickname = isCustomNickname(student);
  const gradeLabel = formatGradeLabel(grade);
  const enrollmentLabel = formatEnrollmentLabel(enrollment);

  const pickDepartment = (next: string) => {
    backToMenu();
    if (next !== department) {
      onSave(next === secondDepartment ? { department: next, second_department: "" } : { department: next });
    }
  };

  const pickSecondDepartment = (next: string) => {
    backToMenu();
    if (next && next === department) return;
    if (next !== secondDepartment) onSave({ second_department: next });
  };

  const pickGrade = (next: number) => {
    backToMenu();
    if (next !== grade) onSave({ grade: next });
  };

  const pickEnrollment = (next: Enrollment) => {
    backToMenu();
    if (next !== enrollment) onSave({ enrollment: next });
  };

  const tall = view === "department" || view === "secondDepartment";

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={VIEW_TITLES[view]}
      onBack={view === "menu" ? undefined : backToMenu}
      backRef={backBtnRef}
      tall={tall}
    >
      {view === "menu" && (
        <div className="divide-y divide-stroke-neutral-muted">
          {isKakao && (
            <SettingSheetRow
              title="닉네임"
              value={renderChosenValue(hasNickname ? currentNickname : "", "설정")}
              buttonRef={(el) => {
                rowRefs.current.nickname = el;
              }}
              onPress={() => openSubView("nickname")}
            />
          )}
          <SettingSheetRow
            title="학과"
            value={renderChosenValue(department)}
            buttonRef={(el) => {
              rowRefs.current.department = el;
            }}
            onPress={() => openSubView("department")}
          />
          <SettingSheetRow
            title="다전공"
            value={renderChosenValue(secondDepartment, "없음")}
            buttonRef={(el) => {
              rowRefs.current.secondDepartment = el;
            }}
            onPress={() => openSubView("secondDepartment")}
          />
          <SettingSheetRow
            title="학년"
            value={renderChosenValue(gradeLabel)}
            buttonRef={(el) => {
              rowRefs.current.grade = el;
            }}
            onPress={() => openSubView("grade")}
          />
          <SettingSheetRow
            title="재학 상태"
            value={renderChosenValue(enrollmentLabel)}
            buttonRef={(el) => {
              rowRefs.current.enrollment = el;
            }}
            onPress={() => openSubView("enrollment")}
          />
        </div>
      )}

      {view === "nickname" && (
        <NicknameForm currentNickname={currentNickname} onSaved={leaveNickname} />
      )}

      {view === "department" && (
        <DepartmentList selected={department} onSelect={pickDepartment} />
      )}

      {view === "secondDepartment" && (
        <DepartmentList
          second
          selected={secondDepartment}
          disabledDepartment={department || null}
          clearLabel="없음"
          onSelect={pickSecondDepartment}
        />
      )}

      {view === "grade" && (
        <OptionList options={GRADE_SHEET_OPTIONS} value={grade} onSelect={pickGrade} />
      )}

      {view === "enrollment" && (
        <OptionList options={ENROLLMENT_OPTIONS} value={enrollment} onSelect={pickEnrollment} />
      )}
    </Sheet>
  );
}
