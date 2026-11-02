from newsmachine.core.models import Perspective, Report, Run, Topic


def seed(client):
    db = client.app.state.db
    with db.session() as session:
        topic = Topic(name="Korea", instructions="x", cadence="daily", send_time="08:00", timezone="UTC")
        session.add(topic)
        session.commit()
        run = Run(topic_id=topic.id, trigger="manual", status="succeeded")
        session.add(run)
        session.commit()
        report = Report(run_id=run.id, topic_id=topic.id, title="Missile test", tldr="It fired.",
                        markdown="Hello <script>alert(1)</script> **world** [[1]](https://x.example)",
                        data={"stories": [{}], "sources": [{}, {}], "coverage": {"countries": {"KR": 3, "KP": 1}}})
        session.add(report)
        session.commit()
        session.add(Perspective(report_id=report.id, story="Missile test", outlet_id="kcna", outlet_name="KCNA",
                                domain="kcna.kp", country="KP", region="east_asia", lat=39.0, lng=125.7,
                                ownership="state", reliability="low", language="en", url="http://kcna.kp/x",
                                headline="h", summary="Says it was a routine test.", stance="defiant"))
        session.commit()
        return report.id


def test_reports_list_detail_and_patch(authed):
    rid = seed(authed)
    [summary] = authed.get("/api/reports").json()
    assert summary["topic_name"] == "Korea" and summary["source_count"] == 2 and summary["country_count"] == 2

    detail = authed.get(f"/api/reports/{rid}").json()
    assert "<script>" not in detail["html"] and "<strong>world</strong>" in detail["html"]
    assert detail["perspectives"][0]["outlet_name"] == "KCNA"

    assert authed.patch(f"/api/reports/{rid}", json={"pinned": True, "read": True}).json()["pinned"] is True
    assert authed.get("/api/reports", params={"pinned": True}).json()[0]["read_at"]
    assert authed.delete(f"/api/reports/{rid}").status_code == 204
    assert authed.get(f"/api/reports/{rid}").status_code == 404


def test_report_search_filters_and_export(authed):
    rid = seed(authed)
    assert [r["id"] for r in authed.get("/api/reports", params={"q": "missile"}).json()] == [rid]
    assert authed.get("/api/reports", params={"q": "volcano"}).json() == []
    assert len(authed.get("/api/reports", params={"unread": True}).json()) == 1
    authed.patch(f"/api/reports/{rid}", json={"read": True})
    assert authed.get("/api/reports", params={"unread": True}).json() == []

    md = authed.get(f"/api/reports/{rid}/markdown")
    assert md.status_code == 200 and md.text.startswith("# Missile test")
    assert "attachment" in md.headers["content-disposition"]


def test_run_detail_and_stories(authed):
    from newsmachine.core.models import RunEvent, Story

    rid = seed(authed)
    db = authed.app.state.db
    with db.session() as session:
        report = session.get(Report, rid)
        session.add_all([
            RunEvent(run_id=report.run_id, stage="brief", kind="stage", title="Planning"),
            RunEvent(run_id=report.run_id, stage="discover", kind="tool", title="news_search(...)"),
            RunEvent(run_id=report.run_id, stage="discover", kind="tool", title="news_search(...)"),
            Story(topic_id=report.topic_id, title="Missile test", summary="s", last_report_id=rid,
                  history=[{"report_id": rid, "status": "new"}]),
        ])
        session.commit()
        run_id, topic_id = report.run_id, report.topic_id

    run = authed.get(f"/api/runs/{run_id}").json()
    assert run["report_id"] == rid and run["topic_name"] == "Korea"
    assert [(s["stage"], s["tool_calls"]) for s in run["stages"]] == [("brief", 0), ("discover", 2)]
    [story] = authed.get(f"/api/topics/{topic_id}/stories").json()
    assert story["title"] == "Missile test" and story["history"][0]["status"] == "new"
    assert [s["id"] for s in authed.get("/api/meta").json()["stages"]][:2] == ["brief", "recall"]


def test_app_routes_serve_the_single_page_app(authed):
    for path in ("/", "/reports/5/map", "/topics/new", "/settings"):
        res = authed.get(path)
        assert res.status_code in (200, 503) and "NewsMachine" in res.text  # 503 until the frontend is built
    assert authed.get("/api/nope").status_code == 404
    assert authed.get("/static/missing.js").status_code == 404


def test_report_quality_checks_and_costs(authed):
    rid = seed(authed)
    q = authed.get(f"/api/reports/{rid}").json()["quality"]
    names = [c["name"] for c in q["checks"]]
    assert "Countries" in names and "Summary length" in names and q["total"] == len(names)
    assert next(c for c in q["checks"] if c["name"] == "Summary length")["ok"]  # "It fired." is 2 words
    costs = authed.get("/api/costs").json()
    assert costs["runs_30d"] == 1 and costs["last_30d"] == 0.0
