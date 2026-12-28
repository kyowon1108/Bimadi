"use client";

import { useState } from "react";

/**
 * 가로로 넓은 칸에 마스코트를 놓는다. 세로 그림을 칸에 꽉 채우면 머리가 잘리므로
 * 온몸이 보이는 크기로 가운데에 두고, 양옆은 같은 색 바탕으로 흐려 잇는다.
 * 바탕색은 부모가 `mascotColor`로 칠한다.
 */
export function MascotArt({ src }: { src: string }) {
  const [failed, setFailed] = useState("");
  if (failed === src) return null;
  return (
    <img
      src={src}
      alt=""
      decoding="async"
      onError={() => setFailed(src)}
      className="cover-poster mascot-wide pointer-events-none absolute left-1/2 top-1/2 aspect-[3/4] h-[134%] max-w-none select-none object-cover"
    />
  );
}
