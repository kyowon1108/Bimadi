"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { useState } from "react";
import { KlasPreview } from "@/features/guide/KlasPreview";
import { KlasSheet } from "@/features/guide/KlasSheet";
import type { KlasMenu } from "./klasMenus";

/** KLAS에서 누를 곳을 보여 주는 그림(높이 240px까지, 누르면 확대)과 KLAS로 가는 단추. */
export function KlasMenuShots({ menus }: { menus: KlasMenu[] }) {
  const [openedKlasId, setOpenedKlasId] = useState<string | null>(null);
  if (menus.length === 0) return null;
  return (
    <div className="flex flex-col items-start gap-3 pt-1">
      <ul className="flex w-full flex-wrap gap-3">
        {menus.map((menu) => (
          <li key={menu.id} className="w-full max-w-[360px] md:max-w-[320px]">
            <KlasPreview menu={menu} onOpen={setOpenedKlasId} />
          </li>
        ))}
      </ul>
      <a
        href="https://klas.kw.ac.kr/"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="KLAS 열기 (새 창)"
        className="pressable inline-flex min-h-11 items-center gap-1.5 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-4 text-[15px] font-semibold text-fg-neutral transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed"
      >
        KLAS 열기
        <ArrowSquareOut size={16} weight="bold" aria-hidden />
      </a>
      <KlasSheet klasId={openedKlasId} onClose={() => setOpenedKlasId(null)} />
    </div>
  );
}
