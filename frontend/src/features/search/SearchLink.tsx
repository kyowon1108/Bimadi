import Link from "next/link";
import { StaticSearchBox } from "./StaticSearchBox";

/** 누르면 찾는 화면(/search/)이 열리는 칸. 옛 목록 검색 주소가 넘어와도 /search/로 보낸다. */
export function SearchLink({
  href = "/search/",
  placeholder,
  className = "",
}: {
  href?: string;
  placeholder: string;
  className?: string;
}) {
  const target = !href || href.startsWith("/list/") ? "/search/" : href;
  return (
    <Link href={target} aria-label="검색" className={`block rounded-[8px] ${className}`}>
      <StaticSearchBox placeholder={placeholder} />
    </Link>
  );
}
