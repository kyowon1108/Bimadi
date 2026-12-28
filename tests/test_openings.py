"""`올라오면 알림`. 기다리던 공지가 올라오면 한 번만 알린다."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters.push.web_push import PushResult
from app.domain.opening import KEEP_DAYS, Opened, Watch, find_opened
from app.domain.series import PastNotice, series_key
from app.services.pauses import Switch
from tests.fixtures import build_sample_notices
from tests.support.notices import store_one
from tests.support.push import KST, FakeSender, device_body as _body

NAME = "문주장학재단 신규장학생 선발 안내"
URL = "/api/v1/upcoming/watches"


@pytest.fixture
def client(client: TestClient) -> TestClient:
    client.post("/api/v1/auth/quick-start", json={})
    container = client.app.state.container
    container.reminders._sender = container.openings._sender = FakeSender()
    day = datetime.now(KST).date() + timedelta(days=25)
    container.catch_up._past.add_all(
        [("kw-notice", _past(day - timedelta(days=365 * n))) for n in (1, 2, 3)]
    )
    return client


def _past(day: date) -> PastNotice:
    title = f"{day.year}학년도 {NAME}"
    return PastNotice(
        f"past-{day.year}",
        title,
        "학생복지팀",
        f"https://www.kw.ac.kr/{day.year}",
        day.isoformat(),
        series_key(title),
    )


def _upcoming_id(client: TestClient) -> str:
    items = client.get("/api/v1/notices/upcoming").json()["items"]
    return next(i["id"] for i in items if i["kind"] == "usual")


def _post(client: TestClient, title: str, notice_id: str = "new-1") -> None:
    today = datetime.now(KST).date().isoformat()
    notice = replace(build_sample_notices()[0], id=notice_id, title=title, posted_at=today)
    client.app.state.container.notice_repo.upsert_many([notice])


def _at(client: TestClient, hour: int, minute: int = 0) -> int:
    now = datetime.now(KST).replace(hour=hour, minute=minute)
    client.app.state.container.openings._now = lambda: now
    return client.app.state.container.openings.step()


def _wait_for_it(client: TestClient) -> str:
    upcoming = _upcoming_id(client)
    client.put("/api/v1/push/subscription", json=_body())
    assert client.put(f"{URL}/{upcoming}").json() == {"ids": [upcoming]}
    client.app.state.container.openings._sender.sent.clear()
    return upcoming


def test_tells_once_when_the_notice_comes(client: TestClient) -> None:
    _wait_for_it(client)
    sender = client.app.state.container.openings._sender
    assert _at(client, 10) == 0
    _post(client, f"2027학년도 {NAME}")
    assert _at(client, 10) == 1
    assert [(m.body, m.url) for _, m in sender.sent] == [
        (f"2027학년도 {NAME}", "/notice/?id=new-1")
    ]
    assert client.get(URL).json() == {"ids": []}
    assert _at(client, 11) == 0 and len(sender.sent) == 1


def test_does_not_wake_anyone_at_night(client: TestClient) -> None:
    _wait_for_it(client)
    _post(client, f"2027학년도 {NAME}")
    assert _at(client, 3) == 0
    assert _at(client, 8) == 1


def test_tries_again_later_when_the_push_server_is_down(client: TestClient) -> None:
    _wait_for_it(client)
    sender = client.app.state.container.openings._sender
    _post(client, f"2027학년도 {NAME}")
    sender.answer = PushResult.FAILED
    assert _at(client, 10) == 0
    assert len(client.app.state.container._watches.with_devices()) == 1
    assert _at(client, 10, 5) == 0 and len(sender.sent) == 1
    sender.answer = PushResult.SENT
    assert _at(client, 10, 45) == 1


def test_only_expected_notices_can_be_waited_for(client: TestClient) -> None:
    assert client.get(URL).json() == {"ids": []}
    assert client.put(f"{URL}/no-such-notice").status_code == 404
    upcoming = _upcoming_id(client)
    client.put(f"{URL}/{upcoming}")
    assert client.delete(f"{URL}/{upcoming}").json() == {"ids": []}


def test_waits_are_deleted_with_the_person_and_after_a_while(client: TestClient) -> None:
    container = client.app.state.container
    _wait_for_it(client)
    watch = container._watches.with_devices()[0]
    container._watches.forget_old((date.today() + timedelta(days=KEEP_DAYS + 2)).isoformat())
    assert container._watches.of(watch.student_id) == []
    container._watches.add(watch)
    container.student_repo.delete(watch.student_id)
    with container.db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM opening_watches").fetchone()[0] == 0


def test_a_waiting_guest_is_kept_until_the_wait_ends(client: TestClient) -> None:
    container = client.app.state.container
    _wait_for_it(client)
    watch = container._watches.with_devices()[0]
    later = {"guest_before": "2999-01-01", "member_before": "2000-01-01"}
    assert container.student_repo.delete_inactive(**later) == 0
    container._watches.remove(watch)
    assert container.student_repo.delete_inactive(**later) == 1


def test_one_notice_is_told_once_even_with_two_waits(client: TestClient) -> None:
    container = client.app.state.container
    _wait_for_it(client)
    watch = container._watches.with_devices()[0]
    container._watches.add(replace(watch, id="past-other"))
    _post(client, f"2027학년도 {NAME}")
    assert _at(client, 10) == 1
    assert len(container.openings._sender.sent) == 1
    assert container._watches.of(watch.student_id) == []


def test_the_bell_stays_on_when_the_past_notice_changes(client: TestClient) -> None:
    container = client.app.state.container
    upcoming = _wait_for_it(client)
    watch = container._watches.with_devices()[0]
    container._watches.remove(watch)
    container._watches.add(replace(watch, id="past-other"))
    assert client.get(URL).json() == {"ids": [upcoming]}
    client.put(f"{URL}/{upcoming}")
    assert len(container._watches.of(watch.student_id)) == 1
    assert client.delete(f"{URL}/{upcoming}").json() == {"ids": []}
    assert container._watches.of(watch.student_id) == []


def test_the_bell_is_off_without_a_device(client: TestClient) -> None:
    _wait_for_it(client)
    client.request("DELETE", "/api/v1/push/subscription", json={"endpoint": _body()["endpoint"]})
    assert client.get(URL).json() == {"ids": []}


def test_an_ad_is_not_the_notice(client: TestClient) -> None:
    _wait_for_it(client)
    repo = client.app.state.container.notice_repo
    today = datetime.now(KST).date().isoformat()
    ad = replace(
        build_sample_notices()[0],
        id="ad-1",
        title=f"2027학년도 {NAME}",
        posted_at=today,
        analysis_source="spam",
    )
    repo.upsert_many([ad])
    assert _at(client, 10) == 0


def test_a_failed_delete_does_not_repeat_the_alert(client: TestClient, monkeypatch) -> None:
    container = client.app.state.container
    _wait_for_it(client)
    _post(client, f"2027학년도 {NAME}")
    with monkeypatch.context() as patch:
        patch.setattr(container._watches, "remove", lambda _watch: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            _at(client, 10)
    _at(client, 11)
    assert len(container.openings._sender.sent) == 1


def test_waits_follow_a_guest_who_logs_in(client: TestClient) -> None:
    container = client.app.state.container
    upcoming = _wait_for_it(client)
    guest = container.student_repo.get_by_id(container._watches.with_devices()[0].student_id)
    member = replace(guest, id="stu-member", kakao_id="1")
    container.student_repo.save(member)
    container.auth_service._merge_guest(member, guest)
    assert [w.id for w in container._watches.of("stu-member")] == [upcoming]


def _watch(name: str, expected_on: str = "2027-01-10") -> Watch:
    return Watch("s", "p", series_key(name), "2026-12-27T10:00:00+09:00", expected_on, name)


def test_the_watch_remembers_last_years_title(client: TestClient) -> None:
    _wait_for_it(client)
    watch = client.app.state.container._watches.with_devices()[0]
    assert watch.title.endswith(NAME)


@pytest.mark.parametrize(
    ("waited", "posted"),
    [
        (
            "2026학년도 1학기 화도 및 동해장학금 1차 신청 안내",
            "2026학년도 2학기 화도 및 동해장학금 추가 신청 안내",
        ),
        (
            "2026학년도 1학기 국가장학금 2차 신청 안내",
            "2027학년도 1학기 국가장학금 1차 신청 안내(기간 연장)",
        ),
        (
            "2025학년도 하계계절학기 학점교류 안내",
            "2026학년도 동계 계절학기 학점교류 안내",
        ),
        (
            "2026년 하반기 군산시 학자금 대출 이자 지원 안내",
            "[익산시] 2026년 하반기 익산시 대학생 학자금 대출이자 지원 사업",
        ),
        (
            "2025-2 학습공동체 프로그램 모집",
            "2026-2 학습공동체 프로그램 선정팀 공지(광운탐구모임)",
        ),
        (
            "문주장학재단 신규장학생 선발 안내",
            "문주장학재단 신규장학생 장학금 지급 안내",
        ),
        (
            "[취업] [하나은행] 2026년 체험형 인턴 모집 (~6/19)",
            "[취업] [BGF로지스] 2027년 하계 체험형 인턴 모집 안내",
        ),
        ("[삼성전자 추가모집] 2026 체험형 인턴 모집", "[LG전자] 2027 체험형 인턴 모집"),
        ("[LG전자 모집기간 연장] 2026 체험형 인턴 모집", "[삼성전자] 2027 체험형 인턴 모집"),
    ],
)
def test_another_term_round_place_company_or_result_is_not_told(waited: str, posted: str) -> None:
    assert find_opened(_watch(waited), [Opened("a", posted, "2027-01-05")]) is None


@pytest.mark.parametrize(
    "posted",
    [
        "문주장학재단 신규장학생 선발 안내(기간 연장)",
        "문주장학재단 신규장학생 선발 안내(수정)",
    ],
)
def test_a_changed_application_post_is_told(posted: str) -> None:
    opened = Opened("a", posted, "2027-01-05")
    assert find_opened(_watch("문주장학재단 신규장학생 선발 안내"), [opened]) == opened


@pytest.mark.parametrize(
    "posted",
    [
        "[채용공고] [하나은행] 2027년 체험형 인턴 모집",
        "[전자공학과] 2027년 체험형 인턴 모집",
        "2027년 체험형 인턴 모집 (~6/19)",
    ],
)
def test_a_different_header_that_names_no_other_company_is_told(posted: str) -> None:
    opened = Opened("a", posted, "2027-01-05")
    assert find_opened(_watch("[취업] [하나은행] 2026년 체험형 인턴 모집"), [opened]) == opened


@pytest.mark.parametrize(
    ("waited", "posted"),
    [
        (
            "[모집기간연장] 2026 예비 소상공인 지원 사업 참여자 모집",
            "[강북창업지원센터] 2027 예비 소상공인 지원 사업 참여자 모집",
        ),
        (
            "[산학협력단] 실험실 창업 경진대회 참가 모집 안내(~11/23까지)",
            "[실험실특화형 창업선도대학] 2027년 실험실 창업경진대회 참가자 모집",
        ),
        ("[재공지] 2026 문주재단 장학생 모집", "[문주재단] 2027 문주재단 장학생 모집"),
        ("[추가모집] 2026 튜터링 튜터 모집", "[교수학습센터] 2027 튜터링 튜터 모집"),
        (
            "[강북청년창업마루] 2026년 강북창업지원센터 입주기업 모집",
            "[강북창업지원센터] 2027년 강북창업지원센터 입주기업 모집",
        ),
        ("[삼성전자 추가모집] 2026 체험형 인턴 모집", "[삼성전자] 2027 체험형 인턴 모집"),
        ("[접수 마감] 2026 체험형 인턴 모집", "[삼성전자] 2027 체험형 인턴 모집"),
    ],
)
def test_the_same_notice_under_another_header_is_told(waited: str, posted: str) -> None:
    opened = Opened("a", posted, "2027-01-05")
    assert find_opened(_watch(waited), [opened]) == opened


def test_only_this_years_post_counts() -> None:
    watch = _watch(NAME)
    long_ago = Opened("a", NAME, "2026-10-20")
    result = Opened("b", "문주장학재단 신규장학생 선발 결과 발표", "2027-01-05")
    other = Opened("c", "운해장학재단 장학생 선발 안내", "2027-01-05")
    yesterday = Opened("d", f"2027년 {NAME}", "2026-12-26")  # 올라왔지만 아직 읽지 못했던 것
    assert find_opened(watch, [long_ago, result, other]) is None
    assert find_opened(watch, [long_ago, result, other, yesterday]) == yesterday


@pytest.mark.parametrize(
    ("waited", "posted"),
    [
        (
            "인천인재평생교육진흥원 대학생 해외연수 장학생 모집",
            "[재단법인은평구민장학재단] 2026 대학생 해외연수 장학생 모집",
        ),
        ("디지털정부 영프론티어 과정 모집", "2026학년도 2학기 프론티어장학금 신청 안내"),
        (
            "인문사회융합인재양성사업단 근로장학생 모집",
            "인문사회융합인재양성사업단 학점 교류 안내(선문대)",
        ),
    ],
)
def test_a_similar_name_is_not_enough(waited: str, posted: str) -> None:
    assert find_opened(_watch(waited), [Opened("a", posted, "2027-01-05")]) is None


def _press(client: TestClient, paused: bool, day: int, hour: int) -> None:
    """오늘부터 `day`일 뒤의 그 시각에 알림을 멈추거나 다시 켠다."""
    at = datetime.now(KST).replace(hour=hour, minute=0) + timedelta(days=day)
    pauses = client.app.state.container.pauses
    pauses._now = lambda: at
    pauses.press(Switch.ALERTS, paused, "시험")


def test_what_came_while_alerts_were_stopped_is_told_once(client: TestClient) -> None:
    _wait_for_it(client)
    openings = client.app.state.container.openings
    _press(client, True, 0, 9)
    _post(client, f"2027학년도 {NAME}")
    assert _at(client, 10) == 0 and openings._sender.sent == []
    assert openings._watches.with_devices()
    _press(client, False, 0, 11)
    assert _at(client, 12) == 1
    assert _at(client, 13) == 0 and len(openings._sender.sent) == 1


def test_what_ended_while_alerts_were_stopped_is_not_told(client: TestClient) -> None:
    """다시 켰을 때 이미 신청할 수 없는 공지는 알리지 않고, 못 보낸 알림으로 세지도 않는다."""
    container = client.app.state.container
    _wait_for_it(client)
    _press(client, True, 0, 9)
    ends = (datetime.now(KST) + timedelta(days=1)).strftime("%Y-%m-%dT18:00")
    today = datetime.now(KST).date().isoformat()
    store_one(client, "new-1", f"2027학년도 {NAME}", ends, posted_at=today)
    assert [o.notice_id for _, o in _unsent(client)] == ["new-1"]
    _press(client, False, 2, 9)
    later = datetime.now(KST).replace(hour=10) + timedelta(days=2)
    container.openings._now = lambda: later
    assert container.openings.step() == 0 and container.openings._sender.sent == []
    assert _unsent(client) == []


def _unsent(client: TestClient) -> list[tuple[str, Opened]]:
    return list(client.app.state.container.openings.unsent())
