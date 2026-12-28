import { NoticeThumb } from "@/features/notices/NoticeCover";
import { mascot, type Still } from "@/features/notices/sources";
import { upcomingMascots } from "@/features/notices/upcoming";
import type { TermTask } from "@/shared/api/types";

/** 같은 일은 늘 같은 그림이다. */
function stillOf(task: TermTask): Still | null {
  if (task.mascot) return mascot(task.mascot);
  return task.coming ? (upcomingMascots([task.coming]).get(task.coming.id) ?? null) : null;
}

/** 일의 그림. 가이드의 상황과 예정 공지는 마스코트, 찜한 공지는 그 공지의 표지다. */
export function TaskArt({ task, className }: { task: TermTask; className: string }) {
  if (task.kind === "notice" && task.notice) {
    return <NoticeThumb notice={task.notice} className={`!rounded-[8px] ${className}`} />;
  }
  const still = stillOf(task);
  return (
    <span
      className={`cover relative block shrink-0 overflow-hidden rounded-[8px] ${className}`}
      style={{ backgroundColor: still?.backdrop }}
    >
      {still && (
        <img
          src={still.src}
          alt=""
          decoding="async"
          className="cover-poster absolute inset-0 h-full w-full select-none object-cover object-[50%_62%]"
        />
      )}
    </span>
  );
}
