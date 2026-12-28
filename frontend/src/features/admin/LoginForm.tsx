"use client";

import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { ApiError } from "@/shared/api/client";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { Logo } from "@/shared/ui/Logo";
import { adminApi } from "./adminApi";
import styles from "./admin.module.css";

function messageOf(error: Error): string {
  if (!(error instanceof ApiError)) return "연결하지 못했어요";
  return { 401: "토큰이 맞지 않아요", 429: "너무 많이 시도했어요. 잠시 뒤 다시 해 주세요" }[error.status] ?? `HTTP ${error.status}`;
}

/** 토큰은 이 칸에만 있다가 보내면 지운다. 다시 칠 일이 없게 브라우저의 비밀번호 저장은 쓸 수 있다. */
export function LoginForm({ onEnter }: { onEnter: () => void }) {
  const id = useId();
  const [token, setToken] = useState("");
  const enter = useMutation({
    mutationFn: () => adminApi.enter(token),
    onSuccess: () => {
      setToken("");
      onEnter();
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (token.trim()) enter.mutate();
  };
  return (
    <form onSubmit={submit} className={styles.login}>
      <h1 className={styles.brand}>
        <Logo size={28} named />
        <span className={styles.brandNote}>관리</span>
      </h1>
      <input type="text" name="username" autoComplete="username" value="bimadi-admin" readOnly hidden />
      <label>
        관리자 토큰
        <input
          type="password"
          name="password"
          autoComplete="current-password"
          aria-invalid={enter.isError}
          aria-describedby={enter.isError ? id : undefined}
          value={token}
          onChange={(e) => setToken(e.target.value)}
          className={styles.input}
        />
      </label>
      {enter.isError && (
        <p id={id} role="alert" className={styles.critical}>
          {messageOf(enter.error)}
        </p>
      )}
      <button type="submit" disabled={enter.isPending || !token.trim()} className={BUTTON_PRIMARY}>
        들어가기
      </button>
    </form>
  );
}
