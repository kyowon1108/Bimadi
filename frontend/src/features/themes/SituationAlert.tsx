"use client";

import { Bell } from "@phosphor-icons/react";
import { useState } from "react";
import type { GuideSituation } from "@/features/guide/types";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { pushFailureText } from "@/features/reminders/pushFailure";
import { useReminder } from "@/features/reminders/useReminder";
import { TaskLink } from "@/features/term/TaskLink";
import { findTask, useMarkStep, useTerm } from "@/features/term/useTerm";
import { todayInSeoul } from "@/shared/lib/format";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { useToast } from "@/shared/ui/Toast";

/** 신청이 끝나고 결과나 다음 공지만 기다리는 상황의 알림 단추. 켜면 내 할 일에 들어간다. */
export function SituationAlert({
  apply,
}: {
  apply: NonNullable<GuideSituation["apply"]>;
}) {
  const { data, refetch } = useTerm();
  const { mark, pending } = useMarkStep();
  const reminder = useReminder();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  if (!data) return <div aria-hidden className="min-h-12" />;

  const key = `${apply.key}:${data.term.id}`;
  const task = findTask(data, key);

  if (task?.is_mine) {
    return <TaskLink task={task} className="bg-layer-fill px-3" />;
  }

  const turnOn = async () => {
    if (busy || pending) return;
    setBusy(true);
    try {
      const result = await reminder.ensureOn();
      if (result !== "on") {
        const msg = pushFailureText(result);
        if (msg) toast(msg, { failed: true });
        return;
      }
      const term =
        todayInSeoul() > data.term.ends_on ? (await refetch()).data?.term : data.term;
      if (!term) return;
      const nowKey = `${apply.key}:${term.id}`;
      await mark(task?.key === nowKey ? task : { key: nowKey, steps: [] }, apply.step, true, {
        said: { done: `${apply.told} 알림을 켰어요.`, undone: `${apply.told} 알림을 껐어요.` },
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        disabled={busy || pending}
        onClick={() => void turnOn()}
        className={`${BUTTON_PRIMARY} pressable w-full`}
      >
        <Bell size={18} weight="bold" aria-hidden className="shrink-0" />
        <span>{`${apply.told} 알림 받기`}</span>
      </button>
      <HomeScreenGuide open={reminder.guide} onClose={reminder.closeGuide} />
    </>
  );
}
