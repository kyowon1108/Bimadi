"""마감 알림과 오류 알리기."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA256
from fastapi.testclient import TestClient

from app.adapters.push.web_push import (
    BadSubscription,
    PushResult,
    ServerIdentity,
    WebPushSender,
    check_subscription,
    encrypt,
    unb64url,
)
from app.domain.notice import DeadlineKind, DeadlineSpec
from app.domain.reminder import DueNotice, PushMessage, PushSubscription, compose
from app.domain.terms import TERMS_VERSION
from tests.support.notices import store_one as _notice
from tests.support.people import me, visit as _join
from tests.support.push import (
    AUTH,
    HOST,
    P256DH,
    FakeSender,
    device as _device,
    device_body as _body,
    remind_at as _at,
)


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": "admin"}


def _save(
    client: TestClient, uid: str, at: str = "2026-12-20T00:00:00+00:00", *, register: bool = True
) -> None:
    """찜하고 있는 마감을 모두 일정에 등록한다."""
    deadlines = client.get(f"/api/v1/notices/{uid}").json()["deadlines"]
    picks = [
        {"label": d["label"], "ends_at": d["ends_at"]} for d in deadlines if d["is_actionable"]
    ]
    sent = {"notice_id": uid, "deadlines": picks if register else None}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200
    with client.app.state.container.db.connection() as conn:
        conn.execute("UPDATE bookmarks SET created_at=? WHERE notice_id=?", (at, uid))


def test_the_message_is_locked_exactly_as_the_standard_says() -> None:
    secret = int.from_bytes(unb64url("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big")
    sealed = encrypt(
        b"When I grow up, I want to be a watermelon",
        _device(),
        sender=ec.derive_private_key(secret, ec.SECP256R1()),
        salt=unb64url("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert sealed == unb64url(
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIg"
        "Dll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVB"
        "St2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_the_push_server_can_check_who_we_are() -> None:
    identity = ServerIdentity("secret", "https://bimadi.example")
    assert identity.public_key == ServerIdentity("secret", "x").public_key
    assert identity.public_key != ServerIdentity("other", "x").public_key
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201)

    sender = WebPushSender(identity, transport=httpx.MockTransport(answer), now=lambda: 1000.0)
    assert sender.send(_device(), PushMessage("a", "b", "/", "t")) is PushResult.SENT
    token, key = seen[0].headers["Authorization"].removeprefix("vapid t=").split(", k=")
    head, claims, signature = token.split(".")
    told = json.loads(unb64url(claims))
    assert told["aud"] == "https://fcm.googleapis.com" and 1000 < told["exp"] <= 1000 + 86400
    raw = unb64url(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64url(key))
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(SHA256()))


@pytest.mark.parametrize(
    ("status", "result"),
    [(201, "sent"), (410, "gone"), (404, "gone"), (429, "failed"), (302, "failed")],
)
def test_answers_of_the_push_server(status: int, result: str) -> None:
    transport = httpx.MockTransport(
        lambda _r: httpx.Response(status, headers={"Location": "http://127.0.0.1/"})
    )
    sender = WebPushSender(ServerIdentity("s", "https://x.y"), transport=transport)
    assert sender.send(_device(), PushMessage("a", "b", "/", "t")) == result


@pytest.mark.parametrize(
    "url",
    [
        "http://fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "https://fcm.googleapis.com.evil.com/x",
        "https://evilpush.apple.com/x",
        "https://fcm.googleapis.com:8080/x",
        "https://a@fcm.googleapis.com/x",
        "https://evil.com\\@fcm.googleapis.com/x",
        "https://[bad/x",
        "https://nas.example.ts.net/x",
        "https://fcm.googleapis.com/fcm/send/a?1",
        "https://web.push.apple.com/a#1",
    ],
)
def test_the_server_only_writes_to_known_push_servers(url: str) -> None:
    with pytest.raises(BadSubscription):
        check_subscription(PushSubscription(url, P256DH, AUTH))


def test_known_push_servers_and_broken_keys() -> None:
    for host in ("web.push.apple.com", "updates.push.services.mozilla.com", "a.notify.windows.com"):
        check_subscription(PushSubscription(f"https://{host}/x", P256DH, AUTH))
    for key, auth in ((P256DH[:-4] + "AAAA", AUTH), ("A" * 87, AUTH), (P256DH, "A" * 24)):
        with pytest.raises(BadSubscription):
            check_subscription(PushSubscription(HOST, key, auth))


def test_turning_on_needs_a_person_and_a_delivered_push(
    client: TestClient, sender: FakeSender
) -> None:
    assert client.put("/api/v1/push/subscription", json=_body()).status_code == 401
    _join(client)
    sender.answer = PushResult.FAILED
    assert client.put("/api/v1/push/subscription", json=_body()).status_code == 502
    assert client.post("/api/v1/push/status", json={"endpoint": HOST + "a"}).json() == {"on": False}
    sender.answer = PushResult.SENT
    assert client.put("/api/v1/push/subscription", json=_body()).json() == {"on": True}
    assert client.put("/api/v1/push/subscription", json=_body()).json() == {"on": True}
    assert len(sender.sent) == 2  # 이미 켠 기기에는 켰다는 알림을 다시 보내지 않는다
    assert client.post("/api/v1/push/status", json={"endpoint": HOST + "a"}).json() == {"on": True}
    bad = _body() | {"endpoint": "https://127.0.0.1/admin"}
    assert client.put("/api/v1/push/subscription", json=bad).status_code == 400
    gone = client.request("DELETE", "/api/v1/push/subscription", json={"endpoint": HOST + "a"})
    assert gone.json() == {"on": False}
    assert client.post("/api/v1/push/status", json={"endpoint": HOST + "a"}).json() == {"on": False}


def test_a_stranger_cannot_turn_off_my_device(client: TestClient, sender: FakeSender) -> None:
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    me = client.cookies.get("bimadi_session")
    client.cookies.clear()
    _join(client)
    client.request("DELETE", "/api/v1/push/subscription", json={"endpoint": HOST + "a"})
    client.cookies.clear()
    client.cookies.set("bimadi_session", me)
    assert client.post("/api/v1/push/status", json={"endpoint": HOST + "a"}).json() == {"on": True}


def test_reminds_three_days_and_one_day_before_once_each(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    sender.sent.clear()
    _save(client, "n1")
    assert _at(client, monkeypatch, "2027-01-03T10:00") == 0
    assert _at(client, monkeypatch, "2027-01-04T08:59") == 0  # 이른 아침에는 보내지 않는다
    assert _at(client, monkeypatch, "2027-01-04T09:00") == 1
    assert _at(client, monkeypatch, "2027-01-04T12:00") == 0
    assert _at(client, monkeypatch, "2027-01-05T09:00") == 0
    assert _at(client, monkeypatch, "2027-01-06T21:00") == 0  # 밤에도 보내지 않는다
    assert _at(client, monkeypatch, "2027-01-06T09:30") == 1
    assert [m.title for _, m in sender.sent] == ["3일 뒤 마감", "내일 마감"]
    assert sender.sent[0][1].body == "국가장학금 1차 신청\n1월 7일 18:00까지"
    assert sender.sent[0][1].url == "/notice/?id=n1"


def test_a_rehearsal_shows_the_nearest_deadline_and_does_not_replace_the_real_one(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(
        client,
        ("n1", "국가장학금 1차 신청", "2027-01-07T18:00"),
        ("n2", "협성장학생 선발", "2027-01-20"),
    )
    container = client.app.state.container
    who = me(client)["id"]
    _at(client, monkeypatch, "2027-01-04T08:00")  # 알림을 보내지 않는 시각에도 볼 수 있다
    sender.sent.clear()
    assert container.reminders.rehearse(who) == [PushResult.SENT]
    message = sender.sent[0][1]
    assert (message.title, message.url) == ("3일 뒤 마감", "/notice/?id=n1")
    assert message.body == "국가장학금 1차 신청\n1월 7일 18:00까지"
    assert _at(client, monkeypatch, "2027-01-04T09:00") == 1
    assert container.reminders.rehearse("nobody") == []


def test_a_saved_but_unregistered_notice_is_told_once_the_day_before(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "n1", register=False)
    assert _at(client, monkeypatch, "2027-01-04T10:00") == 0
    assert _at(client, monkeypatch, "2027-01-06T10:00") == 1
    assert _at(client, monkeypatch, "2027-01-06T12:00") == 0


def test_papers_due_the_same_day_are_told_after_applying(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "영상 공모전", "2027-01-07T18:00")
    repo = client.app.state.container.notice_repo
    papers = DeadlineSpec("작품 제출", DeadlineKind.DOCUMENT, "2027-01-07T18:00")
    notice = repo.get_by_id("n1")
    repo.upsert_many([replace(notice, deadlines=(*notice.deadlines, papers))])
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "n1")
    done = {"key": "notice:n1", "step": "신청", "done": True}
    assert client.put("/api/v1/term/steps", json=done).status_code == 200
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1


def test_an_extended_deadline_is_announced_again(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "n1")
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-10T18:00")
    assert _at(client, monkeypatch, "2027-01-09T09:00") == 1


def test_what_is_not_reminded(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "applied", "이미 신청한 장학금", "2027-01-07T18:00")
    _notice(client, "event", "행사만 있는 특강", "2027-01-07T18:00", kind=DeadlineKind.EVENT)
    _notice(client, "today", "오늘 찜한 공모전", "2027-01-07T18:00")
    _notice(client, "unsaved", "찜하지 않은 공지", "2027-01-07T18:00")
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "applied")
    client.put("/api/v1/bookmarks/applied/applied", json={"applied": True})
    _save(client, "event")
    _save(client, "today", "2027-01-06T01:00:00+00:00")  # 한국 시각 오전 10시
    assert _at(client, monkeypatch, "2027-01-06T11:00") == 0


def test_a_failed_push_is_tried_again_and_a_dead_device_is_forgotten(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    student = _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "n1")
    sender.answer = PushResult.FAILED
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 0
    sender.answer = PushResult.SENT
    assert _at(client, monkeypatch, "2027-01-06T09:10") == 1
    _notice(client, "n2", "다른 장학금", "2027-01-08T18:00")
    _save(client, "n2")
    sender.answer = PushResult.GONE
    assert _at(client, monkeypatch, "2027-01-07T09:00") == 0
    assert client.app.state.container.reminders._devices.devices_of(student) == []


def test_several_deadlines_come_in_one_push() -> None:
    due = [
        DueNotice(str(i), f"공지 {i}", f"2027-01-0{7 if i else 5}T18:00", 3 if i else 1)
        for i in range(5)
    ]
    message = compose(list(reversed(due)))
    assert message.title == "곧 마감되는 공지 5건" and message.url == "/saved/"
    assert message.body.splitlines()[0] == "내일 공지 0"
    assert message.body.splitlines()[-1] == "외 2건"
    assert compose([DueNotice("1", "가", "2027-01-05", 1)]).body == "가\n1월 5일까지"


def test_leaving_forgets_devices_and_what_was_sent(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    _save(client, "n1")
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    client.delete("/api/v1/me")
    with client.app.state.container.db.connection() as conn:
        for table in ("push_subscriptions", "push_sent", "bookmarks"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_signing_in_keeps_the_device(client: TestClient, sender: FakeSender) -> None:
    container = client.app.state.container
    guest = container.student_repo.get_by_id(_join(client))
    client.put("/api/v1/push/subscription", json=_body())
    container.auth_service._kakao.exchange_code_and_fetch_profile = lambda _c, _uri: ("77", "이름")
    guest = container.auth_service.agree(guest, TERMS_VERSION)
    account, _token = container.auth_service.login_with_kakao_code("code", "", guest)
    assert [d.endpoint for d in container.reminders._devices.devices_of(account.id)] == [HOST + "a"]


@pytest.mark.today("2026-12-28")
def test_reports_keep_no_name_and_hide_phone_numbers(client: TestClient) -> None:
    _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    sent = {"notice_id": "n1", "kind": "deadline", "detail": "마감이 달라요 010-1234-5678"}
    assert client.post("/api/v1/reports", json=sent).status_code == 200
    assert client.post("/api/v1/reports", json={"kind": "other"}).status_code == 400
    assert client.post("/api/v1/reports", json={"notice_id": "없음"}).status_code == 404
    assert client.get("/api/v1/admin/reports").status_code == 404
    items = client.get("/api/v1/admin/reports", headers={"X-Admin-Token": "admin"}).json()["items"]
    assert len(items) == 1 and items[0]["title"] == "국가장학금 1차 신청"
    assert "1234" not in items[0]["detail"] and "student" not in json.dumps(items)
    assert client.app.state.container.reports.forget_old("2028-06-01") == 1


def _reminding(client: TestClient, *notices: tuple[str, str, str]) -> None:
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    for uid, title, ends_at in notices:
        _notice(client, uid, title, ends_at)
        _save(client, uid)


def test_a_corrected_time_is_not_a_new_deadline(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(client, ("n1", "국가장학금 1차 신청", "2027-01-07T17:00"))
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    for corrected in ("2027-01-07T18:00", "2027-01-07"):
        _notice(client, "n1", "국가장학금 1차 신청", corrected)
        assert _at(client, monkeypatch, "2027-01-06T12:00") == 0


def test_a_copy_on_another_board_is_the_same_notice(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "2027학년도 1학기 국가장학금 1차 신청 안내"
    _reminding(client, ("dept", title, ""))
    _notice(client, "main", title, "2027-01-07T18:00")
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    _notice(client, "dept", title, "2027-01-07T18:00")
    assert _at(client, monkeypatch, "2027-01-06T12:00") == 0


def test_only_the_device_that_failed_is_tried_again(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(client, ("n1", "국가장학금 1차 신청", "2027-01-07T18:00"))
    client.put("/api/v1/push/subscription", json=_body("b"))
    sender.sent.clear()
    sender.answers["b"] = PushResult.FAILED
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    sender.answers.clear()
    assert _at(client, monkeypatch, "2027-01-06T09:10") == 1
    assert sorted(name for name, _ in sender.sent) == ["a", "b", "b"]
    assert sender.keep_s == 14 * 3600 + 50 * 60  # 자정이 지나면 전하지 않는다


def test_an_unreachable_push_server_does_not_hold_everyone(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(8):
        client.cookies.clear()
        _join(client)
        client.put("/api/v1/push/subscription", json=_body(str(n)))
        _notice(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
        _save(client, "n1")
    sender.sent.clear()
    sender.answer = PushResult.FAILED
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 0
    assert len(sender.sent) == 5
    sender.answer = PushResult.SENT
    assert _at(client, monkeypatch, "2027-01-06T09:10") == 8


def test_turning_on_keeps_a_change_made_meanwhile(client: TestClient, sender: FakeSender) -> None:
    _join(client)

    class Slow(FakeSender):
        def send(self, *args, **kw) -> PushResult:
            client.put("/api/v1/me/profile", json={"department": "소프트웨어학부", "grade": 3})
            return PushResult.SENT

    client.app.state.container.reminders._sender = Slow()
    assert client.put("/api/v1/push/subscription", json=_body()).status_code == 200
    me = client.get("/api/v1/me").json()["student"]
    assert (me["department"], me["grade"]) == ("소프트웨어학부", 3)


def test_midnight_belongs_to_the_day_before(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(client, ("n1", "국가장학금 1차 신청", "2027-01-07T00:00"))
    sender.sent.clear()
    assert _at(client, monkeypatch, "2027-01-05T09:00") == 1
    assert sender.sent[0][1].title == "내일 마감"
    assert sender.sent[0][1].body.endswith("1월 7일 0시까지")
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 0


def test_an_objection_date_is_not_reminded(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(client, ("n1", "프론티어장학금 신청", "2026-12-14T17:00"))
    repo = client.app.state.container.notice_repo
    objection = DeadlineSpec(label="이의신청", kind=DeadlineKind.APPLY, ends_at="2027-01-07T17:00")
    notice = repo.get_by_id("n1")
    repo.upsert_many([replace(notice, deadlines=(*notice.deadlines, objection))])
    with client.app.state.container.db.connection() as conn:
        conn.execute(
            "UPDATE bookmarks SET selected_ends_at='2027-01-07T17:00', "
            "selected_deadline_label='이의신청'"
        )
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 0


def test_what_was_sent_is_forgotten_after_a_month(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reminding(client, ("n1", "국가장학금 1차 신청", "2027-01-07T18:00"))
    assert _at(client, monkeypatch, "2027-01-06T09:00") == 1
    container = client.app.state.container
    for day, left in (("2027-02-05", 1), ("2027-02-06", 0)):
        container._push.forget_old(day)
        with container.db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM push_sent").fetchone()[0] == left
