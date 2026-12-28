import { Fold } from "@/features/term/Fold";
import type { UseQueryResult } from "@tanstack/react-query";
import type { Dashboard, Level, Pauses } from "../adminApi";
import styles from "../admin.module.css";
import { levelOf, linesOf } from "../alertText";
import { type SeriesSpec, type Threshold, TimeSeries } from "../charts/TimeSeries";
import { OperatorPhone } from "../OperatorPhone";
import { AlertLog, AlertRules } from "../panels/AlertRules";
import { ErrorList, LogLines, RouteTable } from "../panels/Failures";
import { Stat, Stats } from "../panels/Stat";
import { PauseLog, PauseSwitches } from "../PauseSwitches";
import { formatDuration, formatValue } from "../units";

const STATUS: SeriesSpec[] = [
  { key: "rps_2xx", label: "2xx", color: "soft" },
  { key: "rps_3xx", label: "3xx", color: "mid" },
  { key: "rps_4xx", label: "4xx", color: "second" },
  { key: "rps_5xx", label: "5xx", color: "critical" },
];
const LATENCY: SeriesSpec[] = [
  { key: "p50", label: "p50", color: "first" },
  { key: "p95", label: "p95", color: "second" },
  { key: "p99", label: "p99", color: "dashed" },
];
const CPU: SeriesSpec[] = [{ key: "cpu_cores", label: "사용량", color: "first" }];
const RSS: SeriesSpec[] = [{ key: "rss_mb", label: "RSS(최대)", color: "first" }];
const FAILURES: SeriesSpec[] = [
  { key: "count_5xx", label: "5xx", color: "critical" },
  { key: "count_shed", label: "503 거절", color: "criticalSoft" },
  { key: "count_429", label: "429", color: "second" },
  { key: "count_4xx", label: "그 밖의 4xx", color: "mid" },
];
const IN_FLIGHT: SeriesSpec[] = [{ key: "in_flight", label: "최대", color: "first" }];
const CONNECTIONS: SeriesSpec[] = [{ key: "connections", label: "최대", color: "first" }];
const POOL: SeriesSpec[] = [
  { key: "pool_busy", label: "사용 중(최대)", color: "first" },
  { key: "pool_waiting", label: "대기(최대)", color: "second" },
];
const LAG: SeriesSpec[] = [
  { key: "loop_lag_max", label: "최대", color: "second" },
  { key: "loop_lag_avg", label: "평균", color: "first" },
];
const THROTTLED: SeriesSpec[] = [{ key: "cpu_throttled", label: "스로틀된 주기", color: "second" }];
const DB: SeriesSpec[] = [
  { key: "db_tx_p50", label: "p50", color: "first" },
  { key: "db_tx_p95", label: "p95", color: "second" },
  { key: "db_lock_p95", label: "잠금 p95", color: "dashed" },
];
const WAL: SeriesSpec[] = [{ key: "wal_mb", label: "WAL(최대)", color: "first" }];
const DISK: SeriesSpec[] = [{ key: "disk_free", label: "여유", color: "first" }];
const CACHE = [
  { name: "reply", label: "응답", color: "first" },
  { name: "feed", label: "공지 목록", color: "second" },
  { name: "forecast", label: "예정 공지", color: "dashed" },
  { name: "search", label: "검색 색인", color: "mid" },
] as const;
const HITS: SeriesSpec[] = CACHE.map(({ name, label, color }) => ({ key: `hit_${name}`, label, color }));
const BUILDS: SeriesSpec[] = CACHE.map(({ name, label, color }) => ({ key: `build_${name}`, label, color }));
const GB = 1024 ** 3;

const count = (value: number) => formatValue(value, "count");
const limit = (value: number | null, text: string): Threshold[] => (value === null ? [] : [{ value, label: `한도 ${text}`, level: "critical" }]);

