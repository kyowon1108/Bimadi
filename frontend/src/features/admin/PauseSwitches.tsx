"use client";

import { type UseQueryResult, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Sheet } from "@/shared/ui/Sheet";
import { useToast } from "@/shared/ui/Toast";
import { adminApi, type PauseSwitch, type Pauses } from "./adminApi";
import styles from "./admin.module.css";
import { DataTable } from "./panels/DataTable";
import { Empty, LoadFailed, Panel } from "./panels/Panel";
import { offParts, PAUSES } from "./pauseText";
import { ADMIN_KEY, pausesQuery } from "./queries";
import { formatIso } from "./units";

/** 알림, 유료 AI, 수집을 하나씩 중지하고 재개한다. */
export function PauseSwitches({ pauses }: { pauses: UseQueryResult<Pauses> }) {
  return (
    <Panel title="운영" size="full">
      {!pauses.data && (pauses.isError ? <LoadFailed /> : <Empty>—</Empty>)}
      <ul className={styles.switches}>{pauses.data?.items.map((item) => <SwitchRow key={item.id} item={item} />)}</ul>
    </Panel>
  );
}

const verbOf = (paused: boolean): string => (paused ? "중지" : "재개");

function SwitchRow({ item }: { item: PauseSwitch }) {
  const qc = useQueryClient();
  const toast = useToast();
  // 창을 열 때 바란 상태. 창이 열린 사이 목록이 새로 와도 단추의 뜻이 거꾸로 바뀌지 않는다
  const [wanted, setWanted] = useState<boolean | null>(null);
  const { name, stops } = PAUSES[item.id];
  const verb = verbOf(!item.paused);
  const finish = async (paused: boolean) => {
    setWanted(null);
    // 오늘 정할 것과 공지 화면의 남은 횟수도 함께 바뀐다
    await qc.invalidateQueries({ queryKey: ADMIN_KEY });
    toast(`${name} ${verbOf(paused)}했어요`);
  };
  /** 답만 끊기고 서버에는 적혔을 수 있다. 다시 읽어 바란 대로면 끝난 것이다 */
  const lookAgain = async (paused: boolean) => {
    const now = await qc.fetchQuery({ ...pausesQuery(0), staleTime: 0 }).catch(() => null);
    if (now?.items.find(({ id }) => id === item.id)?.paused === paused) await finish(paused);
  };
  const press = useMutation({
    mutationFn: (paused: boolean) => adminApi.setPaused(item.id, paused),
    onSuccess: ({ paused }) => finish(paused),
    onError: (_, paused) => {
      toast("처리하지 못했어요", { failed: true });
      void lookAgain(paused);
    },
  });
  const state = item.off ? "설정 꺼짐" : item.paused ? "중지" : "정상";
  return (
    <li>
      <div>
        <b>{name}</b> <span className={item.paused && !item.off ? styles.critical : styles.dim}>{state}</span>
        <div className={styles.meta}>
          <MetaLine parts={[item.paused && !item.off && formatIso(item.at), item.paused && !item.off && item.by, !item.off && offParts(item)]} />
        </div>
      </div>
      {!item.off && (
        <button type="button" aria-label={`${name} ${verb}`} disabled={press.isPending} onClick={() => setWanted(!item.paused)} className={styles.button}>
          {verb}
        </button>
      )}
      <Sheet
        open={wanted !== null}
        onClose={() => setWanted(null)}
        title={`${name} ${verbOf(wanted ?? !item.paused)}`}
        footer={
          <button type="button" disabled={press.isPending} onClick={() => wanted !== null && press.mutate(wanted)} className={`${BUTTON_PRIMARY} w-full`}>
            {verbOf(wanted ?? !item.paused)}
          </button>
        }
      >
        <p className="text-[15px]">{stops}</p>
      </Sheet>
    </li>
  );
}

export function PauseLog({ log }: Pick<Pauses, "log">) {
  return (
    <DataTable
      label="중지 이력"
      rows={log}
      rowKey={(press) => `${press.id}${press.at}${press.paused}`}
      most={10}
      columns={[
        { id: "name", title: "기능", left: true, cell: (press) => PAUSES[press.id].name },
        { id: "state", title: "상태", left: true, lead: true, cell: (press) => <span className={press.paused ? styles.critical : styles.dim}>{press.paused ? "중지" : "재개"}</span> },
        { id: "at", title: "때", cell: (press) => formatIso(press.at) },
        { id: "by", title: "누른 곳", cell: (press) => press.by },
      ]}
    />
  );
}
