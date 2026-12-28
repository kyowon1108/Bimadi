import Link from "next/link";
import type { TermTask } from "@/shared/api/types";
import { TaskFace, taskHref } from "./TaskRow";

/** 할 일 화면 밖에서 그 일로 가는 줄. 모양은 할 일의 줄과 같다. */
export function TaskLink({ task, className = "" }: { task: TermTask; className?: string }) {
  return (
    <Link
      href={taskHref(task)}
      data-task={task.key}
      className={`group flex min-w-0 items-center gap-3 rounded-[8px] py-3.5 text-left ${className}`}
    >
      <TaskFace task={task} />
    </Link>
  );
}
