# bimadi

광운대학교 비공식 공지 모아보기 서비스다. 학생이 휴대폰으로 신청할 것과 마감을 찾는다.
FastAPI 서버 하나가 API와 정적 화면(Next.js export)을 같이 내보낸다. DB는 SQLite 파일 하나다.
개발용 저장소에서는 이 문서 다음에 `docs/HANDOFF.md`를 읽는다. 분야마다 읽을 문서가 적혀 있다.

## 명령

- `script/setup`: 파이썬과 화면 의존성을 설치하고 화면을 빌드한다.
- `script/dev`: 개발 서버를 `PORT`(없으면 3000)에 띄운다. 상태는 `./data`에 남는다.
- `script/test`: 시험을 돌린다. 하나만: `script/test tests/test_ai.py::test_long_poster_is_split_without_losing_the_end`
  - 다른 날에도 통과하는지: `TEST_TODAY=2027-03-05 script/test`. 나눌 수를 정할 때는 `TEST_JOBS=3`을 준다.
  - 시험을 쓸 때는 `CONTRIBUTING.md`의 `시험`을 따른다. 함께 쓰는 것은 `tests/conftest.py`와 `tests/support/`에 있다.
- `script/check`: 형식, 정적 검사, 타입, 시험을 함께 돌린다. 배포 전 관문이다. 단계마다 걸린 시간을 적고, 떨어진 까닭은 맨 끝에 모은다. 화면은 이미지를 만들 때 한 번만 짓는다(`CI=1`이면 `script/setup`이 건너뛴다). 시험은 지어 둔 화면에 기대지 않는다.
- 형식을 고칠 때: `uv run ruff format .`
- 화면만 다시 빌드할 때: `npm --prefix frontend run build`

## 폴더

- `app/domain`: 공지, 마감, 순위 규칙. 외부에 기대지 않는다.
- `app/ports`: 바깥 연결의 모양. `app/adapters`가 구현한다(수집, AI, 카카오, DB).
- `app/services`: 화면이 부르는 기능. `app/api/app_factory.py`가 주소를 붙인다.
- `app/container.py`: 모든 객체를 여기서만 잇는다.
- `frontend/src/features`: 기능별 화면. `shared/ui`는 공용 부품이다.

## 끝났다고 말하기 전에

- `script/check`가 통과한다.
- `/healthz`가 200을 준다. 외부 서비스가 죽어도 200이어야 한다.
- 화면을 고쳤으면 390, 768, 1280px에서 라이트와 다크를 눈으로 본다.

## 규칙

- 화면은 `CONTRIBUTING.md`의 `화면`을 따른다. 개발용 저장소에서는 `DESIGN.md`까지 읽는다. **동작을 설명하는 문장, 부제, 방어 문구를 넣지 않는다.**
- 지어낸 공지나 날짜를 넣지 않는다. 시험용 예시는 `tests/` 안에만 둔다.
- 마감은 공지 본문, 첨부, 포스터에 적힌 것만 쓴다. `app/adapters/ai/grounding.py`가 원문에 없는 날짜를 버린다.
- AI의 답은 코드가 원문과 견준 뒤에만 쓴다. 버린 조건, 빈 갈래, 근거에 없는 날, 사라진 말은 관리자 의견함의 `다시 볼 공지`(`app/domain/notice_doubts.py`)에 모인다.
  - 지시문(`app/adapters/ai/prompts`)을 고치면 정답지로 옛것과 견주고, 맞던 사실이 사라지지 않는지 본다. 실제 공지의 말을 예시로 넣지 않는다. 점수가 부풀려진다.
  - 밖에서 미리 읽은 답은 `app/seed/readings.json`에 둔다. 이것도 원문과 견준 뒤에만 쓰이고, 원문이 바뀐 공지에는 쓰이지 않는다.
  - 공지 하나를 잘못 읽었으면 배포하지 않고 관리자 화면에서 다시 읽거나 고침을 넣는다(`app/services/notice_fixes.py`). 다시 읽히려고 공지 번호를 코드에 적지 않는다.
