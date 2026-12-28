import type { TermTask } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { TaskLink } from "./TaskLink";

/** 홈에 보이는 할 일의 수. 나머지는 일정에 있다. */
export const HOME_TASKS = 2;

/** 할 일이 있을 법할 때 비워 두는 자리. 한 줄 높이라 받은 뒤에 아래가 밀리지 않는다. */
export function HomeTasksSkeleton({ className }: { className: string }) {
  return (
    <section aria-hidden className={className}>
      <SectionHead id="todo-loading" title="할 일" />
      <SkeletonGroup className="flex items-center gap-3 py-3.5">
        <Skeleton className="h-14 w-14 shrink-0 !rounded-[6px]" />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <Skeleton className={`h-4 ${SKELETON_W.short}`} />
          <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
        </div>
      </SkeletonGroup>
    </section>
  );
}

/** 홈 맨 위의 내 할 일. 없으면 자리도 없다. */
export function HomeTasks({ tasks, className }: { tasks: TermTask[]; className: string }) {
  if (tasks.length === 0) return null;
  return (
    <section aria-labelledby="todo" className={className}>
      <SectionHead id="todo" title="할 일" href="/schedule/" count={tasks.length} />
      <ul className="lg:grid lg:grid-cols-2 lg:gap-x-12">
        {tasks.slice(0, HOME_TASKS).map((task) => (
          <li key={task.key} className="border-t border-stroke-neutral-muted first:border-t-0 lg:border-t-0">
            <TaskLink task={task} />
          </li>
        ))}
      </ul>
    </section>
  );
}
