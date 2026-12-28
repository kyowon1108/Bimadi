import type { Dashboard, Inbox, Upkeep } from "./adminApi";
import { noticeHash, placeOf } from "./places";
import { formatDate } from "./units";
import { upkeepDay } from "./upkeepText";

/** 오늘 정할 것 한 줄. 무엇이 왜 있고, 누르면 어디로 가는가 */
export interface Decision {
  id: string;
  /** 갈래의 이름 */
  kind: string;
  title: string;
  why: string;
  day: string;
  /** 할 수 있는 일이 없으면 빈 글자 */
  href: string;
  /** 운영 달력의 할 일이면 그 번호. 여기서 완료로 적는다 */
  taskId?: string;
  /** 정할 것이 아니라 알려 두는 줄. 수에 넣지 않는다 */
  isNote?: boolean;
}

export const countOf = (rows: readonly Decision[]): number => rows.filter((row) => !row.isNote).length;

/** app/services/upkeep_service.py의 KINDS와 같은 말. 휴대폰 알림도 이 말을 쓴다 */
const KINDS: Record<string, string> = {
  paused: "장기 중지",
  silent: "미발송 알림",
  ended: "마감 후 신청 표시",
  dayless: "날짜 누락",
  stale: "기한 지난 답변",
  unfilled: "날짜 미반영",
  newer: "새 공고 미반영",
  rule: "규정 개정 미반영",
  answer: "답변 기한 임박",
  unread: "미분석 공지",
  fix: "미적용 고침",
  busy: "배포 금지일 누락",
  eve: "내일 배포 금지",
  task: "할 일",
  filled: "자동 반영 날짜",
};
const TASK = "task/";

const quoted = (text: string) => text.replace(/`([^`]+)`/g, "‘$1’");

/** 공지는 학생 화면이 아니라 읽은 값을 보고 다시 읽을 수 있는 관리자 화면으로 연다. */
export function adminHref(url: string): string {
  const hash = url.replace(/^\/admin\/(?=#)/, "");
  const noticeId = url.startsWith("/notice/") ? new URLSearchParams(url.split("?")[1]).get("id") : placeOf(hash).noticeId;
  return noticeId ? noticeHash(noticeId, "today") : hash;
}

/** 급한 차례로 한 목록. 서버가 정한 차례를 따르고, 할 일과 알려 두는 줄은 뒤다. */
export function decisionsOf(planned: Upkeep["to_decide"], inbox: Inbox | undefined, { board_troubles }: Pick<Dashboard, "board_troubles">): Decision[] {
  const told = planned.map(
    ({ id, kind, title, why, day, url }): Decision => ({
      id,
      kind: KINDS[kind] ?? "",
      title: quoted(title),
      why: why === KINDS[kind] ? "" : quoted(why), // 배포가 막힌 날은 까닭이 갈래의 이름과 같다
      day: day && upkeepDay(day),
      href: adminHref(url),
      taskId: kind === "task" ? id.slice(TASK.length) : undefined,
      isNote: kind === "filled",
    }),
  );
  const boards = board_troubles.map(
    ({ board, name, reason, since }): Decision => ({ id: `board/${board}`, kind: "수집 중단 게시판", title: name, why: reason, day: formatDate(since), href: "#collect" }),
  );
  const [first] = inbox?.items ?? [];
  const opinions: Decision[] = inbox?.counts.new
    ? [{ id: "inbox", kind: `새 의견 ${inbox.counts.new}`, title: first?.detail || first?.title || "의견함", why: "", day: "", href: "#inbox" }]
    : [];
  const [tasks, notes] = [told.filter((d) => d.taskId), told.filter((d) => d.isNote)];
  return [...told.filter((d) => !d.taskId && !d.isNote), ...boards, ...opinions, ...tasks, ...notes];
}
