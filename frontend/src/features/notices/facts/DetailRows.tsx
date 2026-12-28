"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { Fragment } from "react";
import type {
  NoticeDetailSlot,
  NoticeDetailSlotItem,
  NoticeDetailSlotKey,
} from "@/shared/api/types";
import { parseInlineText, splitPhoneTokens } from "./detailText";
import { type FactLine, Lines } from "./FactLines";
import { StaticRow } from "./FactRows";

const SLOT_ORDER: readonly NoticeDetailSlotKey[] = ["paper", "where", "select", "activity"];

const SLOT_LABELS: Record<NoticeDetailSlotKey, string> = {
  paper: "서류",
  where: "접수처",
  select: "선발",
  activity: "활동",
};

export interface GroupedDetailItem {
  key: string;
  text: string;
  programs: string[];
}

export interface NormalizedDetailSlot {
  slot: NoticeDetailSlotKey;
  label: string;
  items: GroupedDetailItem[];
}

/** 같은 내용이 여러 과정에 걸리면 한 항목으로 묶는다. 공통 항목이 있으면 과정 이름을 붙이지 않는다. */
function groupSlotItems(rawItems: readonly NoticeDetailSlotItem[]): GroupedDetailItem[] {
  const byText = new Map<string, { hasCommon: boolean; programs: string[] }>();

  for (const item of rawItems) {
    const text = (item.text ?? "").trim();
    if (!text) continue;
    const program = (item.program ?? "").trim();
    let entry = byText.get(text);
    if (!entry) {
      entry = { hasCommon: false, programs: [] };
      byText.set(text, entry);
    }
    if (!program) {
      entry.hasCommon = true;
    } else if (!entry.programs.includes(program)) {
      entry.programs.push(program);
    }
  }

  const result: GroupedDetailItem[] = [];
  for (const [text, entry] of byText) {
    const programs = entry.hasCommon ? [] : entry.programs;
    result.push({
      key: programs.length > 0 ? `${text}::${programs.join(",")}` : text,
      text,
      programs,
    });
  }
  return result;
}

/** 고른 과정과 모두에게 걸리는 것만 남긴다. 무엇의 이야기인지 이미 보이므로 이름은 뗀다. */
function onlyFor(entry: NoticeDetailSlot, picked: string): NoticeDetailSlot {
  if (!Array.isArray(entry.items)) return entry;
  const items = entry.items.filter((item) => {
    const program = (item.program ?? "").trim();
    return !program || program === picked;
  });
  return { ...entry, items: items.map((item) => ({ ...item, program: "" })) };
}

/** 서버가 준 상세 슬롯을 정해진 차례(서류·접수처·선발·활동)로 고르고 빈 줄을 버린다. */
export function normalizeDetailSlots(
  details: readonly NoticeDetailSlot[] | undefined,
  picked?: string,
): NormalizedDetailSlot[] {
  if (!details || details.length === 0) return [];
  if (picked) return normalizeDetailSlots(details.map((entry) => onlyFor(entry, picked)));

  const collected = new Map<NoticeDetailSlotKey, NoticeDetailSlotItem[]>();
  for (const entry of details) {
    if (!(entry.slot in SLOT_LABELS) || !Array.isArray(entry.items)) continue;
    const prev = collected.get(entry.slot);
    if (prev) {
      prev.push(...entry.items);
    } else {
      collected.set(entry.slot, [...entry.items]);
    }
  }

  const out: NormalizedDetailSlot[] = [];
  for (const slot of SLOT_ORDER) {
    const raw = collected.get(slot);
    if (!raw) continue;
    const items = groupSlotItems(raw);
    if (items.length === 0) continue;
    out.push({ slot, label: SLOT_LABELS[slot], items });
  }
  return out;
}

function PhoneAwareText({ text }: { text: string }) {
  const tokens = splitPhoneTokens(text);
  if (tokens.length === 1 && tokens[0].kind === "text") return <>{text}</>;
  return (
    <>
      {tokens.map((token, idx) =>
        token.kind === "phone" ? (
          <span key={idx} className="whitespace-nowrap tnum">
            {token.value}
          </span>
        ) : (
          <Fragment key={idx}>{token.value}</Fragment>
        ),
      )}
    </>
  );
}

/** 줄 안의 링크. 인접 줄(gap-1=4px)과 겹치지 않는 범위 안에서만 위아래 터치 영역을 넓힌다. */
function InlineDetailLink({
  label,
  href,
  host,
  programLabel,
  singleLine,
}: {
  label: string;
  href: string;
  host: string;
  programLabel: string;
  singleLine: boolean;
}) {
  const ariaLabel = `${programLabel ? `${programLabel} ` : ""}${label} (${host}, 새 창)`;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={ariaLabel}
      className={`pressable inline text-fg-neutral underline decoration-stroke-neutral-weak underline-offset-[3px] transition-colors hover:decoration-fg-neutral ${
        singleLine ? "py-2" : "py-1"
      }`}
    >
      <PhoneAwareText text={label} />
      <span className="whitespace-nowrap">
        {"\u2060"}
        <ArrowSquareOut
          size={13}
          aria-hidden
          className="ml-1 inline shrink-0 align-[-0.125em] text-fg-neutral-muted"
        />
      </span>
    </a>
  );
}

function DetailItemText({
  text,
  programLabel,
  singleLine,
}: {
  text: string;
  programLabel: string;
  singleLine: boolean;
}) {
  const segments = parseInlineText(text);
  return (
    <>
      {segments.map((seg, idx) =>
        seg.kind === "link" ? (
          <InlineDetailLink
            key={idx}
            label={seg.label}
            href={seg.href}
            host={seg.host}
            programLabel={programLabel}
            singleLine={singleLine}
          />
        ) : (
          <PhoneAwareText key={idx} text={seg.value} />
        ),
      )}
    </>
  );
}

function toLines(items: readonly GroupedDetailItem[]): FactLine[] {
  const singleLine = items.length === 1;
  return items.map((item) => {
    const programLabel = item.programs.join(", ");
    return {
      key: item.key,
      content: (
        <>
          {programLabel && (
            <span className="font-medium text-fg-neutral-muted">{programLabel}: </span>
          )}
          <DetailItemText
            text={item.text}
            programLabel={programLabel}
            singleLine={singleLine}
          />
        </>
      ),
    };
  });
}

/** 공지 상세 상자의 서류·접수처·선발·활동 줄. 부모 `<dl>`의 subgrid 직계 자식으로 놓인다. */
export function DetailRows({ slots }: { slots: readonly NormalizedDetailSlot[] }) {
  return slots.map((slot) => (
    <StaticRow key={slot.slot} label={slot.label}>
      <Lines lines={toLines(slot.items)} />
    </StaticRow>
  ));
}
