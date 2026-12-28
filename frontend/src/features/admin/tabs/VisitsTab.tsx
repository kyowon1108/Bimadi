import type { Dashboard } from "../adminApi";
import styles from "../admin.module.css";
import { type SeriesSpec, TimeSeries } from "../charts/TimeSeries";
import { WeekHeatmap } from "../charts/WeekHeatmap";
import { type Column, DataTable } from "../panels/DataTable";
import { Panel } from "../panels/Panel";
import { Stat, Stats } from "../panels/Stat";
import { formatValue } from "../units";

const VISITS: SeriesSpec[] = [
  { key: "page_views", label: "페이지뷰", color: "first" },
  { key: "visitors", label: "방문자", color: "second" },
];
const PAGES: Column<{ name: string; count: number }>[] = [
  { id: "path", title: "화면", left: true, cell: (p) => <span className={styles.path}>{p.name}</span>, sort: (p) => p.name },
  { id: "views", title: "페이지뷰", lead: true, cell: (p) => formatValue(p.count, "count"), sort: (p) => p.count },
];

/** 얼마나 오고 무엇을 보고 언제 몰리는가. */
export function VisitsTab({ data }: { data: Dashboard }) {
  const { usage, visitors_today: visitors } = data;
  const { total, pages } = data.traffic;
  const count = (value: number) => formatValue(value, "count");
  return (
    <>
      <div className={styles.full}>
        <Stats>
          <Stat title="오늘 방문자" value={count(visitors)} />
          <Stat title="카카오 가입" value={count(usage.kakao)} note={`오늘 ${count(usage.kakao_today)}`} />
          <Stat title="로그인 없이 사용" value={count(usage.guests)} note={`오늘 ${count(usage.guests_today)}`} />
          <Stat title="찜" value={count(usage.saves)} note={`${count(usage.savers)}명, 오늘 ${count(usage.saves_today)}`} />
        </Stats>
      </div>
      <TimeSeries title="페이지뷰와 방문자" unit="count" size="wide" series={VISITS} aside={`${formatValue(total.page_views, "count")}뷰`} />
      <Panel title="화면별 페이지뷰" size="tall">
        <DataTable label="화면별 페이지뷰" columns={PAGES} rows={pages} rowKey={(p) => p.name} empty="없음" most={12} />
      </Panel>
      <WeekHeatmap />
    </>
  );
}
