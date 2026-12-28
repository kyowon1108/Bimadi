import type { EnsurePushResult } from "./useReminder";

/**
 * 알림을 켜지 못한 까닭. 창을 그냥 닫았거나(dismissed) 아이폰 안내가 열렸으면(guide) 덧붙일 말이 없다.
 */
export function pushFailureText(result: EnsurePushResult): string {
  if (result === "blocked") return "브라우저 설정에서 비마디의 알림을 허용해 주세요.";
  if (result === "none") return "이 브라우저에서는 알림을 받을 수 없어요.";
  return result === "failed" ? "알림을 켜지 못했어요." : "";
}
