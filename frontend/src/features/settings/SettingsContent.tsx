"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { STATE_BUTTON } from "@/features/notices/StateMessage";
import { applySavedProfile } from "@/features/profile/profileSaved";
import { ReminderRow } from "@/features/reminders/ReminderRow";
import { useReminder } from "@/features/reminders/useReminder";
import { ReportSheet } from "@/features/reports/ReportSheet";
import { FirstSurvey } from "@/features/survey/FirstSurvey";
import { NotAgreed, agreeBeforeStoring } from "@/features/terms/agreement";
import { api } from "@/shared/api/client";
import { PAGE_READ } from "@/shared/ui/page";
import { useToast } from "@/shared/ui/Toast";
import { ProfileCard } from "./ProfileCard";
import { DEFAULT_NICKNAME, type ProfilePatch } from "./profileMeta";
import { ProfileSheet } from "./ProfileSheet";
import { SavedRow } from "./SavedRow";
import { UtilitySection } from "./UtilitySection";

type Me = Awaited<ReturnType<typeof api.getMe>>;

const PROFILE_MUTATION_KEY = ["profile"];

/** 마이 화면 본문. 내 정보, 알림, 찜한 공지, 카카오 로그인, 나머지 차례로 둔다. */
export function SettingsContent() {
  const qc = useQueryClient();
  const toast = useToast();
  const meQuery = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const metaQuery = useQuery({ queryKey: ["meta"], queryFn: api.getMeta });
  const reminder = useReminder();

  const student = meQuery.data?.student;
  const meta = metaQuery.data;
  const ready = Boolean(meQuery.data && meta);

  const [draft, setDraft] = useState<ProfilePatch>({});
  const [profileOpen, setProfileOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const handleSurveyOpenChange = useCallback(() => {}, []);

  const saveMut = useMutation({
    mutationKey: PROFILE_MUTATION_KEY,
    scope: { id: "profile" },
    mutationFn: async (patch: ProfilePatch) => {
      const current = qc.getQueryData<Me>(["me"])?.student;
      const agreed = await agreeBeforeStoring(qc, current);
      return current
        ? api.updateProfile(patch)
        : api.quickStart({
            nickname: DEFAULT_NICKNAME,
            department: patch.department ?? "",
            second_department: patch.second_department,
            enrollment: patch.enrollment,
            grade: patch.grade ?? 0,
            agreed_terms: agreed,
          });
    },
    onSuccess: ({ student: saved }) => {
      applySavedProfile(qc, saved);
    },
    onError: (error, patch) => {
      setDraft((prev) => {
        const next = { ...prev };
        for (const key of Object.keys(patch) as (keyof ProfilePatch)[]) {
          delete next[key];
        }
        return next;
      });
      if (!(error instanceof NotAgreed)) toast("저장하지 못했어요", { failed: true });
    },
    onSettled: () => {
      if (qc.isMutating({ mutationKey: PROFILE_MUTATION_KEY }) === 1) setDraft({});
    },
  });

  const save = (patch: ProfilePatch) => {
    setDraft((prev) => ({ ...prev, ...patch }));
    saveMut.mutate(patch);
  };

  const department = draft.department ?? student?.department ?? "";
  const secondDepartment = draft.second_department ?? student?.second_department ?? "";
  const grade = draft.grade ?? student?.grade ?? 0;
  const enrollment = draft.enrollment ?? student?.enrollment ?? "";

  const meFailed = meQuery.isError && !meQuery.data;
  const metaFailed = metaQuery.isError && !metaQuery.data;
  const loadFailed = meFailed || metaFailed;
  const retrying = (meFailed && meQuery.isFetching) || (metaFailed && metaQuery.isFetching);

  const retryLoad = () => {
    if (meFailed) void meQuery.refetch();
    if (metaFailed) void metaQuery.refetch();
  };

  return (
    <div className={`${PAGE_READ} flex flex-col gap-6`}>
      {loadFailed && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 border-b border-stroke-neutral-muted pb-4"
        >
          <span className="text-[15px] text-fg-neutral-muted">불러오지 못했어요</span>
          <button
            type="button"
            disabled={retrying}
            onClick={retryLoad}
            className={`${STATE_BUTTON} shrink-0 !text-[15px] disabled:opacity-50`}
          >
            다시 시도
          </button>
        </div>
      )}

      <ProfileCard
        ready={ready}
        loadFailed={loadFailed}
        student={student}
        department={department}
        secondDepartment={secondDepartment}
        grade={grade}
        enrollment={enrollment}
        onOpen={() => setProfileOpen(true)}
      />

      <div className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted">
        <ReminderRow reminder={reminder} />
        <SavedRow />
      </div>

      <UtilitySection
        ready={ready}
        loadFailed={loadFailed}
        student={student}
        kakaoConfigured={Boolean(meta?.kakao_configured)}
        onOpenReport={() => setReportOpen(true)}
        onResetLocal={() => {
          setProfileOpen(false);
          setDraft({});
        }}
      />

      <ProfileSheet
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        student={student}
        department={department}
        secondDepartment={secondDepartment}
        grade={grade}
        enrollment={enrollment}
        onSave={save}
      />

      <ReportSheet open={reportOpen} onClose={() => setReportOpen(false)} />
      <FirstSurvey requested={false} onOpenChange={handleSurveyOpenChange} />
    </div>
  );
}
