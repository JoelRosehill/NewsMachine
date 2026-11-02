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
