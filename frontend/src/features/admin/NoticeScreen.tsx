"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { isHttpUrl } from "@/features/questions/questionLinks";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Sheet } from "@/shared/ui/Sheet";
import { useToast } from "@/shared/ui/Toast";
import { type AdminNotice, adminApi, isGone, type NoticeFix, type RereadReply } from "./adminApi";
import styles from "./admin.module.css";
import { fieldsOf, lineKey, type ValueField, type ValueLine } from "./noticeValues";
import { Empty, LoadFailed, Panel } from "./panels/Panel";
import { ADMIN_KEY, NOTICES_KEY, noticeQuery, pausesQuery } from "./queries";
import { formatIso } from "./units";

const READ_BY: Record<AdminNotice["read_by"], string> = { ai: "AI", seed: "미리 읽은 답", fix: "고침", rule: "규칙" };
const FIX_STATES: Record<NoticeFix["state"], string> = { used: "쓰임", waiting: "기다림", rejected: "떨어짐", stale: "낡음" };

/** 공지 하나의 읽은 값과 원문. 여기서 값을 적어 넣지는 않는다. */
export function NoticeScreen({ id, refreshMs }: { id: string; refreshMs: number }) {
  const notice = useQuery(noticeQuery(id, refreshMs));
  const { data } = notice;
  useReviewsAfter(data?.reread);
  if (isGone(notice.error)) return <div className={styles.full}><Empty>없는 공지 ({id})</Empty></div>;
  const failed = notice.isError && (
    <div className={styles.full}>
      <LoadFailed />
      <button type="button" disabled={notice.isFetching} onClick={() => notice.refetch()} className={styles.button}>
        다시 시도
      </button>
    </div>
  );
  if (!data) return failed || <Empty>—</Empty>;
  return (
    <>
      {failed}
      <div className={`${styles.full} ${styles.noticeHead}`}>
        <h2>{data.title}</h2>
        <p>
          {isHttpUrl(data.source_url) && (
            <a href={data.source_url} target="_blank" rel="noopener noreferrer" className={styles.dimLink}>
              학교 원문
            </a>
          )}
          <a href={`/notice/?id=${encodeURIComponent(data.id)}`} className={styles.dimLink}>
            학생 화면
          </a>
        </p>
      </div>
      <div className={styles.compare}>
        <div>
          <Values notice={data} refreshMs={refreshMs} />
          {data.fix && <Fix noticeId={data.id} fix={data.fix} />}
        </div>
        <Panel title="원문" size="full">
          {data.body.trim() ? <p className={styles.source}>{data.body.trim()}</p> : <Empty>없음</Empty>}
        </Panel>
      </div>
    </>
  );
}

/** 다시 읽기가 끝나면 의견함의 `다시 볼 공지`도 새로 읽는다. 까닭이 사라졌을 수 있다. */
function useReviewsAfter(reread: AdminNotice["reread"] | undefined) {
  const qc = useQueryClient();
  const last = useRef(reread);
  useEffect(() => {
    if (last.current && reread === null) void qc.invalidateQueries({ queryKey: NOTICES_KEY });
    last.current = reread;
  }, [qc, reread]);
}

function Values({ notice, refreshMs }: { notice: AdminNotice; refreshMs: number }) {
  const pauses = useQuery(pausesQuery(refreshMs));
  const isPaused = pauses.data?.items.some(({ id, paused }) => id === "ai" && paused);
  const fields = fieldsOf(notice.values, notice.before);
  return (
    <Panel title="읽은 값" size="full" aside={<Reread notice={notice} />}>
      <div className={styles.meta}>
        <MetaLine parts={[READ_BY[notice.read_by], formatIso(notice.read_at), isPaused ? "유료 AI 중지" : `오늘 남은 AI ${notice.budget_left}`]} />
      </div>
      <p role="status" className={styles.told}>
        {toldOf(notice, fields)}
      </p>
      <dl className={styles.values}>
        {fields.map((field) => (
          <div key={field.title}>
            <dt>{field.title}</dt>
            {field.isChanged ? (
              <dd className={styles.changed}>
                <Side title="앞" lines={field.before} others={field.now} />
                <Side title="지금" lines={field.now} others={field.before} />
              </dd>
            ) : (
              <dd>
                <Lines lines={field.now} />
              </dd>
            )}
          </div>
        ))}
      </dl>
    </Panel>
  );
}

