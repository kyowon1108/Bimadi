import type { NoticeSummary, TermTask } from "@/shared/api/types";
import { nowInSeoul } from "@/shared/lib/format";
import { byDeadline, byPosted, hasOpenDeadline, isSameNotice } from "./groupNotices";
import { noticeDue } from "./noticeFacts";

const SOON_DAYS = 7;
const SOON_SHOWN = 12;
const LATEST_SHOWN = 6;
export interface HomeSections {
  soon: NoticeSummary[];
  latest: NoticeSummary[];
}

export type TodoNoticeRef = Pick<TermTask, "saved_ids" | "notice">;

/** 포스터가 있는 것이 같은 날 안에서 앞에 온다. */
function bySoonest(a: NoticeSummary, b: NoticeSummary): number {
  return (a.dday ?? 0) - (b.dday ?? 0) || Number(b.is_poster) - Number(a.is_poster) || byDeadline(a, b);
}

/** 앞에서부터 `limit`개. 같은 공지가 다시 올라왔으면 앞의 것 하나만 남긴다. */
function pick(items: NoticeSummary[], limit: number, shown: NoticeSummary[] = []): NoticeSummary[] {
  const kept: NoticeSummary[] = [];
  for (const n of items) {
    if (kept.length === limit) break;
    if (![...shown, ...kept].some((k) => isSameNotice(k, n))) kept.push(n);
  }
  return kept;
}

/** 홈의 할 일에 이미 보이는 공지들. 사본의 번호로도, 이름으로도 찾는다. */
function shownInTodo(all: NoticeSummary[], todo: readonly TodoNoticeRef[]): (n: NoticeSummary) => boolean {
  const ids = new Set(todo.flatMap((task) => [...task.saved_ids, task.notice?.id ?? ""]).filter(Boolean));
  const named = [...todo.flatMap((task) => task.notice ?? []), ...all.filter((n) => ids.has(n.id))];
  return (n) => ids.has(n.id) || named.some((k) => isSameNotice(k, n));
}

/**
 * 홈은 두 칸이다. 놓치면 안 되는 것과 새로 올라온 것. 한 공지는 한 번만 나온다.
 * 홈의 할 일에 보이는 공지는 두 칸 모두에서 빼고 다음 공지로 채운다.
 * 내가 신청할 수 없는 공지와, 다른 학과나 대학원의 게시판에만 올라온 공지는 서버가 가려 준다.
 * 이레 안인지는 카드에 적는 남은 날과 같은 셈으로 본다. 서버의 `dday`는 줄을 세울 때만 쓴다.
 */
export function homeSections(
  all: NoticeSummary[],
  now = nowInSeoul(),
  todo: readonly TodoNoticeRef[] = [],
): HomeSections {
  const inTodo = shownInTodo(all, todo);
  const useful = all.filter(
    (n) => !n.is_closed && n.purpose !== "life" && n.fit !== "no" && !n.is_elsewhere && !inTodo(n),
  );
  const endsSoon = (n: NoticeSummary) => {
    const { days } = noticeDue(n, now);
    return days !== null && days <= SOON_DAYS;
  };
  const soon = pick(useful.filter((n) => hasOpenDeadline(n) && endsSoon(n)).sort(bySoonest), SOON_SHOWN);
  // 위 칸에 실제로 보인 것만 뺀다. 자리가 없어 못 보인 공지는 새 공지에 나와야 한다
  return { soon, latest: pick([...useful].sort(byPosted), LATEST_SHOWN, soon) };
}
