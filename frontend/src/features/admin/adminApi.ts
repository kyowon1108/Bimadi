import { ApiError } from "@/shared/api/client";
import type { DeadlineItem, ReportKind } from "@/shared/api/types";

export type InboxState = "new" | "checked";

/** 보는 동안. 정해 둔 길이거나, 끌어서 고른 처음과 끝(초)이다. */
export type TimeRange = { last: RangeName } | { from: number; to: number };
export const RANGE_NAMES = ["15m", "1h", "6h", "24h", "7d", "14d"] as const;
export type RangeName = (typeof RANGE_NAMES)[number];

/** app/domain/time_series.py의 SERIES */
export type SeriesName =
  | "rps" | "rps_2xx" | "rps_3xx" | "rps_4xx" | "rps_5xx" | "page_views" | "visitors" | "files"
  | "p50" | "p95" | "p99" | "error_share" | "client_error_share"
  | "count_5xx" | "count_4xx" | "count_429" | "count_shed" | "exceptions"
  | "in_flight" | "connections" | "loop_lag_max" | "loop_lag_avg" | "pool_busy" | "pool_waiting"
  | "cpu_cores" | "cpu_throttled" | "rss_mb" | "gc_pause_max" | "gc_pause_rate" | "fds" | "os_threads"
  | "db_mb" | "wal_mb" | "disk_free" | "db_tx_p95" | "db_tx_p50" | "db_lock_p95" | "db_tx_rate"
  | "hit_reply" | "hit_feed" | "hit_forecast" | "hit_search"
  | "build_reply" | "build_feed" | "build_forecast" | "build_search"
  | "crawl_ok" | "crawl_failed" | "ai_ok" | "ai_failed" | "ai_input" | "ai_output"
  | "push_sent" | "push_failed" | "push_gone";

export type Points = (number | null)[];
export type AlertStatus = "ok" | "pending" | "firing" | "no_data";
export type Level = "ok" | "warning" | "critical" | "no_data";

/** app/domain/alerts.py의 Signal */
export type SignalName =
  | "error_share" | "p95_ms" | "shed" | "rss_share" | "cpu_throttled" | "loop_lag_ms" | "pool_waiting"
  | "disk_free" | "wal_mb" | "restarts" | "crawler_stale" | "job_failures" | "ai_cap_share" | "ai_failures" | "budget_left" | "rebuild_s";

export interface Alert {
  name: string;
  title: string;
  signal: SignalName;
  expr: string;
  threshold: number;
  warn_at: number | null;
  for_s: number;
  severity: "warning" | "critical";
  status: AlertStatus;
  /** 지금 값만 본 색 */
  level: Level;
  since: number | null;
  value: number | null;
}

export interface Mark {
  at: number;
  kind: "deploy" | "restart" | "crash";
  build: string;
}

export interface RouteStat {
  route: string;
  count: number;
  rps: number;
  p50: number | null;
  p95: number | null;
  p99: number | null;
  failed: number;
  refused: number;
}

export interface ErrorGroup {
  type: string;
  where: string;
  message: string;
  stack: string[];
  first_at: number;
  last_at: number;
  count: number;
}

export interface JobStat {
  name: string;
  started_at: number | null;
  duration_ms: number | null;
  succeeded_at: number | null;
  next_at: number | null;
  failures: number;
  runs: number;
  last_error: string;
  running: boolean;
}

export interface CrawlStat {
  server: string;
  host: string;
  boards: number;
  last_success: number | null;
  last_status: string;
  last_request: number | null;
  backoff_until: number | null;
  blocks: number;
  requests: number;
  failed: number;
  quota_used: number;
  quota: number;
  new_notices: number;
}

/** 끊긴 것으로 보이는 게시판 */
export interface BoardTrouble {
  board: string;
  name: string;
  reason: string;
  since: number;
}

/** 운영 달력의 한 줄. 날이 없는 것은 지금 볼 것이다 */
export interface UpkeepItem {
  id: string;
  /** answer 기한이 있는 답, newer 새 공고가 나온 답, rule 규정이 개정된 답, task 철마다 할 일, busy 학생이 몰리는 날 */
  kind: "answer" | "newer" | "rule" | "task" | "busy";
  title: string;
  /** 이날까지(답), 이날부터(할 일), 그날(몰리는 날). 날이 없으면 빈 글자 */
  day: string;
  /** 할 일이 끝나는 날. 나머지는 빈 글자 */
  until: string;
  url: string;
  /** 할 일을 끝냈다고 적은 때(ISO). 할 일이 아니거나 끝내지 않았으면 빈 글자 */
  done_at: string;
}

