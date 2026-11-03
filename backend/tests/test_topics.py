import time

TOPIC = {"name": "Korean Peninsula", "instructions": "North/South Korea relations", "send_time": "08:00"}


def wait_for_run(client, run_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] not in ("queued", "running"):
            return run
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_create_list_update_delete(authed):
    res = authed.post("/api/topics", json=TOPIC)
    assert res.status_code == 201, res.text
    topic = res.json()
    assert topic["timezone"] == "Europe/Riga" and topic["cadence"] == "daily"
    assert topic["next_send_at"] and topic["next_research_at"]

    res = authed.patch(f"/api/topics/{topic['id']}", json={"cadence": "weekly", "weekday": 2})
    assert res.status_code == 200 and res.json()["weekday"] == 2

    assert [t["id"] for t in authed.get("/api/topics").json()] == [topic["id"]]
    assert authed.delete(f"/api/topics/{topic['id']}").status_code == 204
    assert authed.get(f"/api/topics/{topic['id']}").status_code == 404


def test_validation(authed):
    assert authed.post("/api/topics", json={**TOPIC, "cadence": "weekly"}).status_code == 422
    assert authed.post("/api/topics", json={**TOPIC, "send_time": "25:00"}).status_code == 422
    assert authed.post("/api/topics", json={**TOPIC, "timezone": "Mars/Base"}).status_code == 422
    assert authed.post("/api/topics", json={**TOPIC, "name": "   "}).status_code == 422
    tid = authed.post("/api/topics", json=TOPIC).json()["id"]
    assert authed.patch(f"/api/topics/{tid}", json={"cadence": "weekly"}).status_code == 422
    assert authed.patch(f"/api/topics/{tid}", json={"name": None}).status_code == 422


def test_daily_clears_weekday(authed):
    tid = authed.post("/api/topics", json={**TOPIC, "cadence": "weekly", "weekday": 3}).json()["id"]
    assert authed.patch(f"/api/topics/{tid}", json={"cadence": "daily"}).json()["weekday"] is None


def test_run_now(authed):
    tid = authed.post("/api/topics", json=TOPIC).json()["id"]
    res = authed.post(f"/api/topics/{tid}/run")
    assert res.status_code == 202
    run = res.json()
    assert run["trigger"] == "manual"
    # A second run while the first is active is refused.
    assert authed.post(f"/api/topics/{tid}/run").status_code == 409

    finished = wait_for_run(authed, run["id"])
    assert finished["status"] == "succeeded" and finished["stage"] == "test" and finished["attempts"] == 1
    assert authed.get(f"/api/topics/{tid}").json()["last_run"]["id"] == run["id"]


def test_manual_topic_has_no_next_report_but_can_run(authed):
    res = authed.post("/api/topics", json={"name": "On demand", "instructions": "x", "cadence": "manual",
                                           "weekday": 3, "send_time": "08:00"})
    assert res.status_code == 201
    body = res.json()
    assert body["cadence"] == "manual" and body["weekday"] is None and body["next_send_at"] is None
    assert authed.post(f"/api/topics/{body['id']}/run").status_code == 202
