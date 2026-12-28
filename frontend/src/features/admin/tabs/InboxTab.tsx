"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { isHttpUrl, questionHref } from "@/features/questions/questionLinks";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { TextTabs } from "@/shared/ui/TextTabs";
import { useToast } from "@/shared/ui/Toast";
import { adminApi, type InboxItem, type InboxState } from "../adminApi";
import styles from "../admin.module.css";
import { ComparedDays } from "../panels/ComparedDays";
import { Empty, LoadFailed, Panel, Split } from "../panels/Panel";
import { ShowAll } from "../panels/ShowAll";
import { noticeHash } from "../places";
import { answersQuery, INBOX_KEY, inboxQuery, noticesQuery } from "../queries";
import { formatStamp } from "../units";

const PAGE = 50;
const MOST = 500; // 서버가 한 번에 주는 만큼(app/api/admin_routes.py)
const REVIEWS_AT_FIRST = 8;
const KINDS: Record<InboxItem["kind"], string> = { deadline: "마감", benefit: "금액", eligibility: "대상", summary: "요약", other: "기타" };

/** 학생이 보낸 의견이 본문이고, 다시 볼 답과 공지는 옆이다. */
export function InboxTab({ refreshMs }: { refreshMs: number }) {
  return (
    <Split
      main={<Feedback refreshMs={refreshMs} />}
      side={
        <>
          <StaleAnswers refreshMs={refreshMs} />
          <DoubtfulNotices refreshMs={refreshMs} />
          <ComparedDays refreshMs={refreshMs} />
        </>
      }
    />
  );
}

