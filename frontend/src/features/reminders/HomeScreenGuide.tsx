"use client";

import { Export, House, PlusSquare } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/shared/api/client";
import { BUTTON_PRIMARY, BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { Sheet } from "@/shared/ui/Sheet";
import { useToast } from "@/shared/ui/Toast";
import { outsideUrl } from "./inApp";
import { pushSupport } from "./pushDevice";

/** 카카오톡이나 에브리타임 안에서는 알림을 켤 수 없다. 이 화면을 브라우저로 옮긴다. */
function OpenOutside({ open, onClose }: { open: boolean; onClose: () => void }) {
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast("주소를 복사했어요.");
    } catch {
      toast("주소를 복사하지 못했어요.", { failed: true });
    }
  };
  const outside = open ? outsideUrl(window.location.href) : "";
  return (
    <Sheet open={open} onClose={onClose} title="브라우저에서 알림 받기">
      <div className="flex flex-col gap-2.5 pb-2">
        {outside && (
          <a href={outside} className={`${BUTTON_PRIMARY} w-full pressable`}>
            브라우저로 열기
          </a>
        )}
        <button type="button" onClick={() => void copy()} className={`${outside ? BUTTON_SECONDARY : BUTTON_PRIMARY} w-full pressable`}>
          주소 복사
        </button>
      </div>
    </Sheet>
  );
}

export function HomeScreenGuide(props: { open: boolean; onClose: () => void }) {
  const [inApp, setInApp] = useState(false);
  useEffect(() => setInApp(pushSupport() === "in-app"), []);
  return inApp ? <OpenOutside {...props} /> : <IphoneGuide {...props} />;
}

/** 아이폰은 홈 화면에 추가한 앱에만 알림을 보낸다. 그 앱은 사파리의 손님 정보를 이어받지 못한다. */
function IphoneGuide({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data: me } = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: api.getMeta });
  const needsLogin = Boolean(meta?.kakao_configured && !me?.student?.is_kakao_linked);
  const steps = [
    { icon: Export, text: "공유 단추 누르기" },
    { icon: PlusSquare, text: "‘홈 화면에 추가’ 고르기" },
    {
      icon: House,
      text: needsLogin
        ? "홈 화면의 비마디에서 카카오로 로그인하고 알림 켜기"
        : "홈 화면의 비마디에서 로그인하고 알림 켜기",
    },
  ];
  return (
    <Sheet open={open} onClose={onClose} title="아이폰에서 알림 받기">
      <ol className="flex flex-col gap-4 pb-2">
        {steps.map(({ icon: Icon, text }, index) => (
          <li key={text} className="flex items-center gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[8px] bg-layer-fill text-fg-neutral">
              <Icon size={24} aria-hidden />
            </span>
            <span className="min-w-0 flex-1 break-keep text-[16px] font-normal leading-[1.4] text-fg-neutral">
              <span className="tnum">{index + 1}. </span>
              {text}
            </span>
          </li>
        ))}
      </ol>
    </Sheet>
  );
}