/** 오늘 정할 것 한 줄. 갈래(kind)의 뜻은 decisions.ts에 있다 */
export interface DecisionItem {
  id: string;
  kind: string;
  title: string;
  /** 왜 있는가. 할 일이면 빈 글자 */
  why: string;
  day: string;
  url: string;
}

export interface Upkeep {
  /** 오늘(KST). 2026-12-28 */
  today: string;
  items: UpkeepItem[];
  /** 급한 차례로 서 있다 */
  to_decide: DecisionItem[];
  /** 오늘 배포를 막는 까닭. 막지 않으면 빈 글자 */
  deploy_blocked: string;
}

export interface AiDay {
  day: string;
  calls: number;
  ok: number;
  failed: number;
  input: number;
  output: number;
  cost_usd: number | null;
}

export interface Dashboard {
  /** 전용 문이 아니라 토큰으로 들어왔는가. 그때만 나가기가 뜻이 있다 */
  needs_token: boolean;
  now: number;
  window: { start: number; end: number; step: number; points: number };
  build: { sha: string; environment: string; started_at: number; starts_24h: number };
  capacity: {
    in_flight: number;
    connections: number;
    hard_connections: number;
    threads: number;
    memory_mb: number | null;
    cpu_cores: number | null;
    host_cores: number | null;
    disk_free_bytes: number | null;
    disk_total_bytes: number | null;
  };
  slo: {
    target: number;
    availability_24h: number | null;
    availability_7d: number | null;
    bad_minutes: number;
    budget_minutes: number;
    budget_left: number;
  };
  current: Partial<Record<SeriesName | "p95_5m" | "error_share_5m", number | null>>;
  alerts: Alert[];
  alert_log: { at: number; title: string; kind: "firing" | "resolved"; value: number | null }[];
  marks: Mark[];
  traffic: {
    series: Record<SeriesName, Points>;
    /** 점마다 [구간 번호, 수] */
    latency: { bounds: number[]; counts: [number, number][][] };
    total: {
      requests: number;
      statuses: [number, number, number, number];
      files: number;
      visitors: number;
      page_views: number;
      up_seconds: number;
      counters: Record<string, number>;
    };
    routes: RouteStat[];
    pages: { name: string; count: number }[];
  };
  visitors_today: number;
  /** 월요일부터 일요일, 0시부터 23시. 한 시간에 온 요청의 평균 */
  week: Points[];
  errors: ErrorGroup[];
  logs: { at: number; level: string; text: string }[];
  jobs: JobStat[];
  crawler: CrawlStat[];
  board_troubles: BoardTrouble[];
  ai: {
    model: string;
    cap: number;
    last_error: string;
    waiting_for_page: number;
    waiting_for_ai: number;
    days: AiDay[];
  };
  /** 숫자뿐이다. 누구인지는 서버도 보내지 않는다 */
  usage: Record<"kakao" | "kakao_today" | "guests" | "guests_today" | "saves" | "saves_today" | "savers" | "devices" | "listeners", number>;
}

export interface InboxItem {
  id: number;
  notice_id: string;
  kind: ReportKind;
  detail: string;
  created_at: string;
  checked_at: string;
  title: string;
}

export interface Inbox {
  counts: Record<InboxState, number>;
  items: InboxItem[];
}

export interface StaleAnswerItem {
  id: string;
  question: string;
  category: string;
  old: { title: string; url: string };
  newer: { notice_id: string; title: string; posted_at: string; url: string };
}

export interface AdminAnswers {
  items: StaleAnswerItem[];
}

/** 읽은 값이 이상해 원문과 견줄 공지 */
export interface DoubtfulNotice {
  id: string;
  title: string;
  department: string;
  posted_at: string;
  reasons: string[];
}

/** 등록한 마감을 번호로 찾은 것과 이름으로 찾은 것을 견준 하루 */
export interface ComparedDay {
  day: string;
  registered: number;
  without_number: number;
  different: number;
  unknown: number;
  reasons: { why: string; count: number; notices: string[] }[];
  /** 오늘 알릴 마감과, 번호로 찾으면 달라질 알림 */
  told: number;
  told_differently: number;
  /** 그사이 다시 읽혀 번호를 물려준 결과의 수. 처음 견준 날은 null */
  handed_down: Record<string, number> | null;
}

/** 공지에서 읽은 값. 학생에게 보이는 것과 같다(app/services/notice_fixes.py) */
export interface NoticeValues {
  deadlines: DeadlineItem[];
  benefit_text: string;
  apply_url: string;
  /** 조건 하나가 한 줄 */
  eligibility: string[];
}

/** 배포 없이 넣은 고침. waiting은 넣었으나 아직 견주지 않은 것이고, 원문이 바뀌면 stale이다 */
export interface NoticeFix {
  /** 고침이 든 묶음 */
  name: string;
  state: "used" | "waiting" | "rejected" | "stale";
  why: string;
  added_at: string;
}

