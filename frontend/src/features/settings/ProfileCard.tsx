"use client";

import { CaretRight } from "@phosphor-icons/react";
import { mascot } from "@/features/notices/sources";
import type { StudentProfile } from "@/shared/api/types";
import type { Enrollment } from "@/shared/lib/profile";
import { MascotArt } from "@/shared/ui/MascotArt";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { profileDisplay } from "./profileMeta";

const PROFILE_STILL = mascot("life-1");
const FRAME = "-mx-3 flex min-h-[80px] w-[calc(100%+24px)] items-center gap-4 rounded-[12px] px-3 py-2 text-start";

function ProfileAvatar() {
  return (
    <span
      className="cover relative block size-16 shrink-0 overflow-hidden rounded-[12px]"
      style={{ backgroundColor: PROFILE_STILL.backdrop }}
    >
      <MascotArt src={PROFILE_STILL.src} />
    </span>
  );
}

/** 마이 프로필 한 덩어리. 누르면 내 정보 시트를 연다. */
export function ProfileCard({
  ready,
  loadFailed,
  student,
  department,
  secondDepartment,
  grade,
  enrollment,
  onOpen,
}: {
  ready: boolean;
  loadFailed: boolean;
  student: StudentProfile | null | undefined;
  department: string;
  secondDepartment: string;
  grade: number;
  enrollment: Enrollment;
  onOpen: () => void;
}) {
  if (!ready && !loadFailed) {
    return (
      <div className={FRAME}>
        <ProfileAvatar />
        <SkeletonGroup label="내 정보 불러오는 중" className="min-w-0 flex-1">
          <Skeleton className="h-6 w-32" />
          <Skeleton className="mt-2 h-3.5 w-24" />
        </SkeletonGroup>
      </div>
    );
  }

  const { primary, secondary } = profileDisplay({
    student,
    department,
    secondDepartment,
    grade,
    enrollment,
  });

  return (
    <button
      type="button"
      aria-haspopup="dialog"
      disabled={!ready}
      onClick={onOpen}
      className={`${FRAME} transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 disabled:pointer-events-none disabled:opacity-50 motion-reduce:transition-none`}
    >
      <ProfileAvatar />
      <span className="min-w-0 flex-1">
        <span className="block break-keep text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral [overflow-wrap:anywhere]">
          {primary}
        </span>
        {secondary.length > 0 && (
          <span className="mt-1 block break-keep text-[13px] leading-[1.45] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
            {secondary.map((parts) => (
              <MetaLine key={parts.join()} parts={parts} />
            ))}
          </span>
        )}
      </span>
      <CaretRight
        size={18}
        weight="bold"
        aria-hidden
        className="shrink-0 text-fg-neutral-subtle rtl:-scale-x-100"
      />
    </button>
  );
}
