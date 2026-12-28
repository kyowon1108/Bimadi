"use client";

import { reopen } from "@/shared/lib/reopen";

/** 화면의 틀까지 망가졌을 때. 공용 부품과 색 토큰에 기대지 않고 브라우저 기본색으로 그린다. */
export default function GlobalError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <html lang="ko" style={{ colorScheme: "light dark" }}>
      <body
        style={{
          minHeight: "100dvh",
          margin: 0,
          display: "grid",
          placeContent: "center",
          justifyItems: "center",
          gap: 16,
          fontFamily: "system-ui, sans-serif",
        }}
      >
        <title>비마디</title>
        <h1 style={{ margin: 0, fontSize: 18 }}>화면을 열지 못했어요</h1>
        <button
          type="button"
          onClick={() => reopen(error, reset)}
          style={{ minHeight: 44, padding: "0 20px", fontSize: 15 }}
        >
          다시 열기
        </button>
      </body>
    </html>
  );
}
