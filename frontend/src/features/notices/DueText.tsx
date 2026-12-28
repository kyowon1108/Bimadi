import type { NoticeSummary } from "@/shared/api/types";
import { noticeDue } from "./noticeFacts";

/** 남은 날. 학년을 고르지 않은 사람에게는 누구의 날인지(`1학년`) 옆에 붙인다. 오늘과 내일 끝나면 시각까지 쓴다. 화면에서 색을 쓰는 것은 사흘 안의 마감뿐이다. */
export function DueText({
  notice,
  whose = true,
  className = "",
}: {
  notice: NoticeSummary;
  /** 옆에 마감 이름을 따로 적는 자리에서는 끈다. */
  whose?: boolean;
  className?: string;
}) {
  const { text, urgent, closed } = noticeDue(notice);
  if (!text) return null;
  return (
    <span className={`font-bold tnum ${urgent ? "text-fg-critical" : ""} ${className}`}>
      <span className="whitespace-nowrap">{text}</span>
      {whose && !closed && notice.due_for && (
        <>
          {" "}
          <span className="whitespace-nowrap font-normal text-fg-neutral-muted">{notice.due_for}</span>
        </>
      )}
    </span>
  );
}
