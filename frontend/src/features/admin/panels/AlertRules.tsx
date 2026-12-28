import type { Alert, Dashboard } from "../adminApi";
import styles from "../admin.module.css";
import { formatSignal } from "../alertText";
import { formatAgo, formatDuration, formatStamp } from "../units";
import { type Column, DataTable } from "./DataTable";

/** 급한 차례. 울린 것, 울리기 직전, 지금 값이 가까운 것, 정상, 자료 없음 */
const RANKS = ["발생", "대기", "주의", "정상", "자료 없음"] as const;

function stateOf(alert: Alert): (typeof RANKS)[number] {
  if (alert.status === "firing") return "발생";
  if (alert.status === "pending") return "대기";
  if (alert.level === "warning" || alert.level === "critical") return "주의";
  return alert.status === "ok" ? "정상" : "자료 없음";
}
const rankOf = (alert: Alert) => RANKS.indexOf(stateOf(alert));

/** 무엇이 어떤 때에 울리는가. 급한 것이 위다. */
export function AlertRules({ alerts, now }: Pick<Dashboard, "alerts" | "now">) {
  const rules: Column<Alert>[] = [
    { id: "name", title: "알림", left: true, cell: (a) => a.title, sort: (a) => a.title },
    { id: "status", title: "상태", left: true, lead: true, cell: (a) => <span className={a.status === "firing" ? styles[a.severity] : undefined}>{stateOf(a)}</span>, sort: rankOf },
    { id: "value", title: "값", cell: (a) => formatSignal(a.signal, a.value) },
    { id: "expr", title: "조건", left: true, cell: (a) => a.expr },
    { id: "for", title: "지속", cell: (a) => (a.for_s ? formatDuration(a.for_s) : "바로"), sort: (a) => a.for_s },
    { id: "since", title: "바뀐 때", cell: (a) => (a.since ? formatAgo(a.since, now) : "—"), sort: (a) => a.since },
  ];
  const sorted = [...alerts].sort((a, b) => rankOf(a) - rankOf(b));
  return <DataTable label="알림 규칙" columns={rules} rows={sorted} rowKey={(a) => a.name} quiet={(a) => rankOf(a) > RANKS.indexOf("주의")} />;
}

/** 14일 동안 언제 울렸는가. */
export function AlertLog({ log }: { log: Dashboard["alert_log"] }) {
  return (
    <DataTable
      label="알림 이력"
      rows={log}
      rowKey={(e) => `${e.at}${e.title}${e.kind}`}
      most={10}
      columns={[
        { id: "name", title: "알림", left: true, cell: (e) => e.title },
        { id: "kind", title: "상태", left: true, lead: true, cell: (e) => <span className={e.kind === "firing" ? styles.critical : styles.dim}>{e.kind === "firing" ? "발생" : "해소"}</span> },
        { id: "at", title: "때", cell: (e) => formatStamp(e.at) },
      ]}
    />
  );
}
