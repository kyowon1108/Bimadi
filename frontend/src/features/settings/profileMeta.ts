import type { StudentProfile } from "@/shared/api/types";
import { type Enrollment, ENROLLMENT_OPTIONS, GRADE_OPTIONS } from "@/shared/lib/profile";

export const DEFAULT_NICKNAME = "광운 학우";

export interface ProfilePatch {
  department?: string;
  second_department?: string;
  enrollment?: Enrollment;
  grade?: number;
}

export const GRADE_SHEET_OPTIONS: readonly { value: number; label: string }[] = GRADE_OPTIONS.map((o) => ({
  value: o.value,
  label: "name" in o && o.name ? o.name : o.label,
}));

export function formatGradeLabel(grade: number): string {
  return GRADE_SHEET_OPTIONS.find((o) => o.value === grade)?.label ?? "";
}

export function formatEnrollmentLabel(enrollment: Enrollment): string {
  return ENROLLMENT_OPTIONS.find((o) => o.value === enrollment)?.label ?? "";
}

export function isCustomNickname(student: StudentProfile | null | undefined): boolean {
  if (!student?.is_kakao_linked) return false;
  const trimmed = student.nickname?.trim() ?? "";
  return Boolean(trimmed) && trimmed !== DEFAULT_NICKNAME;
}

/**
 * 마이 프로필 한 덩어리에 보일 큰 줄과 아랫줄을 만든다.
 * - 닉네임이 기본값이거나 카카오 로그인이 아니면 학과를 크게 쓰고 아랫줄에 다전공·학년·재학을 놓는다.
 * - 학과를 아직 고르지 않았고 따로 정한 닉네임도 없으면 `학과 고르기`만 보인다.
 */
export function profileDisplay({
  student,
  department,
  secondDepartment,
  grade,
  enrollment,
}: {
  student: StudentProfile | null | undefined;
  department: string;
  secondDepartment: string;
  grade: number;
  enrollment: Enrollment;
}): { primary: string; secondary: string[][] } {
  const hasNickname = isCustomNickname(student);
  const nickname = student?.nickname?.trim() ?? "";
  const gradeLabel = formatGradeLabel(grade);
  const status = [gradeLabel, formatEnrollmentLabel(enrollment)];
  const lines = (...rows: string[][]) => rows.map((row) => row.filter(Boolean)).filter((row) => row.length > 0);

  if (hasNickname) {
    return {
      primary: nickname,
      secondary: lines([department, secondDepartment], status),
    };
  }

  if (!department) {
    return { primary: "학과 고르기", secondary: [] };
  }

  return {
    primary: department,
    secondary: lines([secondDepartment], status),
  };
}
