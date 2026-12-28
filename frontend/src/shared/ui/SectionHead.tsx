import { CaretRight } from "@phosphor-icons/react/dist/ssr";
import Link from "next/link";

const TITLE = "text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral";

/** 칸의 제목 한 줄. 더 볼 것이 있으면 제목을 눌러 연다. 단추를 멀리 떼어 놓지 않는다. */
export function SectionHead({
  id,
  title,
  href,
  count,
}: {
  id?: string;
  title: string;
  href?: string;
  /** 제목 옆에 옅게 붙는 수 */
  count?: number;
}) {
  const number = count ? <span className="ml-1.5 font-medium text-fg-neutral-subtle tnum">{count}</span> : null;
  return (
    <h2 id={id} className={`flex min-h-11 items-center ${TITLE}`}>
      {href ? (
        <Link href={href} className="group/head inline-flex min-h-11 items-center">
          {title}
          {number}
          <CaretRight
            size={18}
            weight="bold"
            aria-hidden
            className="ml-1 shrink-0 text-fg-neutral-subtle transition-transform duration-150 group-hover/head:translate-x-0.5 motion-reduce:transition-none"
          />
        </Link>
      ) : (
        <>
          {title}
          {number}
        </>
      )}
    </h2>
  );
}
