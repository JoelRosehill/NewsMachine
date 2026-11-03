from newsmachine.core.security import CODE_ALPHABET, SESSION_COOKIE

from .conftest import read_code


def test_code_file_is_created_with_valid_code(client, settings):
    code = read_code(settings)
    assert len(code) == 4 and all(ch in CODE_ALPHABET for ch in code)


def test_locked_until_unlocked(client):
    assert client.get("/api/topics").status_code == 401
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/unlock"
    assert client.get("/unlock").status_code == 200
    assert client.get("/api/health").json() == {"ok": True}


def test_unlock_burns_code_and_issues_session(client, settings):
    code = read_code(settings)
    assert client.post("/api/auth/unlock", json={"code": "ZZZZ" if code != "ZZZZ" else "AAAA"}).status_code == 401

    res = client.post("/api/auth/unlock", json={"code": f" {code.lower()} "})
    assert res.status_code == 204
    cookie = res.cookies.get(SESSION_COOKIE)
    assert cookie and "httponly" in res.headers["set-cookie"].lower()

    assert read_code(settings) != code  # rotated for the next device
    assert client.get("/api/topics").status_code == 200
    assert client.get("/api/auth/status").json() == {"authenticated": True, "language": "lv", "role": "owner"}

    client.cookies.clear()
    assert client.post("/api/auth/unlock", json={"code": code}).status_code == 401


def test_rate_limit_after_five_failures(client, settings):
    good = read_code(settings)
    bad = "ZZZZ" if good != "ZZZZ" else "AAAA"
    for _ in range(5):
        assert client.post("/api/auth/unlock", json={"code": bad}).status_code == 401
    res = client.post("/api/auth/unlock", json={"code": good})
    assert res.status_code == 429 and int(res.headers["retry-after"]) > 0


def test_logout_and_revoke(authed):
    devices = authed.get("/api/devices").json()
    assert len(devices) == 1 and devices[0]["current"]
    assert authed.post("/api/auth/logout").status_code == 204
    assert authed.get("/api/topics").status_code == 401
