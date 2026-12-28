import { MagnifyingGlass } from "@phosphor-icons/react/dist/ssr";

/** 화면이 켜지기 전의 검색칸 모양. 진짜 칸을 두면 일찍 친 글자가 켜지는 순간 사라진다. */
export function StaticSearchBox({ placeholder }: { placeholder: string }) {
  return (
    <div aria-hidden className="relative w-full">
      <MagnifyingGlass
        size={20}
        className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-fg-neutral-subtle"
      />
      <div className="field flex h-[52px] w-full items-center rounded-[8px] pl-11 pr-4 text-[16px] text-fg-neutral-subtle">
        {placeholder}
      </div>
    </div>
  );
}
