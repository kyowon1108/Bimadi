<div align="center">

<img src="frontend/public/brand/mark-192.png" width="76" alt="비마디 로고">

# 비마디

**광운대학교 공지에서 마감, 금액, 대상을 정리해 보여 주는 웹 서비스**

[bimadi.app](https://bimadi.app)

광운대학교가 운영하지 않는 비공식 서비스입니다.

<img src="docs/screens/hero.webp" width="900" alt="홈, 국가장학금 공지, 예정 공지, 일정 화면">

</div>

## 하는 일

- **공지**: 학교 본부, 학과, 부서 게시판 통합 목록. 마감, 금액, 대상 정리
- **찾기**: 공지, 자주 묻는 질문, 과거 공지를 한 번에 검색
- **예정 공지**: 매년 올라오는 공지의 예상 시기와 지난 공고
- **가이드**: 장학금, 수강신청, 휴학과 복학 절차
- **일정**: 등록한 마감과 이번 학기 할 일, 학사일정 달력, 마감 3일 전과 하루 전 알림

## 실행

Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22.18 이상이 필요합니다.

```bash
script/setup                    # 의존성 설치, 화면 빌드
SYNC_ENABLED=false script/dev   # http://127.0.0.1:3000
script/check                    # 형식, 타입, 시험
```

`SYNC_ENABLED=false`를 빼면 실행하자마자 학교 게시판을 읽습니다. 개발할 때는 붙여 주세요.

환경 변수는 [.env.example](.env.example)에 있습니다. API 키 없이도 실행됩니다.

## 구조

FastAPI 서버 하나가 API와 Next.js로 미리 빌드한 화면을 함께 제공합니다. 데이터는 SQLite에 저장합니다.

| 폴더 | 내용 |
| --- | --- |
| `app/domain` | 마감, 순위, 신청 조건의 규칙 |
| `app/services` | 화면이 쓰는 기능 |
| `app/adapters` | 게시판 수집, Claude, 카카오, SQLite |
| `app/api` | API와 요청 제한 |
| `app/seed` | 가이드와 확인해 둔 답 |
| `frontend/src/features` | 기능별 화면 |

## 학교 서버와 개인정보

- 로그인 없이 볼 수 있는 게시판만 읽습니다.
- 공지를 모을 때 같은 서버의 쪽은 1분에 한 번만 요청합니다. 한 글에 딸린 파일은 3초 간격입니다. 403이나 429를 받으면 쉽니다.
- 이미 읽은 공지를 다시 받는 횟수는 하루 한도 안으로 제한합니다. 잘못 읽어 바로잡는 공지만 서버마다 하루 10번까지 더 받을 수 있습니다.
- 공지에 적힌 개인 전화번호와 메일은 저장하기 전에 가립니다.
- 누가 무엇을 찾아봤는지 기록하지 않습니다.

저장하는 정보와 기간은 [개인정보 처리방침](https://bimadi.app/privacy/)에 있습니다.

## 기여와 라이선스

고치고 싶은 것이 있으면 [CONTRIBUTING.md](CONTRIBUTING.md)를 읽어 주세요.

코드는 [MIT 라이선스](LICENSE)입니다. 마스코트와 로고, 학교에서 가져온 자료는 MIT가 아니며 조건은 [ASSETS.md](ASSETS.md)에 있습니다.
