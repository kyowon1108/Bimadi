import { useLayoutEffect } from "react";

const SITE = "비마디";

/** 지금 보는 것의 이름을 탭에 적는다. 이름을 받기 전에는 그대로 두고, 나갈 때 그 화면의 제목으로 돌려놓는다. */
export function usePageTitle(name: string | undefined, screen = ""): void {
  const title = name?.trim() ? `${name.trim()} | ${SITE}` : "";
  const base = screen ? `${screen} | ${SITE}` : SITE;
  useLayoutEffect(() => {
    if (!title) return;
    const keep = () => {
      if (document.title !== title) document.title = title;
    };
    keep();
    // 화면 틀이 늦게 켜지면서 기본 제목으로 덮어쓰는 일이 있다
    const watcher = new MutationObserver(keep);
    watcher.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => {
      watcher.disconnect();
      // 다음 화면이 제 제목을 이미 적었으면 건드리지 않는다
      if (document.title === title) document.title = base;
    };
  }, [title, base]);
}
