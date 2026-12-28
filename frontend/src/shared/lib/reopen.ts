/** 새 판을 배포하면 열어 둔 화면이 찾던 옛 조각 파일이 없다. 그때는 새로고침해야 한다. */
function isStaleChunk(error: Error): boolean {
  return (
    error.name === "ChunkLoadError" ||
    /loading chunk|dynamically imported module|importing a module script failed/i.test(error.message)
  );
}

export function reopen(error: Error, reset: () => void): void {
  if (isStaleChunk(error)) window.location.reload();
  else reset();
}