- AI 비용이 든다. 내용이 바뀐 공지만 분석하고 `AI_DAILY_CALL_CAP`을 넘기지 않는다.
  - 2027-01-05까지는 밀린 공지를 몰아서 읽는다(`app/config.py`의 `AI_BACKFILL_*`). 이날이 지나면 저절로 원래 한도로 돌아간다.
  - 한도를 다 써서 못 읽은 공지는 실패로 세지 않고 한도가 돌아오면 읽는다.
- 새 글은 9시~18시에 학교 본부 게시판을 10분, 학과와 부서 게시판을 30분마다 보고, 18시~23시에는 모두 한 시간에 한 번 본다. 그 밖의 시간에는 목록을 보지 않는다. 사용자가 정한 주기다(`domain/board_quiet.py`).
  - 본부 공지 목록은 `catch_up.py`만 본다. 20분마다 도는 수집(`sync_once`)은 빈 DB의 첫 수집이나 `catch_up` 없이 돌릴 때만 받는다.
  - 읽은 공지를 다시 보는 횟수는 서버마다 `politeness_gate.py`의 `LOOK_AGAIN_CAPS`에 있다. 본부는 하루 60번이다.
- 같은 학교 서버에는 1분에 한 번만 묻는다. 한 글에 딸린 파일만 3초 간격이다(`politeness_gate.py`의 `CatchUpGate`). 이 간격을 줄이거나 하루 한도를 늘리지 않고, 403이나 429가 오면 쉰다.
  - 하루 한도(`DEFAULT_DAILY_CAPS`)에는 정기 수집(`sync_once`)의 목록, 읽은 공지를 다시 보는 것, 이미 읽은 공지의 원문과 첨부와 그림을 다시 받는 것(`RereadGate`)을 센다. 자리가 없으면 목록은 그 차례를 거르고, 다시 받는 것은 다음 날로 미룬다.
  - 다시 받는 것의 예외는 하나다. 고침이 기다리는 공지의 원문과 첨부(`FixGate`)는 자리가 없거나 한도를 다 쓴 날에도 서버마다 하루 10개까지 받는다. 한 번에 공지 하나씩이고, 간격과 쉬는 규칙은 그대로다. 사용자가 정했다.
  - 새 글과 학교가 고친 글(`FirstReadGate`)은 세기만 하고 막지 않는다. 그래서 새 글이 아주 많은 날에는 본부 같은 서버가 한도를 넘을 수 있다.
  - `catch_up.py`의 게시판 목록과 지난 공지(`past_backfill.py`)는 간격만 지키고 세지 않는다. 규정(`rule_reader.py`, 하루 40번)과 방문자가 연 그림(하루 300장)은 서버마다 따로 센다.
- 규정으로 답하는 카드의 기준은 코드에 적지 않는다. `app/services/rule_reader.py`가 날마다 원문에서 읽고, 못 찾으면 답하지 않는다.
- 약관과 처리방침의 글은 `features/terms/termsText.ts`, `features/privacy/policyText.ts`에만 둔다. 저장하는 것이나 기간이 바뀌면 같은 커밋에서 처리방침과 시행일을 고친다.
- 학생의 정보를 처음 저장하는 길은 모두 `agreeBeforeStoring`을 지난다. 다시 동의를 받아야 할 때만 `app/domain/terms.py`와 `features/terms/version.ts`의 판을 함께 올린다.
- 개인 전화번호와 이메일은 저장하기 전에 `PiiRedactor`로 가린다. 학교 대표번호와 `kw.ac.kr` 메일은 남긴다.
- 의존성은 `uv add <이름>`으로 넣고 `uv.lock`을 함께 커밋한다.
- 상태는 `DATA_DIR`(배포에서는 `/data`) 아래에만 남긴다. 로그는 표준 출력으로 보낸다.
- 설정은 환경 변수로만 받는다. 새 변수는 `.env.example`에 이름만 적는다(`SYNC_ENABLED=false`만 값이 있다).
- `script/`의 이름과 `mise.toml`의 `[tasks]`는 바꾸지 않는다. `mise.toml`에 `[env]`, `[hooks]`를 넣지 않는다.
