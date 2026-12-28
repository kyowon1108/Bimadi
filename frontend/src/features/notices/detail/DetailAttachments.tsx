"use client";

import { DownloadSimple } from "@phosphor-icons/react";
import { useState } from "react";
import type { NoticeAttachmentItem } from "@/shared/api/types";
import { FileIcon } from "@/shared/ui/FileIcon";
import { factsCardSurface } from "../NoticeFacts";
import { cleanAttachmentTitle, PRESS_MOTION } from "./detailHelpers";

/** 상세 첨부파일 목록. 형식과 상관없이 누르면 바로 받는다. */
export function NoticeAttachmentsSection({
  attachments,
  inDrawer,
}: {
  attachments: NoticeAttachmentItem[];
  inDrawer: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const canCollapse = attachments.length >= 4;
  const shown = canCollapse && !expanded ? attachments.slice(0, 3) : attachments;
  const hiddenCount = attachments.length - 3;

  return (
    <section aria-label="첨부" className={factsCardSurface(inDrawer)}>
      <h3 className="mb-2 text-[14px] font-bold leading-[20px] text-fg-neutral">첨부</h3>
      <ul
        className={`divide-y divide-stroke-neutral-muted ${canCollapse && !expanded ? "" : "-mb-2"}`}
      >
        {shown.map((att) => (
          <li key={att.id}>
            <a
              href={att.open_url}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`${att.filename} 내려받기${att.needs_look ? ", 첨부 파일 확인" : ""}`}
              className={`-mx-2 flex min-h-[56px] items-center gap-3 rounded-[8px] px-2 py-2 hover:bg-layer-default ${PRESS_MOTION}`}
            >
              <FileIcon ext={att.file_ext} filename={att.filename} size={32} />
              <span aria-hidden className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-medium leading-[20px] text-fg-neutral">
                  {cleanAttachmentTitle(att.filename)}
                </span>
                {att.needs_look && (
                  <span className="block text-[12px] leading-[18px] text-fg-neutral-muted">
                    첨부 파일 확인
                  </span>
                )}
              </span>
              <DownloadSimple size={18} aria-hidden className="shrink-0 text-fg-neutral-muted" />
            </a>
          </li>
        ))}
      </ul>
      {canCollapse && !expanded && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          className={`mt-2 flex min-h-11 w-full items-center justify-center rounded-[8px] border border-[var(--edge-card-hover)] bg-layer-default px-3 text-[13px] font-bold text-fg-neutral hover:bg-layer-fill-pressed ${PRESS_MOTION}`}
        >
          {hiddenCount}개 더 보기
        </button>
      )}
    </section>
  );
}
