"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { rememberSavedCount, useLastSavedCount } from "@/features/saved/savedCount";
import { api } from "@/shared/api/client";
import { ListRow } from "@/shared/ui/List";

/** 마이의 찜한 공지 한 줄. 미리보기 대신 수가 붙은 줄 하나만 둔다. */
export function SavedRow() {
  const lastCount = useLastSavedCount();
  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: api.getBookmarks });
  const savedCount = bookmarks.data?.items.length;

  useEffect(() => {
    if (savedCount !== undefined) rememberSavedCount(savedCount);
  }, [savedCount]);

  const count = savedCount ?? lastCount;
  return (
    <ListRow
      title="찜한 공지"
      href="/saved/"
      value={count > 0 ? count : undefined}
    />
  );
}
