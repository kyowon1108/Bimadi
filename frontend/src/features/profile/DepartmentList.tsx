"use client";

import { Check, MagnifyingGlass, X } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { api } from "@/shared/api/client";
import { BUTTON_ICON, BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { TextTabs } from "@/shared/ui/TextTabs";

/** 묶음 이름에 이미 적힌 종류는 줄에서 뺀다. `빅데이터 연계전공` → `빅데이터` */
const shortName = (name: string, group: string) =>
  name.endsWith(` ${group}`) ? name.slice(0, -group.length - 1) : name;
const squash = (text: string) => text.replace(/[\s·]/g, "").toLowerCase();

/** 학과 찾기. 첫 설문, 마이, 전체 공지의 올린 곳 고르기가 함께 쓴다. */
export function DepartmentList({
  selected,
  onSelect,
  selectedCollege,
  onSelectCollege,
  counts,
  colleges: collegesProp,
  topSlot,
  disabledDepartment,
  clearLabel,
  second = false,
}: {
  selected: string | null;
  onSelect: (department: string) => void;
  /** 고른 단과대 이름(onSelectCollege와 함께 쓴다) */
  selectedCollege?: string | null;
  /** 단과대 이름도 고를 수 있게 할 때 */
  onSelectCollege?: (college: string) => void;
  /** 학과·단과대 이름별 공지 수 */
  counts?: Record<string, number>;
  /** 단과대별 학과 목록. 비우면 meta.colleges를 쓴다 */
  colleges?: Record<string, string[]>;
  /** 검색어가 비어 있을 때 목록 맨 위에 놓는 항목(예: 전체·우리 학과·학교 본부) */
  topSlot?: ReactNode;
  /** 내 학과와 같아 다시 고를 수 없는 학과 */
  disabledDepartment?: string | null;
  /** 고른 학과를 비우는 항목 이름. 예: "없음" */
  clearLabel?: string;
  /** 다전공 고르기. 복수·부전공, 연계전공, 마이크로전공을 나눠 보여 준다 */
  second?: boolean;
}) {
  const hasCustomColleges = Boolean(collegesProp && Object.keys(collegesProp).length > 0);
  const meta = useQuery({
    queryKey: ["meta"],
    queryFn: api.getMeta,
    enabled: !hasCustomColleges,
  });
  const [query, setQuery] = useState("");
  const kinds = second ? (meta.data?.second_majors ?? []) : [];
  const kindOfSelected = kinds.findIndex((k) => Object.values(k.groups).flat().includes(selected ?? ""));
  const [pickedKind, setPickedKind] = useState<number | null>(null);
  const kind = pickedKind ?? Math.max(0, kindOfSelected);
  const id = useId();
  const searchRef = useRef<HTMLInputElement>(null);
  const selectedRef = useRef<HTMLButtonElement>(null);

  const keyword = squash(query);
  const tracks = hasCustomColleges ? undefined : meta.data?.tracks;
  // 찾을 때는 종류를 가리지 않고 모두에서 찾는다
  const collegeMap = useMemo<Record<string, string[]>>(() => {
    if (hasCustomColleges) return collegesProp!;
    if (!second) return meta.data?.colleges ?? {};
    const shown = meta.data?.second_majors ?? [];
    return Object.assign({}, ...(keyword ? shown : shown.slice(kind, kind + 1)).map((k) => k.groups));
  }, [collegesProp, hasCustomColleges, keyword, kind, meta.data, second]);
  const matchedTrack = (name: string) =>
    keyword && !squash(name).includes(keyword)
      ? tracks?.[name]?.find((track) => squash(track).includes(keyword))
      : undefined;
  const showClear = Boolean(
    clearLabel && (!keyword || clearLabel.replace(/\s/g, "").toLowerCase().includes(keyword)),
  );

  const groups = useMemo(() => {
    return Object.entries(collegeMap)
      .map(([college, departments]) => ({
        college,
        departments: squash(college).includes(keyword)
          ? departments
          : departments.filter((name) => [name, ...(tracks?.[name] ?? [])].some((n) => squash(n).includes(keyword))),
      }))
      .filter((group) => group.departments.length > 0);
  }, [collegeMap, keyword, tracks]);

  const scrolledRef = useRef(false);
  // 새 크롬에서는 scrollIntoView가 Promise를 돌려준다. 그대로 반환하면 React가 정리 함수로 불러 화면이 죽는다.
  useEffect(() => {
    if (scrolledRef.current || !selectedRef.current) return;
    scrolledRef.current = true;
    selectedRef.current.scrollIntoView({ block: "center" });
  }, [collegeMap]);

  const isLoading = !hasCustomColleges && meta.isPending;
  const isError = !hasCustomColleges && meta.isError;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="relative mx-4 mb-2 flex shrink-0 items-center md:mx-6">
        <MagnifyingGlass
          size={20}
          aria-hidden
          className="pointer-events-none absolute left-4 text-fg-neutral-muted"
        />
        <input
          ref={searchRef}
          type="text"
          inputMode="search"
          autoComplete="off"
          aria-label="학과 검색"
          placeholder="검색"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="min-h-[52px] w-full rounded-[8px] border border-stroke-neutral-weak bg-transparent py-3 ps-11 pe-12 text-[16px] leading-[1.4] text-fg-neutral placeholder:text-fg-neutral-muted"
        />
        {query && (
          <button
            type="button"
            aria-label="검색어 지우기"
            onClick={() => {
              setQuery("");
              searchRef.current?.focus();
            }}
            className={`${BUTTON_ICON} absolute right-1 transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
          >
            <X size={16} weight="bold" aria-hidden />
          </button>
        )}
      </div>

      {second && !keyword && kinds.length > 0 && (
        <div className="mb-1 shrink-0 px-4 md:px-6">
          <TextTabs
            label="다전공 종류"
            tabs={kinds.map((k, idx) => ({ id: String(idx), label: k.label }))}
            value={String(kind)}
            onChange={(next) => setPickedKind(Number(next))}
          />
        </div>
      )}

      {showClear && clearLabel && !isLoading && !isError && (
        <div className="mx-4 shrink-0 border-b border-stroke-neutral-muted pb-1 md:mx-6">
          <button
            type="button"
            aria-pressed={!selected && !selectedCollege}
            onClick={() => onSelect("")}
            className={`-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start text-[15px] leading-[1.4] transition-[background-color,transform] duration-150 ease-out hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed motion-reduce:transition-none motion-reduce:active:scale-100 ${
              !selected && !selectedCollege ? "font-bold text-fg-neutral" : "font-normal text-fg-neutral"
            }`}
          >
            <span className="min-w-0 flex-1">{clearLabel}</span>
            {!selected && !selectedCollege && <Check size={18} weight="bold" aria-hidden className="shrink-0" />}
          </button>
        </div>
      )}

      <div className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-[calc(16px+var(--safe-bottom))] md:px-6 md:pb-6">
        {!keyword && topSlot && (
          <div className="mb-1 border-b border-stroke-neutral-muted pb-2">{topSlot}</div>
        )}
        {isLoading ? (
          <SkeletonGroup label="학과 불러오는 중">
            {[0, 1].map((groupIdx) => (
              <div key={groupIdx} className="pt-4 first:pt-1">
                <div
                  className={
                    onSelectCollege
                      ? "flex min-h-11 items-center py-2"
                      : "flex h-[34px] items-center py-2"
                  }
                >
                  <Skeleton className={`h-3.5 ${SKELETON_W.short} max-w-[112px]`} />
                </div>
                {[0, 1, 2].map((k) => (
                  <div key={k} className="flex min-h-12 items-center py-3">
                    <Skeleton className={`h-4 ${k % 2 === 0 ? SKELETON_W.mid : SKELETON_W.short}`} />
                  </div>
                ))}
              </div>
            ))}
          </SkeletonGroup>
        ) : isError ? (
          <div role="alert" className="flex flex-col items-start gap-3 py-6">
            <p className="text-[15px] leading-[1.5] text-fg-neutral-muted">불러오지 못했어요</p>
            <button type="button" onClick={() => meta.refetch()} className={BUTTON_SECONDARY}>
              다시 시도
            </button>
          </div>
        ) : groups.length === 0 && !showClear ? (
          <p role="status" className="py-6 text-[15px] leading-[1.5] text-fg-neutral-muted">
            검색 결과 없음
          </p>
        ) : (
          groups.map(({ college, departments }, i) => {
            const collegeOn = Boolean(onSelectCollege && selectedCollege === college);
            const collegeCount = counts?.[college];
            return (
              <section key={college} aria-labelledby={`${id}-${i}`} className="pt-4 first:pt-1">
                {onSelectCollege ? (
                  <h3 id={`${id}-${i}`} className="m-0">
                    <button
                      ref={collegeOn ? selectedRef : undefined}
                      type="button"
                      aria-pressed={collegeOn}
                      onClick={() => onSelectCollege(college)}
                      className={`-mx-3 flex min-h-11 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-2 text-start text-[13px] leading-[1.35] transition-[background-color,transform] duration-150 ease-out hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed motion-reduce:transition-none motion-reduce:active:scale-100 ${
                        collegeOn
                          ? "font-bold text-fg-neutral"
                          : "font-semibold text-fg-neutral-muted hover:text-fg-neutral"
                      }`}
                    >
                      <span className="min-w-0 flex-1">{college}</span>
                      <span className="flex shrink-0 items-center gap-2">
                        {typeof collegeCount === "number" && (
                          <span
                            className={`text-[13px] tnum ${
                              collegeOn
                                ? "font-bold text-fg-neutral"
                                : collegeCount === 0
                                  ? "font-normal text-fg-neutral-subtle opacity-60"
                                  : "font-normal text-fg-neutral-subtle"
                            }`}
                          >
                            {collegeCount}
                          </span>
                        )}
                        {collegeOn && <Check size={16} weight="bold" aria-hidden className="shrink-0 text-fg-neutral" />}
                      </span>
                    </button>
                  </h3>
                ) : (
                  <h3
                    id={`${id}-${i}`}
                    className={second && !keyword && groups.length === 1 ? "sr-only" : "py-2 text-[13px] font-semibold leading-[1.35] text-fg-neutral-subtle"}
                  >
                    {college}
                  </h3>
                )}
                <div className="flex flex-col">
                  {departments.map((name) => {
                    const isDisabled = Boolean(disabledDepartment && name === disabledDepartment);
                    const on = !isDisabled && selected === name;
                    const count = counts?.[name];
                    return (
                      <button
                        key={name}
                        ref={on ? selectedRef : undefined}
                        type="button"
                        disabled={isDisabled}
                        aria-pressed={isDisabled ? undefined : on}
                        onClick={() => onSelect(name)}
                        className={`-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start text-[15px] leading-[1.4] transition-[background-color,transform] duration-150 ease-out motion-reduce:transition-none motion-reduce:active:scale-100 ${
                          isDisabled
                            ? "cursor-not-allowed text-fg-neutral-subtle opacity-50"
                            : on
                              ? "font-bold text-fg-neutral hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed"
                              : "font-normal text-fg-neutral hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed"
                        }`}
                      >
                        <span className="min-w-0 flex-1">
                          {shortName(name, college)}
                          {matchedTrack(name) && (
                            <span className="ms-2 text-[13px] font-normal text-fg-neutral-muted">{matchedTrack(name)}</span>
                          )}
                        </span>
                        {isDisabled ? (
                          <span className="shrink-0 text-[13px] font-normal text-fg-neutral-subtle">내 학과</span>
                        ) : (
                          <span className="flex shrink-0 items-center gap-2">
                            {typeof count === "number" && (
                              <span
                                className={`text-[13px] tnum ${
                                  on
                                    ? "font-bold text-fg-neutral"
                                    : count === 0
                                      ? "font-normal text-fg-neutral-subtle opacity-60"
                                      : "font-normal text-fg-neutral-subtle"
                                }`}
                              >
                                {count}
                              </span>
                            )}
                            {on && <Check size={18} weight="bold" aria-hidden className="shrink-0 text-fg-neutral" />}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </section>
            );
          })
        )}
      </div>
    </div>
  );
}
