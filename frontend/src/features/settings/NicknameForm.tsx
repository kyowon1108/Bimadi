"use client";

import { NotAgreed, agreeBeforeStoring } from "@/features/terms/agreement";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { api } from "@/shared/api/client";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { useToast } from "@/shared/ui/Toast";
import { DEFAULT_NICKNAME } from "./profileMeta";

type Me = Awaited<ReturnType<typeof api.getMe>>;

const NICKNAME_MAX = 10;
const PRESS_MOTION =
  "transition-[background-color,color,transform,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";

const countChars = (value: string) => Array.from(value).length;
const sliceChars = (value: string, max: number) => Array.from(value).slice(0, max).join("");

/** 내 정보 시트 안의 닉네임 고르기 화면. 카카오로 로그인했을 때만 쓴다. */
export function NicknameForm({
  currentNickname,
  onSaved,
}: {
  currentNickname: string;
  onSaved: () => void;
}) {
  const qc = useQueryClient();
  const uid = useId();
  const isDefault = !currentNickname || currentNickname === DEFAULT_NICKNAME;
  const [input, setInput] = useState(isDefault ? "" : currentNickname);
  const [error, setError] = useState<string | null>(null);
  const [keyboardInset, setKeyboardInset] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  const toast = useToast();
  // 저장이 늦는 사이 다른 화면으로 갔으면 여기에 적은 오류는 보이지 않는다
  const shownRef = useRef(true);
  useEffect(() => {
    shownRef.current = true;
    return () => {
      shownRef.current = false;
    };
  }, []);

  const mut = useMutation({
    mutationFn: async (nickname: string) => {
      await agreeBeforeStoring(qc, qc.getQueryData<Me>(["me"])?.student);
      return api.updateProfile({ nickname });
    },
    onSuccess: ({ student: saved }) => {
      qc.setQueryData<Me>(["me"], { authenticated: true, student: saved });
      qc.invalidateQueries({ queryKey: ["me"] });
      setError(null);
      onSaved();
    },
    onError: (error) => {
      if (error instanceof NotAgreed) return;
      if (shownRef.current) setError("저장하지 못했어요");
      else toast("닉네임을 저장하지 못했어요.", { failed: true });
    },
  });

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      const el = inputRef.current;
      // 화면 키보드를 쓰는 기기에서는 칸을 누를 때만 띄운다
      if (!el || !window.matchMedia("(hover: hover)").matches) return;
      el.focus({ preventScroll: true });
      const end = el.value.length;
      try {
        el.setSelectionRange(end, end);
      } catch {
        // ignore
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    if (window.matchMedia("(min-width: 768px)").matches) return;
    const vv = window.visualViewport;
    if (!vv) return;
    const updateInset = () => {
      const raw = Math.round(window.innerHeight - vv.height - vv.offsetTop);
      if (raw <= 80) return setKeyboardInset(0);
      setKeyboardInset(Math.min(raw, Math.max(0, Math.floor(window.innerHeight * 0.88 - 250))));
    };
    updateInset();
    vv.addEventListener("resize", updateInset);
    vv.addEventListener("scroll", updateInset);
    return () => {
      vv.removeEventListener("resize", updateInset);
      vv.removeEventListener("scroll", updateInset);
    };
  }, []);

  const trimmed = input.trim();
  const length = countChars(trimmed);
  const canSave = length >= 1 && length <= NICKNAME_MAX && trimmed !== currentNickname && !mut.isPending;

  const handleChange = (next: string) => {
    if (error) setError(null);
    if (!composingRef.current && countChars(next.trim()) > NICKNAME_MAX) {
      const leading = next.match(/^\s*/)?.[0] ?? "";
      setInput(leading + sliceChars(next.trimStart(), NICKNAME_MAX));
      return;
    }
    setInput(next);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!canSave) return;
    setError(null);
    mut.mutate(trimmed);
  };

  return (
    <form onSubmit={handleSubmit} noValidate>
      <div
        className={`flex min-h-[52px] w-full items-center gap-2 rounded-[8px] border bg-transparent px-4 transition-colors ${
          error
            ? "border-fg-critical focus-within:border-fg-critical focus-within:ring-1 focus-within:ring-fg-critical"
            : "border-stroke-neutral-weak focus-within:border-stroke-brand-solid focus-within:ring-1 focus-within:ring-stroke-brand-solid"
        }`}
      >
        <input
          ref={inputRef}
          type="text"
          autoComplete="nickname"
          enterKeyHint="done"
          aria-label="닉네임"
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${uid}-error` : undefined}
          value={input}
          disabled={mut.isPending}
          onChange={(e) => handleChange(e.target.value)}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={(e) => {
            composingRef.current = false;
            const val = e.currentTarget.value;
            if (countChars(val.trim()) > NICKNAME_MAX) {
              const leading = val.match(/^\s*/)?.[0] ?? "";
              setInput(leading + sliceChars(val.trimStart(), NICKNAME_MAX));
            }
          }}
          className="min-w-0 flex-1 bg-transparent py-3 text-[16px] leading-[1.4] text-fg-neutral placeholder:text-fg-neutral-muted !outline-none disabled:opacity-50"
        />
        <span
          className={`shrink-0 text-[13px] leading-[1.4] tnum ${
            length > NICKNAME_MAX ? "font-semibold text-fg-critical" : "text-fg-neutral-subtle"
          }`}
        >
          {`${length}/${NICKNAME_MAX}`}
        </span>
      </div>
      {error && (
        <p
          id={`${uid}-error`}
          role="alert"
          className="mt-2 text-[13px] font-semibold leading-[1.4] text-fg-critical"
        >
          {error}
        </p>
      )}
      <div className="mt-5">
        <button
          type="submit"
          disabled={!canSave}
          className={`${BUTTON_PRIMARY} w-full !font-bold ${PRESS_MOTION}`}
        >
          저장
        </button>
        {keyboardInset > 0 && <div aria-hidden style={{ height: keyboardInset }} />}
      </div>
    </form>
  );
}
