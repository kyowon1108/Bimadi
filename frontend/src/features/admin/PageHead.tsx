import { ArrowClockwise, ArrowLeft } from "@phosphor-icons/react";
import styles from "./admin.module.css";
import { RangePicker, type RangePickerProps } from "./RangePicker";
import { formatClock, formatMinute } from "./units";

export interface ReadState {
  /** 보이는 값을 읽은 때(초) */
  at: number;
  /** 마지막으로 읽는 데 실패했다. 보이는 값은 그 전 것이다 */
  isStale: boolean;
  isFetching: boolean;
  onRefresh: () => void;
}

/** 탭 이름, 기간, 읽은 때. 어느 폭에서나 한 줄이다. */
export function PageHead({
  title,
  backTo,
  range,
  read,
}: {
  title: string;
  /** 탭에서 한 단계 들어온 곳에서 돌아갈 주소 */
  backTo?: string;
  /** 기간이 뜻이 없는 탭에는 없다 */
  range?: RangePickerProps;
  read: ReadState;
}) {
  return (
    <header className={styles.head}>
      {backTo && (
        <a href={backTo} aria-label="뒤로" className={styles.iconButton}>
          <ArrowLeft size={20} weight="bold" aria-hidden />
        </a>
      )}
      <h1>{title}</h1>
      {range && <RangePicker {...range} />}
      <p title={formatClock(read.at)} className={read.isStale ? styles.critical : undefined}>
        {read.isStale && <b>끊김 </b>}
        {formatMinute(read.at)}
      </p>
      <button type="button" aria-label="새로고침" title="새로고침" disabled={read.isFetching} onClick={read.onRefresh} className={styles.iconButton}>
        <ArrowClockwise size={20} aria-hidden />
      </button>
    </header>
  );
}
