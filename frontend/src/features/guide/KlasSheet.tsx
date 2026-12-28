"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { klasMenuById } from "@/features/questions/klasMenus";
import { BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { Sheet } from "@/shared/ui/Sheet";
import { formatKlasPath } from "./klasPath";

/** KLAS 메뉴 위치 그림을 시트로 크게 보여 준다. */
export function KlasSheet({
  klasId,
  onClose,
}: {
  klasId: string | null;
  onClose: () => void;
}) {
  const menu = klasId ? klasMenuById(klasId) : null;
  const path = menu ? formatKlasPath(menu.path, true) : "";

  return (
    <Sheet
      open={Boolean(menu)}
      onClose={onClose}
      title="KLAS 화면"
      footer={
        menu ? (
          <a
            href="https://klas.kw.ac.kr/"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="KLAS 열기 (새 창)"
            className={`${BUTTON_SECONDARY} pressable w-full`}
          >
            <span>KLAS 열기</span>
            <ArrowSquareOut size={16} weight="bold" aria-hidden />
          </a>
        ) : undefined
      }
    >
      {menu && (
        <figure className="flex flex-col gap-3">
          {path && (
            <figcaption className="break-keep text-[13px] font-medium leading-[1.45] text-fg-neutral-muted [overflow-wrap:anywhere]">
              {path}
            </figcaption>
          )}
          <img
            src={`/klas/${menu.id}.webp`}
            width={772}
            height={menu.height}
            alt={path ? `KLAS 메뉴 위치: ${path}` : "KLAS 메뉴 위치"}
            className="h-auto w-full rounded-[8px] border border-stroke-neutral-weak"
          />
        </figure>
      )}
    </Sheet>
  );
}
