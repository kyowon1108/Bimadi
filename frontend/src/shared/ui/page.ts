/** 모든 화면의 바깥 틀. 폭과 왼쪽 시작선이 화면마다 같아야 메뉴를 옮겨도 본문이 움직이지 않는다. */
export const PAGE = "mx-auto w-full max-w-[1200px]";
/** 좌우 여백까지 갖춘 틀. 가로로 넘기는 줄이 화면 끝까지 가야 하면 PAGE만 쓰고 줄마다 PAGE_X를 준다. */
export const PAGE_X = "px-5 md:px-10";
/** 글을 읽는 화면의 안쪽 폭. 왼쪽 시작선은 그대로 두고 오른쪽만 줄인다. */
export const PAGE_READ = "w-full max-w-[760px]";
