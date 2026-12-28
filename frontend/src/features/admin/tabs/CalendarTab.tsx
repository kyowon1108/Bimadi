"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Checkbox } from "@/shared/ui/Checkbox";
import { useToast } from "@/shared/ui/Toast";
import { adminApi, type UpkeepItem } from "../adminApi";
import styles from "../admin.module.css";
import { Empty, LoadFailed, Panel } from "../panels/Panel";
import { UPKEEP_KEY, upkeepQuery } from "../queries";
import { groupUpkeep, isOpen, UPKEEP_KINDS, upkeepDate } from "../upkeepText";

/** 여기서 누른 것. 전에 끝나 있었는지를 기억해 누른 줄이 손가락 밑에서 옮겨 가지 않게 한다 */
type Pressed = Record<string, { /** 저장이 끝나면 지운다. 그 뒤에는 서버의 값을 보인다 */ done?: boolean; before: boolean }>;

const GROUPS = [
  { id: "now", title: "지금 볼 것" },
  { id: "week", title: "이번 주" },
  { id: "later", title: "그 뒤" },
] as const;

/** 철마다 할 일과 기한. 끝낸 것은 다음에 열 때 묶음의 맨 뒤로 간다. */
export function CalendarTab({ refreshMs }: { refreshMs: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const upkeep = useQuery(upkeepQuery(refreshMs));
  const [pressed, setPressed] = useState<Pressed>({});
  const mark = useMutation({
    scope: { id: "upkeep" }, // 누른 차례대로 하나씩 저장한다
    mutationFn: ({ item, done }: { item: UpkeepItem; done: boolean }) => adminApi.setUpkeepDone(item.id, done),
    onSuccess: async (_, { item, done }) => {
      await qc.invalidateQueries({ queryKey: UPKEEP_KEY });
      setPressed((prev) => (prev[item.id]?.done === done ? { ...prev, [item.id]: { before: prev[item.id].before } } : prev));
    },
    onError: (_, { item }) => {
      setPressed(({ [item.id]: _undone, ...rest }) => rest);
      toast("저장하지 못했어요", { failed: true });
    },
  });
  const press = (item: UpkeepItem, done: boolean) => {
    setPressed((prev) => ({ ...prev, [item.id]: { done, before: prev[item.id]?.before ?? Boolean(item.done_at) } }));
    mark.mutate({ item, done });
  };
  const wasDone = (item: UpkeepItem) => pressed[item.id]?.before ?? Boolean(item.done_at);

  const { data } = upkeep;
  const groups = data && groupUpkeep(data);
  return (
    <div className={`${styles.full} ${styles.read}`}>
      {data?.deploy_blocked && (
        <section aria-label="배포" className={styles.blocked}>
          <h2>오늘 배포 금지</h2>
          <p>{data.deploy_blocked}</p>
        </section>
      )}
      {GROUPS.map(({ id, title }) => {
        const items = groups?.[id] ?? [];
        const sorted = [...items].sort((a, b) => Number(wasDone(a)) - Number(wasDone(b)));
        return (
          <Panel key={id} title={title} count={groups ? items.filter(isOpen).length : undefined} size="full">
            {data && items.length === 0 && <Empty>없음</Empty>}
            {!data && (upkeep.isError ? <LoadFailed /> : <Empty>—</Empty>)}
            <ul className={styles.upkeep}>
              {sorted.map((item) => (
                <UpkeepRow
                  key={`${item.kind}-${item.id}`}
                  item={item}
                  today={data?.today ?? ""}
                  done={pressed[item.id]?.done ?? Boolean(item.done_at)}
                  onDone={(done) => press(item, done)}
                />
              ))}
            </ul>
          </Panel>
        );
      })}
    </div>
  );
}

function UpkeepRow({ item, today, done, onDone }: { item: UpkeepItem; today: string; done: boolean; onDone: (done: boolean) => void }) {
  const title = item.title.replace(/`([^`]+)`/g, "‘$1’");
  return (
    <li className={done ? styles.quiet : undefined}>
      <span>{upkeepDate(item, today)}</span>
      <span>{UPKEEP_KINDS[item.kind]}</span>
      {item.url ? <a href={item.url}>{title}</a> : <b>{title}</b>}
      {item.kind === "task" && <Checkbox checked={done} onChange={onDone} label={<span className="sr-only">{title} 완료</span>} />}
    </li>
  );
}
