import type { NoticeScope } from "@/shared/api/types";
import { LIST_PURPOSES } from "@/shared/lib/purposes";

export type NoticeSort = "match" | "deadline" | "recent";

export const SEARCH_MAX_LENGTH = 100;
export const PURPOSE_TABS = [{ id: "all", label: "전체" }, ...LIST_PURPOSES] as const;
export const VALID_PURPOSES = new Set<string>(["all", ...LIST_PURPOSES.map((p) => p.id)]);

export function parsePurposeParam(raw: string | null): string {
  return raw && VALID_PURPOSES.has(raw) ? raw : "all";
}

export function parseScopeParam(raw: string | null): NoticeScope {
  if (raw === "dept" || raw === "college" || raw === "hq") return raw;
  return "all";
}

export function parsePageParam(raw: string | null): number {
  if (!raw) return 1;
  const n = Number.parseInt(raw, 10);
  return Number.isFinite(n) && n >= 1 ? n : 1;
}

export function parseSortParam(raw: string | null, isSearching: boolean): NoticeSort {
  if (raw === "recent") return "recent";
  if (raw === "deadline") return "deadline";
  if (isSearching) return "match";
  return "deadline";
}
