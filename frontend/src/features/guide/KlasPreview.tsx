"use client";

import type { KlasMenu } from "@/features/questions/klasMenus";
import { formatKlasPath } from "./klasPath";

/** KLAS 메뉴 위치 미리보기. 경로를 그림 위에 적고 높이를 240px로 묶으며, 누르면 시트로 크게 연다. */
export function KlasPreview({
  menu,
  onOpen,
}: {
  menu: KlasMenu;
  onOpen: (id: string) => void;
}) {
  const path = formatKlasPath(menu.path, true);

  return (
    <button
      type="button"
      onClick={() => onOpen(menu.id)}
      aria-haspopup="dialog"
      aria-label={path ? `${path} 화면 크게 보기` : "KLAS 화면 크게 보기"}
      className="pressable group/klas block w-full max-w-[360px] cursor-pointer rounded-[8px] text-left focus-visible:outline-offset-2"
    >
      <figure className="flex flex-col gap-2">
        {path && (
          <figcaption
            aria-hidden
            className="break-keep text-[13px] leading-[1.45] text-fg-neutral-muted [overflow-wrap:anywhere]"
          >
            {path}
          </figcaption>
        )}
        <img
          src={`/klas/${menu.id}.webp`}
          width={772}
          height={menu.height}
          loading="lazy"
          alt={path ? `KLAS 메뉴에서 누를 곳: ${path}` : "KLAS 메뉴에서 누를 곳"}
          className="h-auto max-h-[240px] w-auto max-w-full rounded-[8px] border border-stroke-neutral-weak object-contain transition-opacity duration-150 group-hover/klas:opacity-90"
        />
      </figure>
    </button>
  );
}
