import { type Query, queryOptions } from "@tanstack/react-query";
import { type AdminNotice, adminApi, type InboxState, isGone, isLockedOut, rangeQuery, type TimeRange } from "./adminApi";

export const ADMIN_KEY = ["admin"] as const;
export const INBOX_KEY = [...ADMIN_KEY, "inbox"] as const;
export const ANSWERS_KEY = [...ADMIN_KEY, "answers"] as const;
export const NOTICES_KEY = [...ADMIN_KEY, "notices"] as const;
export const UPKEEP_KEY = [...ADMIN_KEY, "upkeep"] as const;

/** 들어가기 화면에서는 다시 묻지 않는다. 토큰을 복사해 돌아왔을 때 칸이 새로 그려지면 안 된다. */
const isOpen = (query: Pick<Query, "state">) => !isLockedOut(query.state.error);

/** 정한 때마다 읽는다. 가려진 탭에서는 멈추고, 돌아오면 바로 다시 읽는다. */
const polling = (everyMs: number) => ({
  staleTime: everyMs ? everyMs / 2 : Number.POSITIVE_INFINITY,
  refetchInterval: (query: Pick<Query, "state">) => (everyMs && isOpen(query) ? everyMs : false),
  refetchIntervalInBackground: false,
  refetchOnWindowFocus: (query: Pick<Query, "state">) => everyMs > 0 && isOpen(query),
  refetchOnReconnect: isOpen,
}) as const;

/** 하루에 몇 번 바뀌지 않는 것. 화면이 10초마다 돌아도 이보다 자주 묻지 않는다. 서버가 1분에 스무 번까지만 답한다(guard.py) */
const slowly = (everyMs: number) => polling(everyMs && Math.max(everyMs, 60_000));

export const dashboardQuery = (range: TimeRange, everyMs: number) =>
  queryOptions({
    queryKey: [...ADMIN_KEY, "dashboard", rangeQuery(range)],
    queryFn: () => adminApi.dashboard(range),
    gcTime: 60_000,
    ...polling(everyMs),
  });

export const inboxQuery = (state: InboxState, limit: number, everyMs: number) =>
  queryOptions({
    queryKey: [...INBOX_KEY, state, limit],
    queryFn: () => adminApi.inbox(state, limit),
    ...polling(everyMs),
  });

export const noticesQuery = (everyMs: number) =>
  queryOptions({
    queryKey: NOTICES_KEY,
    queryFn: () => adminApi.notices(),
    ...slowly(everyMs),
  });

/** 시켜 둔 다시 읽기가 끝났는지 묻는 간격. 원문을 기다리는 것은 몇 시간이 걸리기도 한다 */
const WAITING_MS = { queued: 3000, waiting_source: 60_000, failed: 0 };

/** 공지 하나. 다시 읽는 동안에는 새로고침을 꺼 두었어도 끝날 때까지 묻는다. */
export const noticeQuery = (id: string, everyMs: number) => {
  const usual = slowly(everyMs);
  return queryOptions({
    queryKey: [...ADMIN_KEY, "notice", id],
    queryFn: () => adminApi.notice(id),
    ...usual,
    refetchOnMount: "always", // 고치러 여는 화면이다. 앞서 본 값으로 판단하면 안 된다
    refetchInterval: (query: Query<AdminNotice>) => {
      const { data, error } = query.state;
      if (!isOpen(query) || isGone(error)) return false;
      return (data?.reread && WAITING_MS[data.reread]) || usual.refetchInterval(query);
    },
  });
};

export const answersQuery = (everyMs: number) =>
  queryOptions({
    queryKey: ANSWERS_KEY,
    queryFn: () => adminApi.answers(),
    ...slowly(everyMs),
  });

export const PAUSES_KEY = [...ADMIN_KEY, "pauses"] as const;

export const pausesQuery = (everyMs: number) =>
  queryOptions({
    queryKey: PAUSES_KEY,
    queryFn: () => adminApi.pauses(),
    ...slowly(everyMs),
  });

export const upkeepQuery = (everyMs: number) =>
  queryOptions({
    queryKey: UPKEEP_KEY,
    queryFn: () => adminApi.upkeep(),
    ...slowly(everyMs),
  });

export const deadlineIdsQuery = (everyMs: number) =>
  queryOptions({
    queryKey: [...ADMIN_KEY, "deadline-ids"],
    queryFn: () => adminApi.deadlineIds(),
    ...slowly(everyMs),
  });
