/** 정사각형 로고 하나를 모든 자리에 쓴다. 원본은 public/brand/mark.webp. */
export function Logo({ size = 32, named = false, className = "" }: { size?: number; named?: boolean; className?: string }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-2 ${className}`}>
      <img src="/brand/mark.webp" width={size} height={size} alt={named ? "" : "비마디"} className="max-w-none" />
      {named ? (
        <span className="whitespace-nowrap text-[20px] font-bold leading-[28px] tracking-[-0.03em] text-fg-neutral">비마디</span>
      ) : null}
    </span>
  );
}
