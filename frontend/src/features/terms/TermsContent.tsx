"use client";

import { useSmartBack } from "@/shared/lib/navOrigin";
import { AppShell } from "@/shared/ui/AppShell";
import { LegalDocument } from "./LegalDocument";
import { TERMS_ARTICLES, TERMS_EFFECTIVE, TERMS_HIGHLIGHTS } from "./termsText";

export function TermsContent() {
  const goBack = useSmartBack("/me/");
  return (
    <AppShell variant="standard" title="이용약관" onBack={goBack}>
      <LegalDocument
        title="이용약관"
        effectiveDate={TERMS_EFFECTIVE}
        highlights={TERMS_HIGHLIGHTS}
        highlightColumns={4}
        highlightsLabel="주요 이용약관"
        articles={TERMS_ARTICLES}
        onBack={goBack}
      />
    </AppShell>
  );
}