/** 지금 괜찮은가 넷과 그래프 넷. 나머지는 알림이 울렸을 때 펴 보는 것이라 접어 둔다. */
export function ServerTab({ data, pauses }: { data: Dashboard; pauses: UseQueryResult<Pauses> }) {
  const { slo, current, capacity, build, alerts, traffic, errors, logs, alert_log: log, now } = data;
  const meets = (share: number | null): Level => (share === null ? "no_data" : share >= slo.target ? "ok" : "critical");
  // 5분에 스무 번이 안 되면 규칙이 판단하지 않는다(signals.py의 ENOUGH_REQUESTS)
  const quiet = (level: Level, seen: number | null | undefined) => (level === "no_data" && seen != null ? "표본 적음" : undefined);
  const latency = levelOf(alerts, "p95_ms");
  const failing = levelOf(alerts, "error_share");
  return (
    <>
      <PauseSwitches pauses={pauses} />
      <div className={styles.full}>
        <Stats>
          <Stat title="가용률 (24시간)" value={formatValue(slo.availability_24h, "percent")} note={`7일 ${formatValue(slo.availability_7d, "percent")}`} level={meets(slo.availability_24h)} />
          <Stat title="오류율 (5xx, 5분)" value={formatValue(current.error_share_5m, "percent")} level={failing} levelText={quiet(failing, current.error_share_5m)} />
          <Stat title="응답 시간 p95 (5분)" value={formatValue(current.p95_5m, "ms")} level={latency} levelText={quiet(latency, current.p95_5m)} />
          <Stat title="가동 시간" value={formatDuration(now - build.started_at)} note={build.sha.slice(0, 7)} />
        </Stats>
      </div>
      <TimeSeries title="상태 코드별 요청" unit="reqps" kind="stack" size="half" series={STATUS} aside={`${count(traffic.total.requests)}건`} />
      <TimeSeries title="응답 시간(TTFB)" unit="ms" size="half" series={LATENCY} thresholds={linesOf(alerts, "p95_ms")} />
      <TimeSeries
        title="CPU 사용량"
        unit="cores"
        kind="area"
        size="half"
        series={CPU}
        thresholds={capacity.cpu_cores ? limit(capacity.cpu_cores, formatValue(capacity.cpu_cores, "cores")) : []}
        aside={capacity.cpu_cores ? `한도 ${formatValue(capacity.cpu_cores, "cores")}` : `호스트 ${capacity.host_cores ?? "—"}코어`}
      />
      <TimeSeries
        title="메모리(RSS)"
        unit="mb"
        kind="area"
        size="half"
        series={RSS}
        thresholds={capacity.memory_mb ? [...linesOf(alerts, "rss_share", capacity.memory_mb), ...limit(capacity.memory_mb, formatValue(capacity.memory_mb, "mb"))] : []}
        aside={capacity.memory_mb ? `한도 ${formatValue(capacity.memory_mb, "mb")}` : "한도 없음"}
      />
      <div className={`${styles.full} ${styles.folds}`}>
        <Fold title="예외" count={errors.length}>
          <ErrorList errors={errors} />
        </Fold>
        <Fold title="경로별 요청" count={traffic.routes.length}>
          <RouteTable routes={traffic.routes} />
        </Fold>
        <Fold title="알림 규칙" count={alerts.length}>
          <AlertRules alerts={alerts} now={now} />
        </Fold>
        <Fold title="알림 이력" count={log.length}>
          <AlertLog log={log} />
        </Fold>
        <Fold title="중지 이력" count={pauses.data?.log.length ?? 0}>
          <PauseLog log={pauses.data?.log ?? []} />
        </Fold>
        <Fold title="그래프" count={11}>
          <div className={styles.charts}>
            <MoreCharts data={data} />
          </div>
        </Fold>
        <Fold title="로그" count={logs.length}>
          <LogLines logs={logs} />
        </Fold>
      </div>
      <OperatorPhone />
    </>
  );
}

/** 알림 규칙이 보는 값과 캐시. 울렸거나 느려진 까닭을 찾을 때 편다. */
function MoreCharts({ data: { alerts, capacity, current } }: { data: Dashboard }) {
  const { disk_free_bytes: free, disk_total_bytes: total } = capacity;
  const disk = free !== null && total !== null ? `${count(free / GB)} / ${count(total / GB)} GB` : undefined;
  return (
    <>
      <TimeSeries title="종류별 오류" unit="count" kind="bars" series={FAILURES} />
      <TimeSeries title="처리 중 요청" unit="count" kind="area" series={IN_FLIGHT} thresholds={limit(capacity.in_flight, count(capacity.in_flight))} aside={`${capacity.in_flight}부터 거절`} />
      <TimeSeries title="열린 연결" unit="count" kind="area" series={CONNECTIONS} thresholds={limit(capacity.connections, count(capacity.connections))} aside={`${capacity.connections}부터 거절`} />
      <TimeSeries title="스레드 풀" unit="count" series={POOL} thresholds={limit(capacity.threads, count(capacity.threads))} aside={`모두 ${capacity.threads}`} />
      <TimeSeries title="이벤트 루프 지연" unit="ms" series={LAG} thresholds={linesOf(alerts, "loop_lag_ms")} />
      <TimeSeries title="CPU 스로틀링" unit="percent" series={THROTTLED} thresholds={linesOf(alerts, "cpu_throttled")} />
      <TimeSeries title="SQLite 응답 시간" unit="ms" series={DB} />
      <TimeSeries title="WAL 크기" unit="mb" kind="area" series={WAL} thresholds={linesOf(alerts, "wal_mb")} aside={`DB ${formatValue(current.db_mb, "mb")}`} />
      <TimeSeries title="디스크 여유" unit="percent" kind="area" series={DISK} thresholds={linesOf(alerts, "disk_free")} aside={disk} top={1} />
      <TimeSeries title="캐시 적중률" unit="percent" series={HITS} top={1} />
      <TimeSeries title="캐시 재생성 시간" unit="ms" kind="bars" series={BUILDS} />
    </>
  );
}
