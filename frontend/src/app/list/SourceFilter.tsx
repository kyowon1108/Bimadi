"use client";

import { CaretDown, Check } from "@phosphor-icons/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { DepartmentList } from "@/features/profile/DepartmentList";
import { usePickDepartment } from "@/features/profile/usePickDepartment";
import type { NoticeScope, NoticeSourcesResponse, StudentProfile } from "@/shared/api/types";
import { Sheet } from "@/shared/ui/Sheet";
import { buildSourceMaps } from "./listParams";

type PickerMode =
  | { kind: "source" }
  | { kind: "pick-mine"; targetScope: "dept" | "college" }
  | null;

const DESKTOP_POPOVER_WIDTH = 344;

function triggerLabel(
  scope: NoticeScope,
  department: string,
  myDepartment: string,
  mySecondDepartment: string,
  myCollege: string,
  mySecondCollege: string,
): string {
  if (scope === "all") return "학과별";
  if (scope === "hq") return "학교 본부";
  if (scope === "dept") {
    const sole =
      myDepartment && !mySecondDepartment
        ? myDepartment
        : !myDepartment && mySecondDepartment
          ? mySecondDepartment
          : "";
    return department || sole || "우리 학과";
  }
  const soleCollege =
    myCollege && !mySecondCollege
      ? myCollege
      : !myCollege && mySecondCollege
        ? mySecondCollege
        : "";
  return department || soleCollege || "우리 단과대";
}

/**
 * 전체 공지 거르기 맨 앞 `학과별 ▾` 단추 하나.
 * 폰은 아래 시트, 데스크톱(768px부터)은 누른 자리 옆 작은 창에
 * 전체, 우리 학과, 우리 단과대, 학교 본부와 단과대별 학과 목록을 함께 연다.
 */
