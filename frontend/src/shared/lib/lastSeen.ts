import type { QueryClient, QueryKey } from "@tanstack/react-query";
import { todayInSeoul } from "./format";

const STORAGE_KEY = "bimadi-last-seen";
/** 카카오로 떠났다가 돌아온 참이다. 적어 둔 것은 로그인하기 전의 내 정보다. */
export const KAKAO_LOGIN_ATTEMPT_KEY = "bimadi-kakao-login-attempt";
const MAX_CHARS = 1_500_000;
const SEOUL_DAY = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" });

/** 새로고침했을 때 바로 다시 보여 줄 것. 검색한 말이 들어간 것은 두지 않는다. */
function worthKeeping(key: QueryKey): boolean {
  const [name, kind] = key;
  if (name === "me") return true;
  if (name === "meals") return key[1] === "";
  if (name === "questions") return kind === "overview";
  if (name !== "notices") return false;
  if (kind === "list") return key[5] === "";
  return ["home", "upcoming", "sources"].includes(String(kind));
}

function seoulDayOf(timestamp: number): string {
  return SEOUL_DAY.format(new Date(timestamp));
}

/** 화면을 떠날 때 이 탭에 적어 둔다. 탭을 닫으면 사라진다. */
export function rememberLastSeen(qc: QueryClient): void {
  try {
    const day = todayInSeoul();
    const entries = qc
      .getQueryCache()
      .getAll()
      .filter(
        (q) =>
          q.state.data !== undefined &&
          !q.state.isInvalidated &&
          q.state.dataUpdatedAt > 0 &&
          seoulDayOf(q.state.dataUpdatedAt) === day &&
          worthKeeping(q.queryKey),
      )
      .map((q) => [q.queryKey, q.state.data] as const);
    if (entries.length === 0) {
      // 오늘 새로 받은 자료가 없을 때는 어제 저장분만 지우고 오늘 저장분은 유지한다
      const raw = window.sessionStorage.getItem(STORAGE_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as { day?: string };
        if (saved.day !== day) window.sessionStorage.removeItem(STORAGE_KEY);
      }
      return;
    }
    const text = JSON.stringify({ day, entries });
    if (text.length <= MAX_CHARS) window.sessionStorage.setItem(STORAGE_KEY, text);
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    forgetLastSeen();
  }
}

/** 새 답이 오기 전까지 보여 준다. 날이 바뀌었으면 남은 날짜가 틀리므로 쓰지 않는다. */
export function recallLastSeen(qc: QueryClient): void {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    if (window.sessionStorage.getItem(KAKAO_LOGIN_ATTEMPT_KEY)) return forgetLastSeen();
    const saved = JSON.parse(raw) as { day: string; entries: [QueryKey, unknown][] };
    if (saved.day !== todayInSeoul()) return forgetLastSeen();
    for (const [key, data] of saved.entries) {
      // 0이면 오래된 것으로 쳐서, 보여 주는 동안 반드시 새로 묻는다
      if (qc.getQueryData(key) === undefined) qc.setQueryData(key, data, { updatedAt: 0 });
    }
  } catch {
    forgetLastSeen();
  }
}

export function forgetLastSeen(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // 저장소를 쓸 수 없는 브라우저다
  }
}