export interface AdminNotice {
  id: string;
  title: string;
  source_url: string;
  /** 받아 둔 원문. 아직 받지 못했으면 빈 글자 */
  body: string;
  values: NoticeValues;
  /** 다시 읽거나 고치기 전의 값. 그런 적이 없거나 지금 읽는 중이면 null */
  before: NoticeValues | null;
  read_by: "ai" | "seed" | "fix" | "rule";
  read_at: string;
  /** 시켜 둔 다시 읽기. 끝났거나 시킨 적이 없으면 null. 지운 고침이 되돌아가는 동안도 queued다 */
  reread: "queued" | "waiting_source" | "failed" | null;
  /** 고침이나 미리 읽은 답이 이겨 다시 물어도 값이 그대로면 false */
  can_reread: boolean;
  fix: NoticeFix | null;
  /** 오늘 남은 유료 AI 횟수 */
  budget_left: number;
}

/** 중지 단추 하나(app/services/pauses.py) */
export interface PauseSwitch {
  id: "alerts" | "ai" | "crawl";
  paused: boolean;
  /** 마지막으로 누른 때와 누른 곳. 누른 적이 없으면 빈 글자 */
  at: string;
  by: string;
  /** 설정으로 꺼져 있어 단추로 켤 수 없다 */
  off: boolean;
  /** 그 안에서 설정으로 꺼 둔 것. 재개해도 꺼진 채다 */
  off_parts: string[];
}

export interface Pauses {
  items: PauseSwitch[];
  /** 최근 것부터 */
  log: Pick<PauseSwitch, "id" | "paused" | "at" | "by">[];
}

export type RereadReply = "queued" | "waiting_source" | "no_budget";

const TIMEOUT_MS = 60_000; // 14일을 처음 읽을 때는 서버가 쉬어 가며 읽어 오래 걸린다

async function ask<T>(path: string, method = "GET", body?: object): Promise<T> {
  const res = await fetch(`/api/v1/admin/${path}`, {
    method,
    credentials: "same-origin",
    signal: AbortSignal.timeout(TIMEOUT_MS),
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const reply: { detail?: unknown } = await res.json().catch(() => ({}));
    throw new ApiError(typeof reply.detail === "string" ? reply.detail : `HTTP ${res.status}`, res.status);
  }
  return res.json() as Promise<T>;
}

export const rangeQuery = (range: TimeRange): string =>
  "last" in range ? `range=${range.last}` : `from=${range.from}&to=${range.to}`;

export const adminApi = {
  enter: (token: string) => ask<{ ok: boolean }>("session", "POST", { token }),
  leave: () => ask<{ ok: boolean }>("session", "DELETE"),
  dashboard: (range: TimeRange) => ask<Dashboard>(`overview?${rangeQuery(range)}`),
  inbox: (state: InboxState, limit: number) => ask<Inbox>(`inbox?state=${state}&limit=${limit}`),
  answers: () => ask<AdminAnswers>("answers"),
  notices: () => ask<{ items: DoubtfulNotice[] }>("notices"),
  deadlineIds: () => ask<{ is_switched_on: boolean; days: ComparedDay[] }>("deadline-ids"),
  notice: (id: string) => ask<AdminNotice>(`notices/${encodeURIComponent(id)}`),
  reread: (id: string) => ask<{ state: RereadReply }>(`notices/${encodeURIComponent(id)}/reread`, "POST"),
  /** 이 공지의 고침만 지운다. 같은 묶음의 다른 공지는 그대로다 */
  removeFix: (noticeId: string) => ask<{ ok: boolean }>(`notices/${encodeURIComponent(noticeId)}/fix`, "DELETE"),
  pauses: () => ask<Pauses>("pauses"),
  setPaused: (id: PauseSwitch["id"], paused: boolean) => ask<PauseSwitch>(`pauses/${id}`, "PUT", { paused }),
  upkeep: () => ask<Upkeep>("upkeep"),
  setUpkeepDone: (id: string, done: boolean) =>
    ask<{ id: string; done_at: string }>(`upkeep/${encodeURIComponent(id)}`, "PUT", { done }),
  operator: () => ask<{ devices: number }>("operator"),
  operatorLink: () => ask<{ url: string }>("operator", "POST"),
  operatorUnlink: () => ask<{ ok: boolean }>("operator", "DELETE"),
  setChecked: (id: number, checked: boolean) =>
    ask<{ id: number; checked_at: string }>(`inbox/${id}`, "PUT", { checked }),
};

export function isLockedOut(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export function isGone(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}