export function SourceFilter({
  scope,
  department,
  student,
  sources,
  onChange,
}: {
  scope: NoticeScope;
  department: string;
  student: StudentProfile | null;
  sources: NoticeSourcesResponse | undefined;
  onChange: (nextScope: NoticeScope, nextDepartment: string) => void;
}) {
  const { pick, isPending: pickingDept } = usePickDepartment();
  const [picker, setPicker] = useState<PickerMode>(null);
  const [desktopPopover, setDesktopPopover] = useState(false);
  const [alignRight, setAlignRight] = useState(false);

  const wrapRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const myDepartment = student?.department.trim() ?? "";
  const mySecondDepartment = student?.second_department.trim() ?? "";
  const myCollege = student?.college.trim() ?? "";
  const mySecondCollege = student?.second_college.trim() ?? "";
  const hasMyDepartment = Boolean(myDepartment || mySecondDepartment);

  const { colleges: sourceColleges, counts } = useMemo(() => buildSourceMaps(sources), [sources]);
  const active = scope !== "all";
  const label = triggerLabel(
    scope,
    department,
    myDepartment,
    mySecondDepartment,
    myCollege,
    mySecondCollege,
  );

  const closePicker = (restoreFocus = false) => {
    setPicker(null);
    setDesktopPopover(false);
    if (restoreFocus) triggerRef.current?.focus({ preventScroll: true });
  };

  const togglePicker = () => {
    const isDesktop = window.matchMedia("(min-width: 768px)").matches;
    if (isDesktop) {
      if (picker && desktopPopover) {
        closePicker(false);
        return;
      }
      const rect = triggerRef.current?.getBoundingClientRect();
      setAlignRight(Boolean(rect && rect.left + DESKTOP_POPOVER_WIDTH > window.innerWidth - 16));
      setPicker({ kind: "source" });
      setDesktopPopover(true);
    } else {
      setDesktopPopover(false);
      setPicker({ kind: "source" });
    }
  };

  useEffect(() => {
    if (!desktopPopover || !picker) return;
    popoverRef.current?.focus({ preventScroll: true });

    const onPointerDown = (e: PointerEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) closePicker(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        closePicker(true);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [desktopPopover, picker]);

  const handleSelectQuickScope = (nextScope: NoticeScope) => {
    if ((nextScope === "dept" || nextScope === "college") && !hasMyDepartment) {
      setPicker({ kind: "pick-mine", targetScope: nextScope });
      return;
    }
    closePicker(desktopPopover);
    onChange(nextScope, "");
  };

  const handleSelectDepartment = (picked: string) => {
    closePicker(desktopPopover);
    const isSoleMine = Boolean(myDepartment) && !mySecondDepartment && picked === myDepartment;
    onChange("dept", isSoleMine ? "" : picked);
  };

  const handleSelectCollege = (picked: string) => {
    closePicker(desktopPopover);
    const isSoleMine = Boolean(myCollege) && !mySecondCollege && picked === myCollege;
    onChange("college", isSoleMine ? "" : picked);
  };

  const handlePickMyDepartment = (picked: string, targetScope: "dept" | "college") => {
    closePicker(desktopPopover);
    pick(picked, {
      onDone: () => {
        if (!mountedRef.current || !/^\/(list|search)\/?$/.test(window.location.pathname)) return;
        onChange(targetScope, "");
      },
    });
  };

  const quickOptions: { id: NoticeScope; label: string; count?: number; selected: boolean }[] = [
    { id: "all", label: "전체", selected: scope === "all" },
    {
      id: "dept",
      label: "우리 학과",
      count: sources?.mine?.total,
      selected: scope === "dept" && !department,
    },
    {
      id: "college",
      label: "우리 단과대",
      count: sources?.my_college?.total,
      selected: scope === "college" && !department,
    },
    { id: "hq", label: "학교 본부", selected: scope === "hq" },
  ];

  const quickSlot = (
    <div className="flex flex-col pt-1">
      {quickOptions.map((opt) => (
        <button
          key={opt.id}
          type="button"
          disabled={pickingDept}
          aria-pressed={opt.selected}
          onClick={() => handleSelectQuickScope(opt.id)}
          className={`-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start text-[16px] leading-[1.4] transition-[background-color,transform] duration-150 ease-out hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed disabled:opacity-50 motion-reduce:transition-none motion-reduce:active:scale-100 ${
            opt.selected ? "font-bold text-fg-neutral" : "font-normal text-fg-neutral"
          }`}
        >
          <span className="min-w-0 flex-1">{opt.label}</span>
          <span className="flex shrink-0 items-center gap-2">
            {typeof opt.count === "number" && opt.count > 0 && (
              <span
                className={`text-[13px] tnum ${
                  opt.selected ? "font-bold text-fg-neutral" : "font-normal text-fg-neutral-subtle"
                }`}
              >
                {opt.count}
              </span>
            )}
            {opt.selected && <Check size={18} weight="bold" aria-hidden className="shrink-0" />}
          </span>
        </button>
      ))}
    </div>
  );

  const pickerTitle = picker?.kind === "pick-mine" ? "내 학과" : "학과별 공지";

  const pickerBody =
    picker?.kind === "pick-mine" ? (
      <DepartmentList
        selected={myDepartment || null}
        onSelect={(name) => handlePickMyDepartment(name, picker.targetScope)}
      />
    ) : picker?.kind === "source" ? (
      <DepartmentList
        selected={scope === "dept" ? department || null : null}
        selectedCollege={scope === "college" ? department || null : null}
        onSelect={handleSelectDepartment}
        onSelectCollege={handleSelectCollege}
        counts={Object.keys(counts).length > 0 ? counts : undefined}
        colleges={Object.keys(sourceColleges).length > 0 ? sourceColleges : undefined}
        topSlot={quickSlot}
      />
    ) : null;

  return (
    <div ref={wrapRef} className="relative shrink-0">
      <button
        ref={triggerRef}
        type="button"
        disabled={pickingDept}
        aria-haspopup="dialog"
        aria-expanded={picker !== null}
        aria-label={active ? `학과별: ${label}` : label}
        onClick={togglePicker}
        className="pressable -ml-2 inline-flex min-h-11 min-w-11 items-center gap-1 whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] transition-colors duration-150 hover:bg-layer-fill disabled:opacity-50"
      >
        <span
          className={
            active
              ? "max-w-[108px] truncate font-bold text-fg-neutral min-[360px]:max-w-[144px] md:max-w-[200px]"
              : "font-semibold text-fg-neutral-muted"
          }
        >
          {label}
        </span>
        <CaretDown size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
      </button>

      {desktopPopover && picker && (
        <div
          ref={popoverRef}
          tabIndex={-1}
          role="dialog"
          aria-label={pickerTitle}
          className={`floating-surface absolute top-full z-40 mt-1.5 flex h-[min(480px,68dvh)] w-[344px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-[12px] border border-[var(--edge-card-hover)] pt-4 ${
            alignRight ? "right-0" : "left-0"
          }`}
        >
          {pickerBody}
        </div>
      )}

      <Sheet
        tall
        open={!desktopPopover && picker !== null}
        onClose={() => closePicker(false)}
        title={pickerTitle}
      >
        {pickerBody}
      </Sheet>
    </div>
  );
}
