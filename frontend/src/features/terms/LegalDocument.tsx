"use client";

import {
  CaretLeft,
  CaretRight,
  Clock,
  DoorOpen,
  EnvelopeSimple,
  FileText,
  Globe,
  GraduationCap,
  type Icon,
  IdentificationCard,
  PaperPlaneTilt,
  Prohibit,
  Target,
} from "@phosphor-icons/react";
import { type MouseEvent, type ReactNode, useEffect, useState } from "react";
import { PAGE, PAGE_READ, PAGE_X } from "@/shared/ui/page";
import type { Article, Highlight, HighlightIcon, TableBlock } from "./document";

const HIGHLIGHT_ICONS: Readonly<Record<HighlightIcon, Icon>> = {
  school: GraduationCap,
  send: PaperPlaneTilt,
  source: FileText,
  free: DoorOpen,
  collect: IdentificationCard,
  purpose: Target,
  keep: Clock,
  share: Prohibit,
  abroad: Globe,
  contact: EnvelopeSimple,
};

const CIRCLED_NUMBERS = [
  "①",
  "②",
  "③",
  "④",
  "⑤",
  "⑥",
  "⑦",
  "⑧",
  "⑨",
  "⑩",
  "⑪",
  "⑫",
  "⑬",
  "⑭",
  "⑮",
] as const;

const INLINE_LINK =
  "font-semibold text-fg-neutral underline underline-offset-4 hover:text-fg-brand";

/** `**굵게**`와 `{contact}`를 안전하게 React 노드로 바꾼다. */
function renderInline(text: string, contactEmail?: string): ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*|\{contact\})/g);
  if (parts.length === 1) return text;
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-fg-neutral">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part === "{contact}") {
      if (!contactEmail) return null;
      return (
        <a key={idx} href={`mailto:${contactEmail}`} className={INLINE_LINK}>
          {contactEmail}
        </a>
      );
    }
    return part;
  });
}

