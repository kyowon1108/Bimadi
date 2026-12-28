export type Enrollment = "" | "enrolled" | "leave";

export const ENROLLMENT_OPTIONS: readonly { value: Enrollment; label: string }[] = [
  { value: "enrolled", label: "재학" },
  { value: "leave", label: "휴학" },
];

/** 5는 초과 학기, 졸업 유예처럼 1~4학년이 아닌 학생이다. 이때는 학년으로 공지를 거르지 않는다. */
export const GRADE_OPTIONS = [
  { value: 1, label: "1", name: "1학년" },
  { value: 2, label: "2", name: "2학년" },
  { value: 3, label: "3", name: "3학년" },
  { value: 4, label: "4", name: "4학년" },
  { value: 5, label: "기타" },
] as const satisfies readonly { value: number; label: string; name?: string }[];
