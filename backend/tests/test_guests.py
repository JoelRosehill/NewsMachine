"""Guests: a link per shared topic, read-only, and only the topics they were let into."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from newsmachine.core.models import Topic

from .test_reports import seed

TOPIC_BODY = {"name": "Second", "instructions": "x", "send_time": "08:00", "timezone": "UTC"}


def topic_id_of(client: TestClient, name: str = "Korea") -> int:
    with client.app.state.db.session() as session:
        return session.scalar(select(Topic.id).where(Topic.name == name))


def share(client: TestClient, topic_id: int, shared: bool = True) -> dict:
    return client.patch(f"/api/topics/{topic_id}", json={"shared": shared}).json()


def join(owner: TestClient, url: str) -> TestClient:
    guest = TestClient(owner.app)
    res = guest.get(url, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/"
    return guest


def guest_client(owner: TestClient, topic_id: int) -> TestClient:
    return join(owner, owner.get(f"/api/topics/{topic_id}/guest-link").json()["url"])


def test_topic_link_is_stable_and_lets_many_guests_into_that_topic(authed):
    rid = seed(authed)
    topic_id = topic_id_of(authed)
    assert share(authed, topic_id)["shared"] is True

    first = authed.get(f"/api/topics/{topic_id}/guest-link").json()
    assert first["url"].startswith("/guest/") and first["guests"] == 0 and first["shared"] is True
    assert authed.get(f"/api/topics/{topic_id}/guest-link").json()["url"] == first["url"]

    one, two = guest_client(authed, topic_id), guest_client(authed, topic_id)
    assert one.get("/api/auth/status").json()["role"] == "guest"
    assert two.get("/api/auth/status").json()["role"] == "guest"
    assert authed.get(f"/api/topics/{topic_id}/guest-link").json()["guests"] == 2

    [topic] = one.get("/api/topics").json()
    assert topic["id"] == topic_id and topic["instructions"] == ""
    assert [r["id"] for r in one.get("/api/reports").json()] == [rid]
    assert one.get(f"/api/reports/{rid}").status_code == 200
    assert one.get(f"/api/reports/{rid}/markdown").status_code == 200
    assert one.get(f"/api/topics/{topic_id}/stories").status_code == 200


def test_guest_reads_only_the_topic_whose_link_they_opened(authed):
    rid = seed(authed)
    first = topic_id_of(authed)
    second = authed.post("/api/topics", json={**TOPIC_BODY, "shared": True}).json()["id"]
    share(authed, first)

    guest = guest_client(authed, first)
    assert [t["id"] for t in guest.get("/api/topics").json()] == [first]
    assert [r["topic_id"] for r in guest.get("/api/reports").json()] == [first]
    assert guest.get(f"/api/topics/{second}").status_code == 404
    assert guest.get(f"/api/topics/{second}/stories").status_code == 404
    assert guest.get(f"/api/reports/{rid}").status_code == 200

    for method, path, body in [
        ("patch", f"/api/topics/{first}", {"shared": False}), ("post", f"/api/topics/{first}/run", None),
        ("get", f"/api/topics/{first}/guest-link", None), ("delete", f"/api/topics/{first}/guests", None),
        ("delete", f"/api/reports/{rid}", None), ("patch", f"/api/reports/{rid}", {"read": True}),
        ("post", f"/api/reports/{rid}/share", {"story_key": None}),
        ("get", "/api/costs", None), ("get", "/api/devices", None), ("get", "/api/guests/link", None),
        ("get", "/api/auth/code", None), ("get", "/api/runs", None), ("post", "/api/topics", {"name": "x"}),
    ]:
        res = getattr(guest, method)(path, json=body) if body is not None else getattr(guest, method)(path)
        assert res.status_code == 403, (method, path)


def test_unsharing_hides_the_topic_but_keeps_the_link_and_access(authed):
    seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    guest = guest_client(authed, topic_id)
    assert len(guest.get("/api/topics").json()) == 1

    share(authed, topic_id, shared=False)
    assert guest.get("/api/topics").json() == []
    assert guest.get("/api/reports").json() == []
    assert guest.get(f"/api/topics/{topic_id}").status_code == 404
    assert guest.get(f"/api/topics/{topic_id}/stories").status_code == 404

    share(authed, topic_id)
    assert len(guest.get("/api/topics").json()) == 1  # the same link and access still work


def test_rotating_a_link_revokes_its_guests_and_kills_the_old_link(authed):
    seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    old = authed.get(f"/api/topics/{topic_id}/guest-link").json()["url"]
    guest = join(authed, old)

    new = authed.post(f"/api/topics/{topic_id}/guest-link").json()["url"]
    assert new != old
    assert guest.get("/api/topics").status_code == 401  # the only guest left with no topic is revoked
    assert TestClient(authed.app).get(old, follow_redirects=False).headers["location"] == "/unlock?link=guest"

    fresh = join(authed, new)
    assert [t["id"] for t in fresh.get("/api/topics").json()] == [topic_id]
    assert authed.get(f"/api/topics/{topic_id}/guest-link").json()["guests"] == 1


def test_removing_topic_guests_revokes_them_and_leaves_the_owner(authed):
    seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    guest = guest_client(authed, topic_id)

    assert authed.delete(f"/api/topics/{topic_id}/guests").status_code == 204
    assert guest.get("/api/topics").status_code == 401
    assert authed.get("/api/topics").status_code == 200


def test_guest_can_follow_topic_notifications_and_push(authed):
    seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    guest = guest_client(authed, topic_id)

    assert guest.get("/api/guests/topics").json() == [{"id": topic_id, "name": "Korea", "notify": False}]
    assert guest.put(f"/api/guests/topics/{topic_id}/notify", json={"notify": True}).status_code == 204
    assert guest.get("/api/guests/topics").json()[0]["notify"] is True
    assert guest.put("/api/guests/topics/999/notify", json={"notify": True}).status_code == 404

    assert guest.get("/api/push/key").status_code == 200
    assert guest.get("/api/push/subscriptions").json() == []
    sub = guest.post("/api/push/subscriptions", json={
        "endpoint": "https://web.push.apple.com/guest", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}})
    assert sub.status_code == 200
    assert guest.post("/api/push/test").status_code == 202
    assert guest.delete(f"/api/push/subscriptions/{sub.json()['id']}").status_code == 204


def test_unknown_or_unshared_links_redirect_and_global_guest_links_are_gone(authed, client):
    seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    url = authed.get(f"/api/topics/{topic_id}/guest-link").json()["url"]

    assert client.get("/guest/" + "x" * 24, follow_redirects=False).headers["location"] == "/unlock?link=guest"
    assert client.get(url, follow_redirects=False).status_code == 303  # a shared topic works

    share(authed, topic_id, shared=False)
    assert TestClient(authed.app).get(url, follow_redirects=False).headers["location"] == "/unlock?link=guest"
    assert authed.get("/api/guests/link").status_code == 404
    assert authed.post("/api/guests/link").status_code == 405  # the route that used to exist is gone
    assert authed.delete("/api/guests").status_code == 405


def test_home_screen_link_from_a_guest_makes_another_guest_with_the_same_topics(authed):
    rid = seed(authed)
    topic_id = topic_id_of(authed)
    share(authed, topic_id)
    guest = guest_client(authed, topic_id)

    token = guest.post("/api/auth/pair").json()["token"]
    app = TestClient(authed.app)
    assert app.get(f"/pair/{token}", follow_redirects=False).headers["location"] == "/?welcome=1"
    assert app.get("/api/auth/status").json()["role"] == "guest"
    assert app.get(f"/api/reports/{rid}").status_code == 200
    assert app.get("/api/costs").status_code == 403 and app.get("/api/auth/code").status_code == 403


def test_home_screen_link_stops_working_once_its_guest_is_signed_out(authed):
    topic_id = topic_id_of(authed) if seed(authed) else None
    share(authed, topic_id)
    guest = guest_client(authed, topic_id)
    token = guest.post("/api/auth/pair").json()["token"]
    assert guest.post("/api/auth/logout").status_code == 204
    app = TestClient(authed.app)
    assert app.get(f"/pair/{token}", follow_redirects=False).headers["location"] == "/unlock?link=expired"
    assert app.get("/api/auth/status").json()["authenticated"] is False
