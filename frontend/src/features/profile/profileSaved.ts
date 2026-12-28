import type { QueryClient } from "@tanstack/react-query";
import type { StudentProfile } from "@/shared/api/types";

// 학과, 학년, 재학 상태에 따라 내용이 달라지는 것
const DEPENDS_ON_PROFILE = ["me", "notices", "search", "notice", "bookmarks", "themes", "theme", "term"] as const;

/** 내 정보를 저장한 뒤 어디서든 이것을 부른다. 하나라도 빠지면 그 화면만 옛 학과 기준으로 남는다. */
export function applySavedProfile(qc: QueryClient, student: StudentProfile): void {
  qc.setQueryData(["me"], { authenticated: true, student });
  for (const key of DEPENDS_ON_PROFILE) void qc.invalidateQueries({ queryKey: [key] });
}
