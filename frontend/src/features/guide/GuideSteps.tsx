"use client";

import { ArrowRight, ArrowSquareOut, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useId, useState } from "react";
import { RichInline } from "@/features/questions/detail/RichText";
import { klasMenuById } from "@/features/questions/klasMenus";
import { isHttpUrl, questionHref } from "@/features/questions/questionLinks";
import { SectionHead } from "@/shared/ui/SectionHead";
import { formatExternalUrlLabel, guideHref } from "./guideLinks";
import { formatKlasPath } from "./klasPath";
import { KlasSheet } from "./KlasSheet";
import { formatPartDay, formatStepPeriod } from "./periodFormat";
import type { GuideRef, GuideStepItem } from "./types";

const STEP_CHIP =
  "pressable inline-flex min-h-11 max-w-full items-center gap-1.5 rounded-[8px] bg-layer-fill px-3.5 py-2 text-[13px] font-semibold leading-[1.35] text-fg-neutral transition-colors duration-150 hover:bg-layer-fill-pressed";

function guideChipLabel(guide: GuideRef): string {
  const base = guide.tab?.trim() || guide.theme_title?.trim() || "";
  if (!base) return "가이드";
  return base.endsWith("가이드") ? base : `${base} 가이드`;
}

/** 번호와 세로 선으로 잇는 할 일 순서. KLAS 화면, 외부 링크, 자세한 답, 이어지는 가이드를 붙인다. */
export function GuideSteps({
  steps,
  title = "순서",
}: {
  steps: readonly GuideStepItem[];
  title?: string;
}) {
  const headingId = useId();
  const [openedKlasId, setOpenedKlasId] = useState<string | null>(null);

  const visibleSteps = steps.filter(
    (s) => Boolean(s.title?.trim()) || (Array.isArray(s.text) && s.text.some(([t]) => t.trim())),
  );
  if (visibleSteps.length === 0) return null;

  const trimmedTitle = title.trim();

  return (
    <section aria-labelledby={trimmedTitle ? headingId : undefined}>
      {trimmedTitle && <SectionHead id={headingId} title={trimmedTitle} />}
      <ol className="pt-1">
        {visibleSteps.map((step, idx) => {
          const isLast = idx === visibleSteps.length - 1;
          const stepTitle = step.title?.trim() ?? "";
          const whenLabel = formatStepPeriod(step.when, step.when_text);
          const parts = step.when && step.when.parts.length > 1 ? step.when.parts : [];
          const hasText = Array.isArray(step.text) && step.text.some(([t]) => t.trim());
          const klasMenu = step.klas ? klasMenuById(step.klas) : null;
          const klasPath = klasMenu ? formatKlasPath(klasMenu.path) : "";
          const externalUrl = step.url && isHttpUrl(step.url) ? step.url.trim() : "";
          const questionId = step.question?.trim() ?? "";
          const linkedGuide = step.guide ?? null;
          const hasChips = Boolean(externalUrl || linkedGuide || (questionId && !stepTitle));

          return (
            <li key={`${stepTitle}-${idx}`} className="flex items-stretch gap-3.5">
              <div aria-hidden className="flex w-6 shrink-0 flex-col items-center">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-layer-fill text-[13px] font-semibold leading-none text-fg-neutral tnum">
                  {idx + 1}
                </span>
                {!isLast && <span className="my-1.5 w-px flex-1 bg-stroke-neutral-muted" />}
              </div>

              <div className={`min-w-0 flex-1 ${isLast ? "pb-1" : "pb-6"}`}>
                {(stepTitle || whenLabel) && (
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    {stepTitle && (
                      <h3 className="min-w-0 break-keep text-[15px] font-medium leading-[1.45] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                        {questionId ? (
                          <Link
                            href={questionHref(questionId)}
                            className="pressable -mx-2 -my-2.5 inline-flex min-h-11 items-center gap-1 rounded-[8px] px-2 py-2.5 hover:bg-layer-fill"
                          >
                            {stepTitle}
                            <CaretRight size={14} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
                          </Link>
                        ) : (
                          stepTitle
                        )}
                      </h3>
                    )}
                    {whenLabel && (
                      <span className="shrink-0 text-[13px] leading-[1.4] text-fg-neutral-subtle tnum">
                        {whenLabel}
                      </span>
                    )}
                  </div>
                )}

                {hasText && (
                  <p
                    className={`${stepTitle || whenLabel ? "mt-1" : "pt-0.5"} break-keep text-[15px] leading-[1.55] text-fg-neutral-muted [overflow-wrap:anywhere]`}
                  >
                    <RichInline segments={step.text} linkUrls />
                  </p>
                )}

                {klasMenu && (
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] leading-[1.45]">
                    {klasPath && (
                      <span className="min-w-0 break-keep text-fg-neutral-muted [overflow-wrap:anywhere]">
                        {klasPath}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => setOpenedKlasId(klasMenu.id)}
                      aria-haspopup="dialog"
                      aria-label={klasPath ? `${klasPath} 화면 보기` : "화면 보기"}
                      className="pressable -mx-1.5 inline-flex min-h-11 shrink-0 items-center gap-0.5 rounded-[8px] px-1.5 text-[13px] font-medium text-fg-neutral transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed"
                    >
                      <span>화면 보기</span>
                      <CaretRight size={14} weight="bold" aria-hidden className="text-fg-neutral-subtle" />
                    </button>
                  </div>
                )}

                {parts.length > 0 && (
                  <dl className="mt-2.5 divide-y divide-stroke-neutral-muted rounded-[8px] bg-layer-fill px-3.5 text-[13px] leading-[1.45] tnum">
                    {parts.map((part) => (
                      <div key={part.name} className="flex flex-wrap justify-between gap-x-3 py-2.5">
                        <dt className="min-w-0 break-keep text-fg-neutral-muted [overflow-wrap:anywhere]">{part.name}</dt>
                        <dd className="ml-auto font-medium text-fg-neutral">{formatPartDay(part)}</dd>
                      </div>
                    ))}
                  </dl>
                )}

                {hasChips && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {externalUrl && (
                      <a
                        href={externalUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label={`${formatExternalUrlLabel(externalUrl)} (새 창)`}
                        className={STEP_CHIP}
                      >
                        <ArrowSquareOut size={15} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-muted" />
                        <span className="truncate">{formatExternalUrlLabel(externalUrl)}</span>
                      </a>
                    )}

                    {questionId && !stepTitle && (
                      <Link href={questionHref(questionId)} className={STEP_CHIP}>
                        <span>자세히</span>
                      </Link>
                    )}

                    {linkedGuide && (
                      <Link
                        href={guideHref(linkedGuide.theme, linkedGuide.id)}
                        className={STEP_CHIP}
                      >
                        <ArrowRight size={15} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-muted" />
                        <span>{guideChipLabel(linkedGuide)}</span>
                      </Link>
                    )}
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ol>

      <KlasSheet klasId={openedKlasId} onClose={() => setOpenedKlasId(null)} />
    </section>
  );
}
