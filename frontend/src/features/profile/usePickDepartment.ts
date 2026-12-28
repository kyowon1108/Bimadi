"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { api } from "@/shared/api/client";
import type { StudentProfile } from "@/shared/api/types";
import { NotAgreed, agreeBeforeStoring } from "@/features/terms/agreement";
import { useToast } from "@/shared/ui/Toast";
import { applySavedProfile } from "./profileSaved";

export interface PickDepartmentOptions {
  onDone?: (student: StudentProfile) => void;
}

interface PickVars {
  department: string;
  onDone?: (student: StudentProfile) => void;
}

/** 내 학과를 고르고 저장한다. 홈과 전체 공지의 올린 곳 고르기가 함께 쓴다. */
export function usePickDepartment() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: me } = useQuery({ queryKey: ["me"], queryFn: api.getMe });

  const mutation = useMutation({
    mutationFn: async ({ department }: PickVars) => {
      const current =
        qc.getQueryData<{ authenticated: boolean; student: StudentProfile | null }>(["me"]) ?? me;
      const secondDepartment = current?.student?.second_department.trim() ?? "";
      const agreed = await agreeBeforeStoring(qc, current?.student);
      return current?.student
        ? api.updateProfile(
            department === secondDepartment
              ? { department, second_department: "" }
              : { department },
          )
        : api.quickStart({ nickname: "광운 학우", department, grade: 0, agreed_terms: agreed });
    },
    onSuccess: ({ student: saved }, vars) => {
      applySavedProfile(qc, saved);
      vars.onDone?.(saved);
    },
    onError: (error, vars) => {
      if (error instanceof NotAgreed) return;
      toast("저장하지 못했어요.", {
        failed: true,
        action: { label: "다시 시도", onClick: () => mutation.mutate(vars) },
      });
    },
  });

  const mutate = mutation.mutate;
  const pick = useCallback(
    (department: string, options?: PickDepartmentOptions) => {
      mutate({ department, onDone: options?.onDone });
    },
    [mutate],
  );

  return { pick, isPending: mutation.isPending };
}
