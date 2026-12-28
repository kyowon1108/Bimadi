"use client";

import { Check } from "@phosphor-icons/react";
import { useState } from "react";
import type { NoticeCondition, NoticeDetail } from "@/shared/api/types";
import { DetailRows, normalizeDetailSlots } from "./facts/DetailRows";
import {
  ConditionLine,
  Lines,
  MethodSteps,
  ProgramConditions,
  ProgramPicker,
  type ProgramsDisplay,
  programsToPick,
  resolveProgramsDisplay,
} from "./facts/FactLines";
import { splitDuties } from "./facts/duties";
import { FACTS_GRID, factsCardSurface, MoreRow, NoticeFactsSkeleton, StaticRow } from "./facts/FactRows";
import { hasSeparateApplyUrl } from "./detail/detailHelpers";
import { DateRows, otherDates } from "./NoticeTimeline";
import { applyMethod, verifiedEligibility } from "./noticeFacts";

export { factsCardSurface, NoticeFactsSkeleton };

/** 모두에게 걸리는 조건. 갈래마다 다른 것은 고르기 전에는 내 것인지 모른다. */
function sharedConditions(display: ProgramsDisplay): NoticeCondition[] {
  if (display.kind === "single") return display.program.conditions;
  if (display.kind !== "table") return [];
  return display.programs.filter((p) => !p.name.trim()).flatMap((p) => p.conditions);
}

/**
 * 상세의 핵심 정보 상자. 공지는 할지 말지 정하는 화면이라 대상과 주의 한 줄씩, 접수를 못 하게 되는 조건만 보인다.
 * 지원하기로 한 뒤에 볼 것(자격 전부, 방법, 서류, 접수처, 선발, 활동, 그 뒤의 날짜)은 `자세히` 한 곳에 접는다.
 */
export function NoticeFactsCard({
  detail,
  inDrawer = false,
}: {
  detail: NoticeDetail;
  inDrawer?: boolean;
}) {
  const pending = detail.analysis_source === "pending";
  const [choice, setChoice] = useState({ id: "", name: "" });
  const [openId, setOpenId] = useState("");
  const open = openId === detail.id;

  // 배포 직후에는 폰에 남은 옛 응답에 programs와 duties가 없을 수 있다
  const display = resolveProgramsDisplay(pending ? [] : (detail.eligibility?.programs ?? []));
  const options = programsToPick(display);
  const picked = options.find((p) => choice.id === detail.id && p.name === choice.name) ?? options[0];
  const slots = pending ? [] : normalizeDetailSlots(detail.eligibility?.details, picked?.name);
  const glance = pending ? [] : (detail.eligibility?.glance ?? []);
  const duties = pending ? [] : (detail.eligibility?.duties ?? []);
  const steps = (pending ? "" : applyMethod(detail.apply_method))
    .split(/\s*→\s*/)
    .map((s) => s.trim())
    .filter(Boolean);

  const summary = pending
    ? ""
    : verifiedEligibility(detail.eligibility?.summary_text || detail.eligibility_text) ||
      (display.kind === "open_to" ? display.text : "");
  const shared = sharedConditions(display);
  const isMine = display.kind === "single" && shared.length > 0 && shared.every((c) => c.fit === "yes");
  // 한 줄로 줄였어도 내 조건에 안 맞는 것은 숨기지 않는다. 모르고 신청하면 안 된다
  const missed = shared.filter((c) => c.fit === "no");

  // 한 줄 요약이 없으면 조건을 바로 보인다. 요약이 조건 하나를 그대로 옮긴 것이면 다시 펴지 않는다
  const hasPrograms = display.kind === "single" || display.kind === "table";
  const isWholeStory =
    display.kind === "single" && shared.length <= 1 && display.program.exceptions.length === 0;
  const conditionsInMore = hasPrograms && Boolean(summary) && !isWholeStory;

  const applying = !pending && detail.deadlines.some((d) => d.is_actionable);
  const laterDates = applying ? otherDates(detail.deadlines) : [];
  const { shown: shownDuties, more: moreDuties } = splitDuties(
    duties,
    detail.eligibility?.blocking,
    applying,
  );
  // 신청하러 가는 단추가 없으면 방법이 곧 답이다
  const methodInMore = steps.length > 0 && hasSeparateApplyUrl(detail);
  const hasMore = conditionsInMore || methodInMore || slots.length > 0 || laterDates.length > 0 || moreDuties.length > 0;

  const isEmpty =
    !summary && !hasPrograms && !hasMore && duties.length === 0 && steps.length === 0 && glance.length === 0;
  if (isEmpty) return null;

  const conditions =
    display.kind === "table" && picked ? (
      <ProgramPicker
        key={detail.id}
        programs={display.programs}
        picked={picked}
        onPick={(name) => setChoice({ id: detail.id, name })}
      />
    ) : hasPrograms ? (
      <ProgramConditions
        key={detail.id}
        programs={display.kind === "table" ? display.programs : [display.program]}
      />
    ) : null;

  return (
    <dl aria-label="핵심 정보" className={`${FACTS_GRID} ${factsCardSurface(inDrawer)}`}>
      {glance.length > 0 && (
        <div className="col-span-2 flex flex-wrap gap-x-8 gap-y-2.5 border-b border-stroke-neutral-weak pb-3">
          {glance.map((item) => (
            <div key={item.label} className="min-w-0">
              <dt className="text-[12px] font-medium leading-[16px] text-fg-neutral-muted">
                {item.label}
              </dt>
              <dd className="m-0 break-keep text-[15px] font-bold leading-[22px] text-fg-neutral [overflow-wrap:anywhere] tnum">
                {item.value}
              </dd>
            </div>
          ))}
        </div>
      )}
      {summary ? (
        <StaticRow label="대상">
          {isMine && (
            <Check
              size={14}
              weight="bold"
              aria-label="내 조건에 맞음"
              className="mr-1 inline-block align-[-2px] text-fg-brand"
            />
          )}
          {summary}
          {missed.length > 0 && (
            <ul className="m-0 mt-1.5 flex list-none flex-col gap-1.5 p-0">
              {missed.map((cond) => (
                <ConditionLine key={cond.text} cond={cond} />
              ))}
            </ul>
          )}
        </StaticRow>
      ) : (
        hasPrograms && <StaticRow label="대상">{conditions}</StaticRow>
      )}
      {!methodInMore && steps.length > 0 && <StaticRow label="방법">{steps.join(" → ")}</StaticRow>}
      {shownDuties.length > 0 && (
        <StaticRow label="주의">
          <Lines lines={shownDuties} />
        </StaticRow>
      )}
      {hasMore && (
        <MoreRow label="자세히" open={open} onToggle={() => setOpenId(open ? "" : detail.id)} />
      )}
      {hasMore && open && (
        <>
          {conditionsInMore && <StaticRow label="자격">{conditions}</StaticRow>}
          {methodInMore && (
            <StaticRow label="방법">
              <MethodSteps steps={steps} />
            </StaticRow>
          )}
          <DetailRows slots={slots} />
          {laterDates.length > 0 && (
            <StaticRow label="일정">
              <DateRows items={laterDates} />
            </StaticRow>
          )}
          {moreDuties.length > 0 && (
            <StaticRow label="주의">
              <Lines lines={moreDuties} />
            </StaticRow>
          )}
        </>
      )}
    </dl>
  );
}
