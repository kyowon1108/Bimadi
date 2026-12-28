"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useId } from "react";
import { NoticeRow } from "@/features/notices/NoticeRow";
import type { NoticeSummary, QuestionRow } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { questionHref } from "../questionLinks";
import { FLAT_ROW } from "./styles";

/** 질문과 이어진 공지 줄 목록. NoticeRow(thumb)를 쓴다. */
export function LinkedNoticesSection({
  notices,
  onOpenNotice,
}: {
  notices: NoticeSummary[];
  onOpenNotice: (id: string) => void;
}) {
  const headingId = useId();
  if (notices.length === 0) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="관련 공지" />
      <div>
        {notices.map((notice) => (
          <NoticeRow key={notice.id} notice={notice} thumb onOpen={onOpenNotice} />
        ))}
      </div>
    </section>
  );
}

/** 함께 볼 관련 질문 목록. SectionHead와 줄로 놓는다. */
export function RelatedQuestionsSection({ items }: { items: QuestionRow[] }) {
  const headingId = useId();
  if (items.length === 0) return null;
  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="관련 질문" />
      <div className="divide-y divide-stroke-neutral-muted">
        {items.map((item) => (
          <div key={item.id}>
            <Link href={questionHref(item.id)} className={FLAT_ROW}>
              <span className="min-w-0 flex-1">
                <span className="block break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  {item.question}
                </span>
                {item.past && (
                  <span className="mt-1 block text-[13px] leading-[1.4] text-fg-neutral-muted">
                    지난 학기
                  </span>
                )}
              </span>
              <CaretRight
                size={16}
                weight="bold"
                aria-hidden
                className="shrink-0 translate-x-px text-fg-neutral-subtle transition-colors duration-150 group-hover/row:text-fg-neutral"
              />
            </Link>
          </div>
        ))}
      </div>
    </section>
  );
}
