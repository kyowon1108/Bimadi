import { Fragment, type ReactNode } from "react";

/** 글자만 주면 줄의 색 그대로다. 색이나 굵기가 다르면 tone에 적는다. */
export type MetaPart = string | { text: ReactNode; tone?: string };

const toneOf = (part: MetaPart) => (typeof part === "string" ? "" : (part.tone ?? ""));
const textOf = (part: MetaPart) => (typeof part === "string" ? part : part.text);

/**
 * 짧은 사실을 한 줄에 띄워 놓는다. 이웃한 둘의 색과 굵기가 같으면 사이에 가는 세로선을 긋는다.
 * 줄이 바뀌면 새 줄 맨 앞의 선은 왼쪽 밖으로 나가 보이지 않는다.
 */
export function MetaLine({
  parts,
  oneLine = false,
  rule = "bg-stroke-neutral-weak",
}: {
  parts: readonly (MetaPart | false | null | undefined)[];
  /** `truncate`를 건 줄 안에 놓을 때. 줄을 바꾸지 않고 이어 쓴다. */
  oneLine?: boolean;
  /** 세로선 색 */
  rule?: string;
}) {
  const kept = parts.filter((part): part is MetaPart => Boolean(part && textOf(part)));
  const ruled = (at: number) => at > 0 && toneOf(kept[at - 1]) === toneOf(kept[at]);
  // 낭독기는 쉼표로 끊어 읽는다
  const pause = (at: number) => at > 0 && <span className="sr-only">, </span>;

  if (oneLine) {
    return kept.map((part, at) => (
      <Fragment key={at}>
        {pause(at)}
        {ruled(at) && <span aria-hidden className={`mx-[5px] inline-block h-2.5 w-px align-[-0.05em] ${rule}`} />}
        <span className={`${at > 0 && !ruled(at) ? "ml-[11px]" : ""} ${toneOf(part)}`}>{textOf(part)}</span>
      </Fragment>
    ));
  }

  return (
    <span className="block overflow-x-clip">
      <span className="-ml-[11px] flex flex-wrap">
        {kept.map((part, at) => (
          <span key={at} className={`flex min-w-0 ${ruled(at) ? "" : "pl-[11px]"}`}>
            {pause(at)}
            {ruled(at) && <span aria-hidden className={`mx-[5px] mt-[0.32em] h-2.5 w-px shrink-0 ${rule}`} />}
            <span className={`min-w-0 ${toneOf(part)}`}>{textOf(part)}</span>
          </span>
        ))}
      </span>
    </span>
  );
}
