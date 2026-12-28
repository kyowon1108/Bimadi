"use client";

import { useId, useMemo, useState } from "react";
import { GuideSteps } from "@/features/guide/GuideSteps";
import { KlasPreview } from "@/features/guide/KlasPreview";
import { KlasSheet } from "@/features/guide/KlasSheet";
import type { AnswerShapeStep } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { klasMenuById } from "../klasMenus";

/** 답 화면의 `방법`: 첫 KLAS 그림은 경로를 위에 적고 240px까지만 보이며 누르면 크게 열린다. */
export function AnswerStepsSection({ steps }: { steps: readonly AnswerShapeStep[] }) {
  const headingId = useId();
  const [openedKlasId, setOpenedKlasId] = useState<string | null>(null);

  const primaryKlas = useMemo(() => {
    for (const step of steps) {
      if (!step.klas) continue;
      const found = klasMenuById(step.klas);
      if (found) return found;
    }
    return null;
  }, [steps]);

  const listSteps = useMemo(
    () =>
      steps.map((step) => ({
        text: step.text,
        url: step.url,
        klas: primaryKlas && step.klas === primaryKlas.id ? "" : step.klas,
      })),
    [primaryKlas, steps],
  );

  const hasTextSteps = listSteps.some(
    (step) => Array.isArray(step.text) && step.text.some(([text]) => text.trim()),
  );

  if (!primaryKlas && !hasTextSteps) return null;

  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <SectionHead id={headingId} title="방법" />

      {primaryKlas && <KlasPreview menu={primaryKlas} onOpen={setOpenedKlasId} />}

      {hasTextSteps && <GuideSteps steps={listSteps} title="" />}

      <KlasSheet klasId={openedKlasId} onClose={() => setOpenedKlasId(null)} />
    </section>
  );
}
