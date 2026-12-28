"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "@/shared/api/client";
import { dropIfNotMine } from "./pushDevice";
import { REMINDER_KEY } from "./useReminder";

/** 어느 화면으로 들어오든, 쓰는 사람이 바뀌면 이 기기의 알림이 그 사람의 것인지 확인한다. */
export function DeviceKeeper() {
  const qc = useQueryClient();
  const { data: me } = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const known = me !== undefined;
  const who = me?.student?.id ?? "";

  useEffect(() => {
    if (!known) return;
    dropIfNotMine()
      .then((dropped) => {
        if (dropped) {
          void qc.invalidateQueries({ queryKey: REMINDER_KEY });
          void qc.invalidateQueries({ queryKey: ["upcoming-watches"] });
        }
      })
      .catch(() => {});
  }, [known, qc, who]);

  return null;
}
