"use client";

import { useId } from "react";
import { ListRow } from "@/shared/ui/List";
import { Switch } from "@/shared/ui/Switch";
import { HomeScreenGuide } from "./HomeScreenGuide";
import type { Reminder } from "./useReminder";

const DESCRIPTION: Record<Reminder["support"], string> = {
  ready: "일정 3일 전, 하루 전",
  "home-screen": "일정 3일 전, 하루 전",
  "in-app": "일정 3일 전, 하루 전",
  blocked: "브라우저 설정에서 비마디의 알림을 허용해 주세요",
  none: "이 브라우저에서는 받을 수 없어요",
};

/** 마감 알림 한 줄. 마이와 찜이 같은 줄을 쓴다. */
export function ReminderRow({ reminder }: { reminder: Reminder }) {
  const id = useId();
  const usable = reminder.support !== "blocked" && reminder.support !== "none";
  const showSwitch = !reminder.ready || usable;
  return (
    <>
      <ListRow
        title="마감 알림"
        titleId={id}
        description={
          reminder.ready ? (
            DESCRIPTION[reminder.support]
          ) : (
            <span aria-hidden className="invisible">
              {"\u00A0"}
            </span>
          )
        }
        trailing={
          showSwitch ? (
            <Switch
              labelledBy={id}
              on={reminder.ready ? reminder.on : false}
              busy={reminder.busy}
              disabled={!reminder.ready}
              onChange={reminder.toggle}
            />
          ) : undefined
        }
      />
      <HomeScreenGuide open={reminder.guide} onClose={reminder.closeGuide} />
    </>
  );
}