/** 의견과 틀린 내용. 처리한 것은 탭을 옮길 때까지 제자리에 남는다. */
function Feedback({ refreshMs }: { refreshMs: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [state, setState] = useState<InboxState>("new");
  const [limit, setLimit] = useState(PAGE);
  const [moved, setMoved] = useState<Record<number, InboxItem>>({});
  const box = useQuery({ ...inboxQuery(state, limit, refreshMs), placeholderData: keepPreviousData });
  const counts = box.data?.counts;

  const mark = useMutation({
    mutationFn: ({ item, checked }: { item: InboxItem; checked: boolean }) => adminApi.setChecked(item.id, checked),
    onSuccess: ({ checked_at }, { item }) => {
      setMoved((prev) => ({ ...prev, [item.id]: { ...item, checked_at } }));
      return qc.invalidateQueries({ queryKey: INBOX_KEY });
    },
    onError: () => toast("저장하지 못했어요", { failed: true }),
  });
  const choose = (next: InboxState) => {
    setState(next);
    setLimit(PAGE);
    setMoved({});
  };
  const items = [...(box.data?.items ?? []).filter(({ id }) => !moved[id]), ...Object.values(moved)].sort((a, b) => b.id - a.id);

  const tabs = [
    { id: "new", label: `새 의견 ${counts?.new ?? "—"}` },
    { id: "checked", label: `처리함 ${counts?.checked ?? "—"}` },
  ] as const;

  return (
    <section aria-label="의견">
      <TextTabs tabs={tabs} value={state} onChange={choose} label="의견 고르기" />
      {box.isError && !box.data && <LoadFailed />}
      <ul inert={box.isPlaceholderData} className={`${styles.feedback} ${box.isPlaceholderData ? styles.stale : ""}`}>
        {items.map((item) => (
          <FeedbackRow
            key={item.id}
            item={item}
            isSaving={mark.isPending && mark.variables.item.id === item.id}
            onCheck={(checked) => mark.mutate({ item, checked })}
          />
        ))}
      </ul>
      {box.data && !box.isPlaceholderData && items.length === 0 && <Empty>없음</Empty>}
      {(counts?.[state] ?? 0) > limit && limit < MOST && (
        <button type="button" onClick={() => setLimit(limit + PAGE)} className={styles.showAll}>
          더 보기
        </button>
      )}
    </section>
  );
}

function FeedbackRow({ item, isSaving, onCheck }: { item: InboxItem; isSaving: boolean; onCheck: (checked: boolean) => void }) {
  const about = item.notice_id ? ["틀린 내용", KINDS[item.kind]] : ["의견"];
  return (
    <li className={item.checked_at ? styles.quiet : undefined}>
      <div>
        {item.detail && <p>{item.detail}</p>}
        {item.notice_id &&
          (item.title ? (
            <a href={noticeHash(item.notice_id)} className={styles.link}>
              {item.title}
            </a>
          ) : (
            <p className={styles.dim}>지워진 공지 ({item.notice_id})</p>
          ))}
        <div className={styles.meta}>
          <MetaLine parts={[...about, formatStamp(Date.parse(item.created_at) / 1000)]} />
        </div>
      </div>
      <button type="button" disabled={isSaving} onClick={() => onCheck(!item.checked_at)} className={styles.button}>
        {item.checked_at ? "되돌리기" : "처리"}
      </button>
    </li>
  );
}

/** 다시 볼 것 한 묶음. 읽는 중에도 읽지 못했어도 제목은 같은 자리에 있다. */
function Reviews<T>({ title, query, row }: { title: string; query: { data?: { items: T[] }; isError: boolean }; row: (item: T) => ReactNode }) {
  const [all, setAll] = useState(false);
  const items = query.data?.items;
  return (
    <Panel title={title} count={items?.length} size="full">
      {!items && (query.isError ? <LoadFailed /> : <Empty>—</Empty>)}
      {items?.length === 0 && <Empty>없음</Empty>}
      <ul className={styles.reviews}>{items?.slice(0, all ? undefined : REVIEWS_AT_FIRST).map(row)}</ul>
      <ShowAll total={items?.length ?? 0} most={REVIEWS_AT_FIRST} open={all} onToggle={setAll} />
    </Panel>
  );
}

/** 읽은 값이 이상해 원문과 견줘 볼 열린 공지. */
function DoubtfulNotices({ refreshMs }: { refreshMs: number }) {
  return (
    <Reviews
      title="다시 볼 공지"
      query={useQuery(noticesQuery(refreshMs))}
      row={(item) => (
        <li key={item.id}>
          <a href={noticeHash(item.id)} className={styles.link}>
            {item.title}
          </a>
          {item.reasons.map((reason) => (
            <p key={reason}>{reason}</p>
          ))}
          <div className={styles.meta}>
            <MetaLine parts={[item.department, formatDotDate(item.posted_at)]} />
          </div>
        </li>
      )}
    />
  );
}

/** 새 학기 공고가 올라와 다시 봐야 하는 답. 수는 운영 달력에만 센다. */
function StaleAnswers({ refreshMs }: { refreshMs: number }) {
  return (
    <Reviews
      title="다시 볼 답"
      query={useQuery(answersQuery(refreshMs))}
      row={(item) => {
        const oldUrl = item.old?.url?.trim() ?? "";
        const posted = item.newer?.posted_at?.trim() ? formatDotDate(item.newer.posted_at) : "";
        return (
          <li key={item.id}>
            <a href={questionHref(item.id)} className={styles.link}>
              {item.question}
            </a>
            {item.newer?.notice_id && (
              <p>
                새 공고{" "}
                <a href={`/notice/?id=${encodeURIComponent(item.newer.notice_id)}`} className={styles.dimLink}>
                  {item.newer.title || item.newer.notice_id}
                </a>
              </p>
            )}
            {item.old?.title && (
              <p>
                옛 근거{" "}
                {isHttpUrl(oldUrl) ? (
                  <a href={oldUrl} target="_blank" rel="noopener noreferrer" className={styles.dimLink}>
                    {item.old.title}
                  </a>
                ) : (
                  item.old.title
                )}
              </p>
            )}
            <div className={styles.meta}>
              <MetaLine parts={[item.category?.trim(), posted]} />
            </div>
          </li>
        );
      }}
    />
  );
}
