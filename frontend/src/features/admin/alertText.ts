import type { Alert, Dashboard, Level, SignalName } from "./adminApi";
import type { TabId } from "./places";
import { formatValue, type Unit } from "./units";

const UNITS: Record<SignalName, Unit> = {
  error_share: "percent",
  p95_ms: "ms",
  shed: "count",
  rss_share: "percent",
  cpu_throttled: "percent",
  loop_lag_ms: "ms",
  pool_waiting: "count",
  disk_free: "percent",
  wal_mb: "mb",
  restarts: "count",
  crawler_stale: "count",
  job_failures: "count",
  ai_cap_share: "percent",
  ai_failures: "count",
  budget_left: "percent",
  rebuild_s: "count",
};

export function formatSignal(signal: SignalName, value: number | null): string {
  if (signal === "crawler_stale" && value !== null) return `${Math.round(value)}분`;
  if (signal === "rebuild_s" && value !== null) return `${Math.round(value)}초`;
  // 다 쓰고 넘긴 만큼은 읽을 뜻이 없다
  if (signal === "budget_left" && value !== null) return formatValue(Math.max(value, 0), "percent");
  return formatValue(value, UNITS[signal]);
}

export function levelOf(alerts: readonly Alert[], signal: SignalName): Level {
  return alerts.find((a) => a.signal === signal)?.level ?? "no_data";
}

/** 그래프에 긋는 문턱선. 서버의 규칙표와 같은 수다. */
export function linesOf(alerts: readonly Alert[], signal: SignalName, scale = 1) {
  const rule = alerts.find((a) => a.signal === signal);
  if (!rule) return [];
  const line = (value: number, word: string, level: "warning" | "critical") => ({
    value: value * scale,
    label: `${word} ${formatSignal(signal, value)}`,
    level,
  });
  const near = rule.warn_at === null ? [] : [line(rule.warn_at, "주의", "warning")];
  return [...near, line(rule.threshold, "알림", rule.severity)];
}

const COLLECTING = new Set<SignalName>(["crawler_stale", "job_failures", "ai_failures", "ai_cap_share"]);

/** 울린 까닭을 볼 수 있는 탭 */
export const tabOfSignal = (signal: SignalName): TabId => (COLLECTING.has(signal) ? "collect" : "server");

/** 실패하고 있는 작업과 쉬고 있는 학교 서버의 수. */
export function troubles({ jobs, crawler, board_troubles }: Pick<Dashboard, "jobs" | "crawler" | "board_troubles">): number {
  return jobs.filter((j) => j.failures > 0).length + crawler.filter((c) => c.backoff_until !== null).length + board_troubles.length;
}
