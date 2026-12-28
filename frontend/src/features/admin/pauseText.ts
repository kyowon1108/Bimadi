import type { PauseSwitch } from "./adminApi";

/** 단추마다의 이름과, 중지하면 멈추는 것 */
export const PAUSES: Record<PauseSwitch["id"], { name: string; stops: string }> = {
  alerts: { name: "알림", stops: "마감 알림, 공지 등록 알림, 다음 단계 알림, 마감 변경 알림" },
  ai: { name: "유료 AI", stops: "새 공지 분석, 다시 읽기" },
  crawl: { name: "수집", stops: "목록, 원문, 첨부, 규정, 학식" },
};
const PARTS: Record<string, string> = { moved_deadlines: "마감 변경 알림" };

/** 단추가 켜져 있어도 설정으로 꺼 둔 것 */
export const offParts = ({ off_parts }: PauseSwitch): string => (off_parts.length ? `${off_parts.map((part) => PARTS[part] ?? part).join(", ")} 설정 꺼짐` : "");

/** 설정으로 꺼진 것은 중지한 것이 아니다 */
export const pausedOf = (switches: readonly PauseSwitch[]): PauseSwitch[] => switches.filter(({ paused, off }) => paused && !off);
