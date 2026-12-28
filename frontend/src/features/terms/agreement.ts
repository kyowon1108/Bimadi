import type { QueryClient } from "@tanstack/react-query";
import { ApiError, api } from "@/shared/api/client";
import type { StudentProfile } from "@/shared/api/types";
import { TERMS_VERSION } from "./version";

/** 약관 창을 닫았다. 저장하지 못한 것이 아니라 하지 않기로 한 것이라 오류로 알리지 않는다. */
export class NotAgreed extends Error {}

type Asker = () => Promise<boolean>;

let asker: Asker | null = null;
let waiting: Promise<boolean> | null = null;

/** 화면에 떠 있는 약관 창(TermsGate)이 자신을 알린다. */
export function registerAsker(next: Asker): () => void {
  asker = next;
  return () => {
    if (asker === next) asker = null;
  };
}

/** 약관 창을 띄우고 동의를 기다린다. 여러 곳에서 함께 불러도 창은 하나다. */
export async function askTerms(): Promise<string> {
  if (!asker) throw new Error("약관 창이 없다");
  waiting ??= asker().finally(() => {
    waiting = null;
  });
  if (!(await waiting)) throw new NotAgreed();
  return TERMS_VERSION;
}

/**
 * 학생의 정보를 저장하기 전에 부른다. 처음 온 사람은 동의한 약관의 판을 돌려받아 계정을 만들 때 함께 보내고,
 * 약관이 생기기 전에 온 사람은 여기서 동의를 남긴다. 이미 동의했으면 아무것도 묻지 않는다.
 */
export async function agreeBeforeStoring(
  qc: QueryClient,
  student: StudentProfile | null | undefined,
): Promise<string> {
  if (student && student.terms_agreed !== false) return TERMS_VERSION;
  const version = await askTerms();
  if (student) {
    try {
      const { student: agreed } = await api.agreeTerms(version);
      qc.setQueryData(["me"], { authenticated: true, student: agreed });
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 409)) throw error;
      // 약관이 바뀌기 전에 연 화면이다. 새 약관을 보여 주려면 화면을 다시 받아야 한다
      window.location.reload();
      throw new NotAgreed();
    }
  }
  return version;
}