/** 다시 읽기가 어디까지 왔는지. 할 말이 없으면 빈 글자다 */
function toldOf(notice: AdminNotice, fields: ValueField[]): string {
  // 고침을 지웠는데 서버가 다른 공지를 읽는 중이라 값이 아직 돌아오지 않았다
  if (notice.reread === "queued") return !notice.fix && notice.read_by === "fix" ? "되돌리는 중" : "읽는 중";
  if (notice.reread === "waiting_source") return "원문을 받은 뒤 읽습니다.";
  if (notice.reread === "failed") return "읽지 못했습니다.";
  return notice.before && !fields.some((field) => field.isChanged) ? "달라진 값이 없습니다." : "";
}

function Side({ title, lines, others }: { title: string; lines: ValueLine[]; others: ValueLine[] }) {
  const same = new Set(others.map(lineKey));
  return (
    <div>
      <b>{title}</b>
      <Lines lines={lines} isSame={(line) => same.has(lineKey(line))} />
    </div>
  );
}

function Lines({ lines, isSame }: { lines: ValueLine[]; /** 앞뒤가 같은 줄은 옅게 둔다 */ isSame?: (line: ValueLine) => boolean }) {
  if (lines.length === 0) return <p className={styles.dim}>없음</p>;
  return (
    <ul>
      {lines.map((line, at) => (
        <li key={`${at}-${lineKey(line)}`} className={isSame?.(line) ? styles.quiet : undefined}>
          {line.name && <span>{line.name}</span>}
          {isHttpUrl(line.text) ? (
            <a href={line.text} target="_blank" rel="noopener noreferrer" className={styles.dimLink}>
              {line.text}
            </a>
          ) : (
            <p>{line.text}</p>
          )}
          {line.quote && <q>{line.quote}</q>}
        </li>
      ))}
    </ul>
  );
}

/** 값을 넣지 않고 다시 묻기만 한다. 유료라 읽는 중에는 또 누를 수 없다. */
function Reread({ notice }: { notice: AdminNotice }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { queryKey } = noticeQuery(notice.id, 0);
  const ask = useMutation({
    mutationFn: () => adminApi.reread(notice.id),
    onSuccess: ({ state }: { state: RereadReply }) => {
      if (state === "no_budget") toast("오늘 한도를 다 썼어요", { failed: true });
      return qc.invalidateQueries({ queryKey });
    },
    onError: () => toast("다시 읽지 못했어요", { failed: true }),
  });
  const isWaiting = notice.reread === "queued" || notice.reread === "waiting_source";
  return (
    <button
      type="button"
      disabled={ask.isPending || isWaiting || notice.budget_left <= 0 || !notice.can_reread}
      onClick={() => ask.mutate()}
      className={styles.button}
    >
      다시 읽기
    </button>
  );
}

function Fix({ noticeId, fix }: { noticeId: string; fix: NoticeFix }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const finish = async () => {
    // 창부터 닫는다. 이 칸이 사라질 때 열려 있으면 그 안에 뜬 알림도 함께 사라진다
    setAsking(false);
    // 값과 다시 볼 공지의 까닭이 함께 바뀐다
    await qc.invalidateQueries({ queryKey: ADMIN_KEY });
    toast("고침을 지웠어요");
  };
  const remove = useMutation({
    mutationFn: () => adminApi.removeFix(noticeId),
    onSuccess: finish,
    // 앞서 지워졌는데 답만 끊겼으면 고침이 없다고 한다
    onError: (error) => (isGone(error) ? finish() : toast("지우지 못했어요", { failed: true })),
  });
  return (
    <Panel
      title="고침"
      size="full"
      aside={
        <button type="button" disabled={remove.isPending} onClick={() => setAsking(true)} className={styles.button}>
          지우기
        </button>
      }
    >
      <div className={styles.fix}>
        <p>
          <b>{FIX_STATES[fix.state]}</b>
          {fix.state === "stale" ? "원문이 바뀌어 이 고침을 쓰지 않습니다." : fix.why}
        </p>
        <div className={styles.meta}>
          <MetaLine parts={[fix.name, formatIso(fix.added_at)]} />
        </div>
      </div>
      <Sheet
        open={asking}
        onClose={() => setAsking(false)}
        title="고침을 지울까요?"
        footer={
          <button type="button" disabled={remove.isPending} onClick={() => remove.mutate()} className={`${BUTTON_PRIMARY} w-full`}>
            지우기
          </button>
        }
      >
        {null}
      </Sheet>
    </Panel>
  );
}
