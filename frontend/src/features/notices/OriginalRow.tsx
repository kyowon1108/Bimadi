import type { ReactNode } from "react";
import { isHttpUrl } from "@/features/questions/questionLinks";

/**
 * 지난 공지 한 줄. 원문이 남아 있으면 새 창으로 열고, 없으면 같은 모양의 글로 둔다.
 * 학교가 내용을 비운 공지는 서버가 주소를 비워 보낸다.
 */
export function OriginalRow({
  href,
  label,
  className,
  linkClassName,
  icon,
  children,
}: {
  href: string;
  /** 링크일 때 읽어 주는 이름. 줄의 글이 곧 이름이면 비운다 */
  label?: string;
  className: string;
  /** 누를 수 있을 때만 붙는 모양 */
  linkClassName: string;
  icon: ReactNode;
  children: ReactNode;
}) {
  if (!isHttpUrl(href)) return <div className={className}>{children}</div>;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label={label} className={`${className} ${linkClassName}`}>
      {children}
      {icon}
    </a>
  );
}
