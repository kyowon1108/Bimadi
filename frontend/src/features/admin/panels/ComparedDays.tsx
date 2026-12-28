"use client";

import { useQuery } from "@tanstack/react-query";
import { formatShortDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import type { ComparedDay } from "../adminApi";
import styles from "../admin.module.css";
import { deadlineIdsQuery } from "../queries";
import { Panel } from "./Panel";

const DAYS = 7;
const FATES: Record<string, string> = { renamed: "이름 바뀜", moved: "때 바뀜", split: "나뉨", merged: "합쳐짐", kept: "빠짐", gone: "사라짐" };

const reread = (day: ComparedDay) => {
  if (!day.handed_down) return "첫날";
  const parts = Object.entries(day.handed_down).map(([how, n]) => `${FATES[how] ?? how} ${n}`);
  return parts.length > 0 ? parts.join(", ") : "다시 읽힌 것 없음";
};

/** 마감을 번호로 찾으면 무엇이 달라지는지. 번호로 찾기를 켜면 견줄 것이 없어 사라진다. */
export function ComparedDays({ refreshMs }: { refreshMs: number }) {
  const { data } = useQuery(deadlineIdsQuery(refreshMs));
  if (!data || data.is_switched_on || data.days.length === 0) return null;
  const [today] = data.days;
  return (
    <Panel title="마감 번호 견주기" count={today.different} size="full">
      <ul className={styles.reviews}>
        {today.reasons.map(({ why, count, notices }) => (
          <li key={why}>
            <p>
              {why} {count}
            </p>
            <div className={styles.meta}>
              {notices.map((id) => (
                <a key={id} href={`/notice/?id=${encodeURIComponent(id)}`} className={styles.dimLink}>
                  {id}{" "}
                </a>
              ))}
            </div>
          </li>
        ))}
        {data.days.slice(0, DAYS).map((day) => (
          <li key={day.day}>
            <p>
              {formatShortDate(day.day)} 등록 {day.registered}, 다름 {day.different}, 까닭 모름 {day.unknown}
            </p>
            <div className={styles.meta}>
              <MetaLine parts={[`번호 없음 ${day.without_number}`, `알림 ${day.told}, 달라질 것 ${day.told_differently}`, reread(day)]} />
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
