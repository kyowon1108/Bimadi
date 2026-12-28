"use client";

import { CheckCircle } from "@phosphor-icons/react";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { api } from "@/shared/api/client";
import type { ReportKind } from "@/shared/api/types";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { Choice } from "@/shared/ui/Choice";
import { Field } from "@/shared/ui/Field";
import { Sheet } from "@/shared/ui/Sheet";

const KINDS: readonly { value: ReportKind; label: string }[] = [
  { value: "deadline", label: "마감" },
  { value: "benefit", label: "금액" },
  { value: "eligibility", label: "대상" },
  { value: "summary", label: "요약" },
  { value: "other", label: "기타" },
];
const MAX = 500;

/** 공지의 틀린 내용이나 서비스 의견을 받는다. 누가 보냈는지는 보내지 않는다. */
export function ReportSheet({
  open,
  onClose,
  noticeId = "",
}: {
  open: boolean;
  onClose: () => void;
  /** 비어 있으면 서비스 의견 */
  noticeId?: string;
}) {
  const id = useId();
  const [kind, setKind] = useState<ReportKind>("deadline");
  const [detail, setDetail] = useState("");
  const aboutNotice = Boolean(noticeId);

  useEffect(() => {
    setKind("deadline");
    setDetail("");
  }, [noticeId]);

  const send = useMutation({
    mutationFn: () =>
      api.sendReport({ notice_id: noticeId, kind: aboutNotice ? kind : "other", detail: detail.trim() }),
    onSuccess: () => setDetail(""),
  });
  const close = () => {
    send.reset();
    onClose();
  };

  return (
    <Sheet
      open={open}
      onClose={close}
      title={aboutNotice ? "틀린 내용 알리기" : "의견 보내기"}
      footer={
        send.isSuccess ? (
          <button
            type="button"
            onClick={close}
            className={`${BUTTON_PRIMARY} pressable w-full !rounded-[8px]`}
          >
            닫기
          </button>
        ) : (
          <>
            {send.isError && (
              <p role="alert" className="pb-2 text-sm font-medium leading-[1.4] text-fg-critical">
                보내지 못했어요
              </p>
            )}
            <button
              type="button"
              disabled={send.isPending || (!aboutNotice && !detail.trim())}
              onClick={() => send.mutate()}
              className={`${BUTTON_PRIMARY} pressable w-full !rounded-[8px]`}
            >
              보내기
            </button>
          </>
        )
      }
    >
      {send.isSuccess ? (
        <p
          role="status"
          className="flex flex-col items-center gap-3 py-10 text-[17px] font-bold leading-[1.4] text-fg-neutral"
        >
          <CheckCircle size={40} weight="fill" aria-hidden className="text-fg-brand" />잘 도착했어요
        </p>
      ) : (
        <div className="flex flex-col gap-6 pb-2">
          {aboutNotice && (
            <Field label="틀린 곳" labelId={`${id}-kind`}>
              <Choice shape="box" labelledBy={`${id}-kind`} options={KINDS} value={kind} onChange={setKind} />
            </Field>
          )}
          <Field label={aboutNotice ? "맞는 내용 (선택)" : "의견"} labelId={`${id}-detail`}>
            <textarea
              aria-labelledby={`${id}-detail`}
              value={detail}
              maxLength={MAX}
              rows={aboutNotice ? 3 : 5}
              onChange={(e) => setDetail(e.target.value)}
              className="w-full resize-none rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-4 py-3 text-base leading-[1.5] text-fg-neutral"
            />
          </Field>
        </div>
      )}
    </Sheet>
  );
}
