# 비마디 그림 자산

모든 그림은 `frontend/public/` 아래에 둔다. 코드나 SVG로 로고와 마스코트를 그리지 않는다. 바꿀 때는 이미지 생성으로 완성본을 만든다.

- 광운대 엠블럼, 비마상, 말, `KW` 글자를 넣지 않는다.
- 대나무, 잎, 고리 같은 이름 풀이 장식을 넣지 않는다.
- 로고는 크림슨 `#CC042E` 바탕에 흰색 한 획 `b`다. 다른 그림의 색은 버건디 `#B4223F`, 산호 빨강 `#F0555A`, 파랑 `#2F5BE0`, 금색 `#F5B82E`, 흰색 안에서 쓴다.

| 파일 | 쓰는 곳 |
| --- | --- |
| `brand/mark.webp` | 정사각형 로고. 상단바와 왼쪽 메뉴 (`shared/ui/Logo.tsx`) |
| `brand/mark-64.png`, `mark-192.png`, `mark-512.png` | 브라우저 탭, 홈 화면 아이콘 |
| `brand/mark-maskable-512.png`, `mark-apple.png` | 모서리를 기기가 깎는 아이콘 |
| `klas/*.webp` 21장 | 질문의 `방법`에 붙는 KLAS 메뉴. 이름과 학번이 없는 부분만 찍었다 |
| `og.png` (1200×630) | 링크 미리보기 |
| `mascot/{money,experience,academic,career,global,life}-{1~4}.webp` 24장 | 포스터가 없는 공지의 그림. 분류마다 네 장 |
| `mascot/{enroll,dorm,library,graduate,class,exchange}.webp` | 해마다 하는 일의 그림. 마스코트와 학교 건물 모형 |

로고는 이 정사각형 하나만 쓴다. 이름을 함께 보일 때는 옆에 본문 글꼴로 `비마디`를 적는다.

## 라이선스

이 저장소의 코드는 [MIT](LICENSE)지만 아래는 MIT가 아니다.

| 무엇 | 조건 |
| --- | --- |
| 마스코트 그림 `frontend/public/mascot/` 30장 모두 | 비마디에서만 쓴다. 다른 곳에 쓰거나 고쳐서 나눠 주지 못한다 |
| 로고 `frontend/public/brand/`와 로고가 든 `frontend/public/og.png` | 위와 같다. 비마디라는 이름과 로고로 다른 서비스를 만들지 못한다 |
| README의 화면 그림 `docs/screens/` | 비마디의 화면이다. 안에 든 마스코트와 학교 공지의 포스터는 각각의 조건을 따른다. 다시 쓰지 못한다 |
| KLAS 화면 그림 `frontend/public/klas/` | 화면의 권리는 광운대학교에 있다. 메뉴의 위치를 알려 주려고 일부만 찍은 것이다. 다시 쓰지 못한다 |
| 학교 공지와 규정에서 옮긴 글 `app/seed/`, `tests/fixtures/` | 글의 권리는 쓴 곳에 있다. MIT로 다시 쓸 수 있는 것은 자료를 다루는 코드뿐이다 |

이 저장소를 가져다 다른 서비스를 만들 때는 위의 그림을 빼고 자기 것으로 바꾼다.

글꼴 Pretendard는 저장소에 넣지 않고 jsDelivr에서 받는다. 라이선스는 SIL Open Font License 1.1이다.
