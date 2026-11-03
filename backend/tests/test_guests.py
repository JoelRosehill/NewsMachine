"""Guests: one lasting link for any number of people, read-only, shared topics only."""

from fastapi.testclient import TestClient

from newsmachine.core.models import Topic

from .test_reports import seed


def guest_client(owner: TestClient) -> TestClient:
    url = owner.get("/api/guests/link").json()["url"]
    guest = TestClient(owner.app)
    res = guest.get(url, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/"
    return guest


def test_link_lasts_and_lets_many_in(authed):
    first = authed.get("/api/guests/link").json()["url"]
    assert authed.get("/api/guests/link").json()["url"] == first
    one, two = guest_client(authed), guest_client(authed)
    assert one.get("/api/auth/status").json()["role"] == "guest"
    assert two.get("/api/auth/status").json()["role"] == "guest"
    assert authed.get("/api/guests/link").json()["guests"] == 2


def test_guest_sees_only_shared_topics_and_cannot_change_anything(authed):
    rid = seed(authed)
    db = authed.app.state.db
    with db.session() as session:
        topic_id = session.query(Topic).one().id
    guest = guest_client(authed)
    assert guest.get("/api/topics").json() == []
    assert guest.get("/api/reports").json() == []
    assert guest.get(f"/api/reports/{rid}").status_code == 404
    assert guest.get(f"/api/topics/{topic_id}/stories").status_code == 404

    assert authed.patch(f"/api/topics/{topic_id}", json={"shared": True}).json()["shared"] is True
    [topic] = guest.get("/api/topics").json()
    assert topic["instructions"] == ""
    assert [r["id"] for r in guest.get("/api/reports").json()] == [rid]
    assert guest.get(f"/api/reports/{rid}").status_code == 200
    assert guest.get(f"/api/reports/{rid}/markdown").status_code == 200

    for method, path, body in [
        ("patch", f"/api/topics/{topic_id}", {"shared": False}), ("post", f"/api/topics/{topic_id}/run", None),
        ("delete", f"/api/reports/{rid}", None), ("patch", f"/api/reports/{rid}", {"read": True}),
        ("get", "/api/costs", None), ("get", "/api/devices", None), ("get", "/api/guests/link", None),
        ("get", "/api/auth/code", None), ("get", "/api/runs", None), ("post", "/api/topics", {"name": "x"}),
    ]:
        res = getattr(guest, method)(path, json=body) if body is not None else getattr(guest, method)(path)
        assert res.status_code == 403, (method, path)


def test_new_link_stops_old_one_and_guests_can_be_removed(authed):
    old = authed.get("/api/guests/link").json()["url"]
    guest = guest_client(authed)
    new = authed.post("/api/guests/link").json()["url"]
    assert new != old
    late = TestClient(authed.app)
    assert late.get(old, follow_redirects=False).headers["location"] == "/unlock?link=guest"
    assert guest.get("/api/topics").status_code == 200  # already in: stays
    assert authed.delete("/api/guests").status_code == 204
    assert guest.get("/api/topics").status_code == 401
    assert authed.get("/api/topics").status_code == 200  # owners untouched
