import { Fold } from "@/features/term/Fold";
import type { AiDay, BoardTrouble, CrawlStat, Dashboard, JobStat } from "../adminApi";
import styles from "../admin.module.css";
import { type SeriesSpec, TimeSeries } from "../charts/TimeSeries";
import { type Column, DataTable, TroubleTable } from "../panels/DataTable";
import { Panel } from "../panels/Panel";
import { Stat, Stats } from "../panels/Stat";
import { formatAgo, formatDate, formatDuration, formatMinute, formatStamp, formatValue } from "../units";

const CRAWL: SeriesSpec[] = [
  { key: "crawl_ok", label: "성공", color: "mid" },
  { key: "crawl_failed", label: "실패", color: "critical" },
];
const PUSH: SeriesSpec[] = [
  { key: "push_sent", label: "보냄", color: "mid" },
  { key: "push_gone", label: "사라진 구독", color: "second" },
  { key: "push_failed", label: "실패", color: "critical" },
];

const usd = (value: number | null) => (value === null ? "—" : `$${value.toFixed(2)}`);
const count = (value: number) => formatValue(value, "count");
const AI_DAYS: Column<AiDay>[] = [
  { id: "day", title: "날짜", left: true, cell: (d) => formatDate(Date.parse(`${d.day}T12:00:00+09:00`) / 1000) },
  { id: "calls", title: "호출", cell: (d) => count(d.calls) },
  { id: "failed", title: "실패", cell: (d) => <span className={d.failed ? styles.critical : undefined}>{d.failed}</span> },
  { id: "tokens", title: "토큰", cell: (d) => count(d.input + d.output) },
  { id: "cost", title: "어림 비용", cell: (d) => usd(d.cost_usd) },
];

const jobIsFine = (j: JobStat) => j.failures === 0;
const crawlIsFine = (c: CrawlStat) => c.backoff_until === null && (!c.last_status || c.last_status === "200");

function crawlState(c: CrawlStat): string {
  if (c.backoff_until !== null) return `쉬는 중 ~${formatMinute(c.backoff_until)}`;
  if (crawlIsFine(c)) return c.last_status ? "정상" : "—";
  return c.last_status === "network" ? "연결 실패" : c.last_status;
}

/** 게시판, 작업, 수집기가 제때 돌고 공지를 제때 읽는가. 문제 있는 것만 펼쳐 둔다. */
export function CollectTab({ data }: { data: Dashboard }) {
  const { now, jobs, crawler, board_troubles: troubles, usage, ai } = data;
  const today = ai.days[ai.days.length - 1];
  const ago = (at: number | null) => <span title={at === null ? undefined : formatStamp(at)}>{formatAgo(at, now)}</span>;

  const troubleColumns: Column<BoardTrouble>[] = [
    { id: "name", title: "게시판", left: true, cell: (t) => t.name, sort: (t) => t.name },
    { id: "reason", title: "까닭", left: true, lead: true, cell: (t) => <b className={styles.critical}>{t.reason}</b>, sort: (t) => t.reason },
    { id: "since", title: "알아챈 때", cell: (t) => ago(t.since), sort: (t) => t.since },
  ];

  const jobName: Column<JobStat> = { id: "name", title: "작업", left: true, cell: (j) => j.name, sort: (j) => j.name };
  const jobTimes: Column<JobStat>[] = [
    { id: "last", title: "마지막 실행", cell: (j) => ago(j.started_at), sort: (j) => j.started_at },
    { id: "success", title: "마지막 성공", cell: (j) => ago(j.succeeded_at), sort: (j) => j.succeeded_at },
    { id: "duration", title: "걸린 시간", cell: (j) => formatValue(j.duration_ms, "ms"), sort: (j) => j.duration_ms },
    {
      id: "next",
      title: "다음 실행",
      cell: (j) => (j.next_at === null ? "—" : j.next_at <= now ? "곧" : `${formatDuration(j.next_at - now)} 뒤`),
      sort: (j) => j.next_at,
    },
  ];
  const failedJobs: Column<JobStat>[] = [
    jobName,
    { id: "state", title: "상태", left: true, lead: true, cell: (j) => <b className={styles.critical}>연속 실패 {j.failures}</b>, sort: (j) => j.failures },
    { id: "error", title: "오류", left: true, cell: (j) => j.last_error || "—", sort: (j) => j.last_error },
    ...jobTimes,
  ];
  const fineJobs: Column<JobStat>[] = [
    jobName,
    { id: "state", title: "상태", left: true, lead: true, cell: (j) => (j.running ? "실행 중" : "정상"), sort: (j) => Number(j.running) },
    ...jobTimes,
  ];

  const crawlColumns: Column<CrawlStat>[] = [
    { id: "host", title: "서버", left: true, cell: (c) => `${c.host}${c.boards > 1 ? ` +${c.boards - 1}` : ""}`, sort: (c) => c.host },
    {
      id: "state",
      title: "상태",
      left: true,
      lead: true,
      cell: (c) => (crawlIsFine(c) ? crawlState(c) : <b className={styles.critical}>{crawlState(c)}</b>),
      sort: (c) => c.last_status,
    },
    { id: "success", title: "마지막 성공", cell: (c) => ago(c.last_success), sort: (c) => c.last_success },
    { id: "requests", title: "오늘 요청", cell: (c) => formatValue(c.requests, "count"), sort: (c) => c.requests },
    { id: "failed", title: "실패", cell: (c) => formatValue(c.failed, "count"), sort: (c) => c.failed },
    { id: "quota", title: "하루 한도", cell: (c) => `${c.quota_used} / ${c.quota}`, sort: (c) => c.quota_used / c.quota },
    { id: "new", title: "새 공지(1일)", cell: (c) => formatValue(c.new_notices, "count"), sort: (c) => c.new_notices },
  ];
  return (
    <>
      {troubles.length > 0 && (
        <Panel title="수집 중단 게시판" count={troubles.length} size="full">
          <DataTable label="수집 중단 게시판" columns={troubleColumns} rows={troubles} rowKey={(t) => t.board} />
        </Panel>
      )}
      <Panel title="백그라운드 작업" size="full">
        <TroubleTable label="백그라운드 작업" columns={failedJobs} fine={fineJobs} rows={jobs} isFine={jobIsFine} rowKey={(j) => j.name} empty="기록 없음" />
      </Panel>
      <Panel title="수집기" size="full">
        <TroubleTable label="수집기" columns={crawlColumns} fine={crawlColumns} rows={crawler} isFine={crawlIsFine} rowKey={(c) => c.server} />
      </Panel>
      <Panel title="AI" size="full">
        <Stats>
          <Stat title="오늘 호출" value={count(today?.calls ?? 0)} note={`한도 ${count(ai.cap)}`} />
          <Stat title="오늘 어림 비용" value={usd(today?.cost_usd ?? null)} />
          <Stat title="원문 대기" value={count(ai.waiting_for_page)} />
          <Stat title="분석 대기" value={count(ai.waiting_for_ai)} />
        </Stats>
        {ai.last_error && <p className={styles.lastError}>마지막 오류: {ai.last_error}</p>}
        <Fold title="날짜별" count={ai.days.length}>
          <DataTable label="날짜별 AI 사용량" columns={AI_DAYS} rows={[...ai.days].reverse()} rowKey={(d) => d.day} />
        </Fold>
      </Panel>
      <TimeSeries title="수집 요청" unit="count" kind="bars" size="half" series={CRAWL} />
      <TimeSeries title="푸시 알림" unit="count" kind="bars" size="half" series={PUSH} aside={`${formatValue(usage.devices, "count")}대 구독`} />
    </>
  );
}
