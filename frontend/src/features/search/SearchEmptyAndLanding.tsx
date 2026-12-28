"use client";

import { ListRow } from "@/shared/ui/List";
import { POPULAR_EMPTY_SEARCHES, RECOMMENDED_SEARCHES } from "./searchParams";

/** 검색어를 아직 넣지 않은 `/search/` 첫 화면. 최근 찾은 말은 저장하지 않고 추천 말 여덟 개를 둔다. */
export function SearchLanding({ onSelectWord }: { onSelectWord: (word: string) => void }) {
  return (
    <ul aria-label="추천 검색어" className="divide-y divide-stroke-neutral-muted">
      {RECOMMENDED_SEARCHES.map((word) => (
        <li key={word}>
          <ListRow title={word} onClick={() => onSelectWord(word)} />
        </li>
      ))}
    </ul>
  );
}

/** 결과가 하나도 없을 때: `{검색어} 검색 결과가 없어요` 한 줄과 많이 찾는 말 넷. */
export function SearchZeroResults({
  query,
  onSelectWord,
}: {
  query: string;
  onSelectWord: (word: string) => void;
}) {
  return (
    <section className="flex flex-col gap-5 pt-6">
      <p
        role="status"
        className="break-keep text-[16px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]"
      >
        {query} 검색 결과가 없어요
      </p>
      <ul
        aria-label="많이 찾는 검색어"
        className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted"
      >
        {POPULAR_EMPTY_SEARCHES.map((word) => (
          <li key={word}>
            <ListRow title={word} onClick={() => onSelectWord(word)} />
          </li>
        ))}
      </ul>
    </section>
  );
}
