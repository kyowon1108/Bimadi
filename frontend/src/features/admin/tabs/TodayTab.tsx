"use client";

import { CaretRight } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { MetaLine } from "@/shared/ui/MetaLine";
import { useToast } from "@/shared/ui/Toast";
import { adminApi } from "../adminApi";
import styles from "../admin.module.css";
import { countOf, type Decision } from "../decisions";
import { Empty, LoadFailed } from "../panels/Panel";
import { ShowAll } from "../panels/ShowAll";
import { UPKEEP_KEY } from "../queries";

const AT_FIRST = 10;

/** 첫 화면. 정할 것만 한 줄씩 두고, 줄마다 할 수 있는 일은 하나다. */
export function TodayTab({
  rows,
  isUnsure,
  onRetry,
}: {
  /** 아직 읽지 못했으면 null. 없는 것과 다르다 */
  rows: Decision[] | null;
  /** 읽지 못한 것이 있다. 보이는 줄이 다가 아닐 수 있다 */
  isUnsure: boolean;
  onRetry: () => void;
}) {
  const [all, setAll] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);
  const count = rows && countOf(rows);
  return (
    <section aria-label="오늘 정할 것" className={`${styles.full} ${styles.read} ${styles.decide}`}>
      <h2 ref={head} tabIndex={-1} className={styles.verdict}>
        {count === 0 && !isUnsure ? "오늘 정할 것 없음" : "오늘 정할 것"}
        {Boolean(count) && <span>{count}</span>}
      </h2>
      {isUnsure && (
        <>
          <LoadFailed />
          <button type="button" onClick={onRetry} className={styles.button}>
            다시 시도
          </button>
        </>
      )}
      {!rows && !isUnsure && <Empty>—</Empty>}
      <ul>{rows?.slice(0, all ? undefined : AT_FIRST).map((row) => <DecisionRow key={row.id} row={row} onFinish={() => head.current?.focus({ preventScroll: true })} />)}</ul>
      <ShowAll total={rows?.length ?? 0} most={AT_FIRST} open={all} onToggle={setAll} />
    </section>
  );
}

function DecisionRow({ row, onFinish }: { row: Decision; /** 줄이 사라져 초점을 둘 곳이 없어진다 */ onFinish: () => void }) {
  return (
    <li className={row.isNote ? styles.quiet : undefined}>
      <div>
        <div className={styles.meta}>
          <MetaLine parts={[row.kind, row.day]} />
        </div>
        {row.href ? (
          <a href={row.href} className={styles.link}>
            {row.title}
          </a>
        ) : (
          <b className={styles.link}>{row.title}</b>
        )}
        {row.why && <p>{row.why}</p>}
      </div>
      {row.taskId ? <Finish id={row.taskId} title={row.title} onFinish={onFinish} /> : row.href && <CaretRight size={16} weight="bold" aria-hidden />}
    </li>
  );
}

/** 할 일을 완료로 적는다. 잘못 눌렀으면 되돌리고, 나중에는 운영 달력에서 되돌린다. */
function Finish({ id, title, onFinish }: { id: string; title: string; onFinish: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const mark = useMutation({
    scope: { id: "upkeep" }, // 누른 차례대로 하나씩 저장한다
    mutationFn: (done: boolean) => adminApi.setUpkeepDone(id, done),
    onSuccess: async (_, done) => {
      await qc.invalidateQueries({ queryKey: UPKEEP_KEY });
      if (!done) return;
      onFinish();
      toast("완료 처리했어요", { action: { label: "되돌리기", onClick: () => mark.mutate(false) } });
    },
    onError: () => toast("저장하지 못했어요", { failed: true }),
  });
  return (
    <button type="button" aria-label={`${title} 완료`} disabled={mark.isPending} onClick={() => mark.mutate(true)} className={styles.button}>
      완료
    </button>
  );
}
