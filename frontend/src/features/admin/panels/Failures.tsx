import { useState } from "react";
import { MetaLine } from "@/shared/ui/MetaLine";
import type { Dashboard, RouteStat } from "../adminApi";
import styles from "../admin.module.css";
import { formatClock, formatStamp, formatValue } from "../units";
import { type Column, DataTable } from "./DataTable";
import { ShowAll } from "./ShowAll";

const share = (part: number, row: RouteStat) => (row.count ? part / row.count : 0);

const ROUTES: Column<RouteStat>[] = [
  { id: "route", title: "경로", left: true, cell: (r) => <span className={styles.path}>{r.route}</span>, sort: (r) => r.route },
  { id: "count", title: "요청", cell: (r) => formatValue(r.count, "count"), sort: (r) => r.count },
  { id: "p50", title: "p50", cell: (r) => formatValue(r.p50, "ms"), sort: (r) => r.p50 },
  { id: "p95", title: "p95", cell: (r) => formatValue(r.p95, "ms"), sort: (r) => r.p95 },
  {
    id: "5xx",
    title: "5xx",
    cell: (r) => <span className={r.failed ? styles.critical : undefined}>{formatValue(r.failed, "count")}</span>,
    sort: (r) => r.failed,
  },
  { id: "4xx", title: "4xx %", cell: (r) => formatValue(share(r.refused, r), "percent"), sort: (r) => share(r.refused, r) },
];
const LOGS_AT_FIRST = 40;

/** 경로마다 얼마나 빨리 답하고 얼마나 틀리는가. 틀리는 경로는 드물게 불려도 맨 위다. */
export function RouteTable({ routes }: Pick<Dashboard["traffic"], "routes">) {
  const sorted = [...routes].sort((a, b) => b.failed - a.failed);
  return <DataTable label="경로별 요청" columns={ROUTES} rows={sorted} rowKey={(r) => r.route} most={15} />;
}

/** 묶인 예외. 누르면 스택이 열린다. */
export function ErrorList({ errors }: Pick<Dashboard, "errors">) {
  return errors.map((e) => (
    <details key={`${e.type}${e.where}${e.first_at}`} className={styles.item}>
      <summary>
        <b className={styles.critical}>{e.type}</b>
        <span>{e.message}</span>
        <span className={styles.dim}>
          <MetaLine parts={[`${e.count}번`, `마지막 ${formatStamp(e.last_at)}`, e.where]} />
        </span>
      </summary>
      <pre tabIndex={0}>{e.stack.join("\n")}</pre>
    </details>
  ));
}

export function LogLines({ logs }: Pick<Dashboard, "logs">) {
  const [all, setAll] = useState(false);
  return (
    <>
      {(all ? logs : logs.slice(0, LOGS_AT_FIRST)).map((line, i) => (
        <p key={`${line.at}-${i}`} className={styles.log}>
          <span>{formatClock(line.at)}</span>
          <span className={line.level === "INFO" ? undefined : styles.warning}>{line.level === "INFO" ? line.text : `${line.level} ${line.text}`}</span>
        </p>
      ))}
      <ShowAll total={logs.length} most={LOGS_AT_FIRST} open={all} onToggle={setAll} />
    </>
  );
}
