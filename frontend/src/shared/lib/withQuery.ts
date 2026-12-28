/** 조건이 있을 때만 `?`를 붙인다. `URLSearchParams.size`는 iOS 16과 옛 크롬에 없어 쓰지 않는다. */
export function withQuery(path: string, params: URLSearchParams): string {
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}
