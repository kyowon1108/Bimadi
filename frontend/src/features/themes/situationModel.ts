import type { GuideSituation } from "@/features/guide/types";

type SituationButtonState = {
  notice?: Pick<NonNullable<GuideSituation["notice"]>, "id"> | null;
  action?: GuideSituation["action"];
  apply?: GuideSituation["apply"];
};

/** 단추 자리에 `공지 보기`가 실제 그려질 때만 관련 공지 목록에서 대표 공지를 뺀다. */
export function heroNoticeHiddenByButton(situation: SituationButtonState): string {
  if (situation.apply || situation.action?.url) return "";
  return situation.notice?.id ?? "";
}
