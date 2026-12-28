import { CaretRight } from "@phosphor-icons/react/dist/ssr";
import Link from "next/link";
import type { ReactNode } from "react";
import { SectionHead } from "./SectionHead";

/** 상자 없이 1px 선과 여백으로만 나누는 묶음 목록. */
export function ListSection({
  title,
  count,
  href,
  footer,
  children,
}: {
  title?: string;
  /** 제목 옆에 옅게 붙는 수 */
  count?: number;
  /** 더 볼 화면이 있으면 제목 자체가 링크가 된다 */
  href?: string;
  /** 묶음 아래 한 줄 설명. 꼭 필요할 때만 쓴다. */
  footer?: ReactNode;
  /** 이전 호출부와의 호환을 위해 남겨 둔 옵션. 모든 목록은 상자 없이 평평하게 그린다. */
  plain?: boolean | "md";
  children: ReactNode;
}) {
  return (
    <section aria-label={title}>
      {title && <SectionHead title={title} count={count} href={href} />}
      <div className="divide-y divide-stroke-neutral-muted">{children}</div>
      {footer && <p className="pt-2 text-[13px] leading-[1.5] text-fg-neutral-muted">{footer}</p>}
    </section>
  );
}

const ROW_PRESSABLE = "flex min-h-[52px] items-center justify-between gap-3 py-3.5 text-start";
const ROW_STATIC =
  "flex min-h-[52px] flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3.5 text-start";

/**
 * 목록의 한 줄. 왼쪽 이름, 오른쪽 현재 값.
 * href나 onClick이 있으면 줄 전체를 누를 수 있고 > 표시가 붙는다.
 */
export function ListRow({
  prefix,
  title,
  titleId,
  description,
  value,
  trailing,
  below,
  href,
  external,
  disabled,
  onClick,
}: {
  /** 줄 앞의 아이콘이나 작은 그림 */
  prefix?: ReactNode;
  title: ReactNode;
  titleId?: string;
  description?: ReactNode;
  value?: ReactNode;
  /** 스위치, 세그먼트처럼 직접 누르는 것 */
  trailing?: ReactNode;
  /** 이름 아래 한 줄을 다 쓰는 조절 버튼 */
  below?: ReactNode;
  href?: string;
  external?: boolean;
  disabled?: boolean;
  onClick?: () => void;
}) {
  const pressable = Boolean(href || onClick);
  const body = (
    <>
      {prefix}
      <span className="min-w-0 flex-1">
        <span
          id={titleId}
          className="block break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]"
        >
          {title}
        </span>
        {description && (
          <span className="mt-1 block break-keep text-[13px] leading-[1.45] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere]">
            {description}
          </span>
        )}
      </span>
      {(value !== undefined || pressable) && (
        <span className="flex max-w-[60%] shrink-0 items-center gap-1 text-[15px] leading-[1.4] text-fg-neutral-subtle tnum">
          {value !== undefined && <span className="truncate">{value}</span>}
          {pressable && (
            <CaretRight
              size={16}
              weight="bold"
              aria-hidden
              className="shrink-0 translate-x-px text-fg-neutral-subtle rtl:-scale-x-100"
            />
          )}
        </span>
      )}
      {trailing}
    </>
  );
  const pressed = `${ROW_PRESSABLE} -mx-3 w-[calc(100%+24px)] rounded-[8px] px-3 transition-colors duration-150 ease-out focus-visible:-outline-offset-2 hover:bg-layer-fill active:bg-layer-fill-pressed motion-reduce:transition-none disabled:pointer-events-none disabled:opacity-50`;
  if (href && external)
    return (
      <div>
        <a href={href} target="_blank" rel="noopener noreferrer" className={pressed}>
          {body}
        </a>
      </div>
    );
  if (href)
    return (
      <div>
        <Link href={href} onClick={onClick} className={pressed}>
          {body}
        </Link>
      </div>
    );
  if (onClick)
    return (
      <div>
        <button type="button" disabled={disabled} onClick={onClick} className={pressed}>
          {body}
        </button>
      </div>
    );
  return (
    <div className={below ? "pb-3.5" : undefined}>
      <div className={ROW_STATIC}>{body}</div>
      {below}
    </div>
  );
}