function ArticleTable({
  table,
  contactEmail,
  embedded,
}: {
  table: TableBlock;
  contactEmail?: string;
  embedded: boolean;
}) {
  const firstColWidth = table.head.length <= 2 ? "w-[28%]" : table.head.length === 3 ? "w-[22%]" : "w-[16%]";

  return (
    <div className="mt-3">
      {/* 768px 이상(단독 화면)에서는 진짜 표로 보인다 */}
      {!embedded && (
        <div className="hidden overflow-x-auto md:block">
          <table className="w-full border-collapse text-left text-[13px] leading-[1.55]">
            <thead>
              <tr className="border-b border-stroke-neutral-weak">
                {table.head.map((col, colIdx) => (
                  <th
                    key={colIdx}
                    scope="col"
                    className={`py-2.5 pr-4 font-bold text-fg-neutral break-keep last:pr-0 ${
                      colIdx === 0 ? firstColWidth : ""
                    }`}
                  >
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-stroke-neutral-muted">
              {table.rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="align-top">
                  {row.map((cell, cellIdx) =>
                    cellIdx === 0 ? (
                      <th
                        key={cellIdx}
                        scope="row"
                        className="py-3 pr-4 font-semibold text-fg-neutral break-keep [overflow-wrap:anywhere]"
                      >
                        {renderInline(cell, contactEmail)}
                      </th>
                    ) : (
                      <td
                        key={cellIdx}
                        className="py-3 pr-4 text-fg-neutral-muted break-keep [overflow-wrap:anywhere] last:pr-0"
                      >
                        {renderInline(cell, contactEmail)}
                      </td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 폰과 시트 안에서는 줄마다 한 묶음으로 쌓는다 */}
      <ul
        className={`divide-y divide-stroke-neutral-muted border-y border-stroke-neutral-muted ${
          embedded ? "" : "md:hidden"
        }`}
      >
        {table.rows.map((row, rowIdx) => (
          <li key={rowIdx} className="py-3.5">
            <p className="break-keep text-[15px] font-bold leading-[1.4] text-fg-neutral [overflow-wrap:anywhere]">
              {table.head[0] && <span className="sr-only">{table.head[0]}: </span>}
              {renderInline(row[0] ?? "", contactEmail)}
            </p>
            {row.length > 1 && (
              <dl className="mt-2 flex flex-col gap-1.5 text-[13px] leading-[1.55]">
                {row.slice(1).map((cell, offset) => {
                  const colLabel = table.head[offset + 1] ?? "";
                  return (
                    <div key={offset} className="break-keep [overflow-wrap:anywhere]">
                      <dt className="inline font-semibold text-fg-neutral-subtle">{colLabel}</dt>
                      <span aria-hidden className="mx-1.5 text-fg-neutral-subtle">
                        ·
                      </span>
                      <dd className="inline text-fg-neutral-muted">
                        {renderInline(cell, contactEmail)}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function HighlightGrid({
  highlights,
  columns,
  label,
  embedded,
  contactTargetId,
}: {
  highlights: readonly Highlight[];
  columns: 3 | 4;
  label: string;
  embedded: boolean;
  contactTargetId?: string;
}) {
  const gridCols = embedded
    ? "grid-cols-2"
    : columns === 4
      ? "grid-cols-2 lg:grid-cols-4"
      : "grid-cols-2 md:grid-cols-3";

  const scrollInSheet = (e: MouseEvent<HTMLAnchorElement>, targetId: string) => {
    if (!embedded) return;
    e.preventDefault();
    const target = document.getElementById(targetId);
    if (!target) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
  };

  return (
    <section aria-label={label}>
      <ul className={`grid gap-2.5 md:gap-3 ${gridCols}`}>
        {highlights.map((item) => {
          const IconComponent = HIGHLIGHT_ICONS[item.icon];
          const isContactLink = item.icon === "contact" && Boolean(contactTargetId);
          const body = (
            <>
              <IconComponent
                size={embedded ? 24 : 28}
                weight="duotone"
                aria-hidden
                className="shrink-0 text-fg-neutral"
              />
              <div className="min-w-0">
                <p className="flex items-center gap-0.5 break-keep text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  <span>{item.title}</span>
                  {isContactLink && (
                    <CaretRight
                      size={14}
                      weight="bold"
                      aria-hidden
                      className="shrink-0 text-fg-neutral-subtle"
                    />
                  )}
                </p>
                <p className="mt-1 break-keep text-[13px] leading-[1.5] text-fg-neutral-muted [overflow-wrap:anywhere]">
                  {item.text}
                </p>
              </div>
            </>
          );

          return (
            <li key={`${item.icon}-${item.title}`} className="min-w-0">
              {isContactLink && contactTargetId ? (
                <a
                  href={`#${contactTargetId}`}
                  onClick={(e) => scrollInSheet(e, contactTargetId)}
                  className={`flex h-full min-h-11 flex-col gap-2.5 rounded-[8px] bg-layer-fill transition-colors hover:bg-layer-fill-pressed ${
                    embedded ? "p-3" : "p-4"
                  }`}
                >
                  {body}
                </a>
              ) : (
                <div
                  className={`flex h-full flex-col gap-2.5 rounded-[8px] bg-layer-fill ${
                    embedded ? "p-3" : "p-4"
                  }`}
                >
                  {body}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ArticleSection({
  article,
  articleId,
  contactEmail,
  embedded,
}: {
  article: Article;
  articleId: string;
  contactEmail?: string;
  embedded: boolean;
}) {
  const Heading = embedded ? "h3" : "h2";
  const clauses = article.clauses ?? [];
  const items = article.items ?? [];
  const hasMultiClauses = clauses.length > 1;
  const bodySize = embedded ? "text-[15px] leading-[1.6]" : "text-[16px] leading-[1.7]";

  return (
    <section
      id={articleId}
      aria-labelledby={`${articleId}-title`}
      className={embedded ? "scroll-mt-4 py-5 first:pt-2" : "scroll-mt-20 py-7 first:pt-0 md:scroll-mt-8"}
    >
      <Heading
        id={`${articleId}-title`}
        className={
          embedded
            ? "break-keep text-[16px] font-bold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]"
            : "break-keep text-[20px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral [overflow-wrap:anywhere]"
        }
      >
        {article.title}
      </Heading>

      {clauses.length === 1 && (
        <p className={`mt-3 break-keep text-fg-neutral-muted [overflow-wrap:anywhere] ${bodySize}`}>
          {renderInline(clauses[0], contactEmail)}
        </p>
      )}

      {hasMultiClauses && (
        <ol className={`mt-3 flex flex-col gap-2.5 text-fg-neutral-muted ${bodySize}`}>
          {clauses.map((clause, idx) => (
            <li key={idx} className="flex gap-2">
              <span className="shrink-0 font-semibold text-fg-neutral-subtle">
                {CIRCLED_NUMBERS[idx] ?? `(${idx + 1})`}
              </span>
              <span className="min-w-0 flex-1 break-keep [overflow-wrap:anywhere]">
                {renderInline(clause, contactEmail)}
              </span>
            </li>
          ))}
        </ol>
      )}

      {items.length > 0 && (
        <ol
          className={`mt-3 flex flex-col gap-2 text-fg-neutral-muted ${bodySize} ${
            hasMultiClauses ? "pl-6" : "pl-1"
          }`}
        >
          {items.map((item, idx) => (
            <li key={idx} className="flex gap-2">
              <span className="shrink-0 font-semibold text-fg-neutral-subtle tnum">{idx + 1}.</span>
              <span className="min-w-0 flex-1 break-keep [overflow-wrap:anywhere]">
                {renderInline(item, contactEmail)}
              </span>
            </li>
          ))}
        </ol>
      )}

      {article.table && (
        <ArticleTable table={article.table} contactEmail={contactEmail} embedded={embedded} />
      )}

      {article.note && (
        <p className="mt-3 break-keep text-[13px] leading-[1.55] text-fg-neutral-subtle [overflow-wrap:anywhere]">
          {renderInline(article.note, contactEmail)}
        </p>
      )}
    </section>
  );
}

/** 이용약관과 개인정보 처리방침이 함께 쓰는 문서 화면. 단독 화면과 시트 안 모두에서 쓴다. */
export function LegalDocument({
  title,
  effectiveDate,
  highlights,
  highlightColumns,
  highlightsLabel,
  intro,
  articles,
  contactEmail,
  contactArticleId,
  onBack,
  embedded = false,
  idPrefix = "",
}: {
  title: string;
  effectiveDate: string;
  highlights: readonly Highlight[];
  highlightColumns: 3 | 4;
  highlightsLabel: string;
  intro?: string;
  articles: readonly Article[];
  contactEmail?: string;
  /** 문의 칸(contact)을 눌렀을 때 이동할 조항 id */
  contactArticleId?: string;
  onBack?: () => void;
  /** 시트 안에서 열릴 때 true */
  embedded?: boolean;
  /** 같은 문서에 여러 번 열릴 때 id 충돌을 피하기 위한 접두사 */
  idPrefix?: string;
}) {
  const [activeId, setActiveId] = useState<string>(articles[0]?.id ?? "");

  useEffect(() => {
    if (embedded || articles.length === 0) return;
    const ids = articles.map((a) => `${idPrefix}${a.id}`);
    const elements = ids
      .map((id) => document.getElementById(id))
      .filter((el): el is HTMLElement => el !== null);
    if (elements.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]?.target.id) {
          setActiveId(visible[0].target.id.slice(idPrefix.length));
        }
      },
      { rootMargin: "-10% 0px -75% 0px", threshold: 0 },
    );

    for (const el of elements) observer.observe(el);
    return () => observer.disconnect();
  }, [articles, embedded, idPrefix]);

  const contactTargetId = contactArticleId ? `${idPrefix}${contactArticleId}` : undefined;

  if (embedded) {
    return (
      <div className="flex flex-col gap-5">
        <p className="text-[13px] leading-[1.45] text-fg-neutral-subtle tnum">
          시행일 {effectiveDate}
        </p>

        <HighlightGrid
          highlights={highlights}
          columns={highlightColumns}
          label={highlightsLabel}
          embedded
          contactTargetId={contactTargetId}
        />

        {intro && (
          <p className="break-keep text-[15px] leading-[1.6] text-fg-neutral-muted [overflow-wrap:anywhere]">
            {renderInline(intro, contactEmail)}
          </p>
        )}

        <div className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted">
          {articles.map((article) => (
            <ArticleSection
              key={article.id}
              article={article}
              articleId={`${idPrefix}${article.id}`}
              contactEmail={contactEmail}
              embedded
            />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className={`${PAGE} ${PAGE_X} flex flex-col gap-8 pb-12 pt-2 md:gap-9 md:py-6`}>
      <header className="flex flex-col gap-1.5">
        <div className="sr-only md:not-sr-only md:flex md:min-h-11 md:items-center md:gap-1">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="뒤로가기"
              className="-ml-2.5 hidden h-11 w-11 shrink-0 items-center justify-center rounded-[8px] text-fg-neutral hover:bg-layer-fill-pressed md:inline-flex"
            >
              <CaretLeft size={24} aria-hidden />
            </button>
          )}
          <h1 className="text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral">
            {title}
          </h1>
        </div>
        <p className="text-[13px] leading-[1.5] text-fg-neutral-subtle tnum">
          시행일 {effectiveDate}
        </p>
      </header>

      <HighlightGrid
        highlights={highlights}
        columns={highlightColumns}
        label={highlightsLabel}
        embedded={false}
        contactTargetId={contactTargetId}
      />

      <div className="flex items-start gap-10 xl:gap-12">
        <div className={`${PAGE_READ} min-w-0 flex-1`}>
          {intro && (
            <p className="mb-7 break-keep text-[16px] leading-[1.7] text-fg-neutral-muted [overflow-wrap:anywhere]">
              {renderInline(intro, contactEmail)}
            </p>
          )}

          <div className="divide-y divide-stroke-neutral-muted">
            {articles.map((article) => (
              <ArticleSection
                key={article.id}
                article={article}
                articleId={`${idPrefix}${article.id}`}
                contactEmail={contactEmail}
                embedded={false}
              />
            ))}
          </div>
        </div>

        <aside
          aria-label="조항 목차"
          className="hidden w-[220px] shrink-0 xl:block"
        >
          <nav className="sticky top-8 max-h-[calc(100dvh-4rem)] overflow-y-auto no-scrollbar border-l border-stroke-neutral-muted pl-4">
            <p className="mb-1 text-[13px] font-bold text-fg-neutral">목차</p>
            <ul className="flex flex-col">
              {articles.map((article) => {
                const isActive = activeId === article.id;
                return (
                  <li key={article.id}>
                    <a
                      href={`#${idPrefix}${article.id}`}
                      aria-current={isActive ? "location" : undefined}
                      className={`flex min-h-11 items-center py-1.5 text-[13px] leading-[1.45] break-keep transition-colors ${
                        isActive
                          ? "font-bold text-fg-neutral"
                          : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
                      }`}
                    >
                      {article.title}
                    </a>
                  </li>
                );
              })}
            </ul>
          </nav>
        </aside>
      </div>
    </div>
  );
}
