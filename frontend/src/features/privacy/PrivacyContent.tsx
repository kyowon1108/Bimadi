"use client";

import { LegalDocument } from "@/features/terms/LegalDocument";
import { useSmartBack } from "@/shared/lib/navOrigin";
import { AppShell } from "@/shared/ui/AppShell";
import {
  POLICY_ARTICLES,
  POLICY_EFFECTIVE,
  POLICY_HIGHLIGHTS,
  POLICY_INTRO,
} from "./policyText";

/** 개인정보 보호책임자 문의 메일. 새 파일에 중복 적지 않고 여기 한 곳에만 둔다. */
export const PRIVACY_CONTACT = "support@bimadi.app";

export function PrivacyContent() {
  const goBack = useSmartBack("/me/");
  return (
    <AppShell variant="standard" title="개인정보 처리방침" onBack={goBack}>
      <LegalDocument
        title="개인정보 처리방침"
        effectiveDate={POLICY_EFFECTIVE}
        highlights={POLICY_HIGHLIGHTS}
        highlightColumns={3}
        highlightsLabel="주요 개인정보 처리 표시"
        intro={POLICY_INTRO}
        articles={POLICY_ARTICLES}
        contactEmail={PRIVACY_CONTACT}
        contactArticleId="officer"
        onBack={goBack}
      />
    </AppShell>
  );
}
