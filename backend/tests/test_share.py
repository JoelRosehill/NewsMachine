"""Public share links: fixed URLs, JSON for clients, a self-contained clipping page for readers."""

from fastapi.testclient import TestClient

from newsmachine.core.models import Evidence, Perspective, Report, ReportTranslation, Run, Topic


def seed_share(client) -> int:
    db = client.app.state.db
    with db.session() as session:
        topic = Topic(name="Korea", instructions="x", cadence="daily", send_time="08:00", timezone="UTC",
                      shared=True)
        session.add(topic)
        session.flush()
        run = Run(topic_id=topic.id, trigger="manual", status="succeeded")
        session.add(run)
        session.flush()
        evidence = Evidence(run_id=run.id, url="https://kcna.kp/x", final_url="https://kcna.kp/x",
                            title="Test launch", domain="kcna.kp", outlet_id="kcna", country="KP",
                            language="en", route="feed", text="It fired.")
        session.add(evidence)
        session.flush()
        report = Report(
            run_id=run.id, topic_id=topic.id, title="Briefing", tldr="It fired again.", markdown="",
            data={
                "stories": [
                    {"key": "missile-test", "title": "Missile test", "status": "update",
                     "summary": "It fired again.", "text": "Pyongyang fired a missile (E1).",
                     "what_changed": "A second launch this week."},
                    {"key": "talks-stall", "title": "Talks stall", "status": "new",
                     "summary": "Talks paused.", "text": "Talks paused (E1)."},
                ],
                "claims": [
                    {"story_key": "missile-test", "statement": "A missile was fired.", "status": "confirmed",
                     "evidence_ids": [evidence.id], "explanation": "Two outlets agree."},
                    {"story_key": "talks-stall", "statement": "Talks stalled.", "status": "single_source",
                     "evidence_ids": [evidence.id], "explanation": "One outlet."},
                ],
                "sources": [{"evidence_id": evidence.id, "outlet": "KCNA", "title": "Test launch",
                             "url": "https://kcna.kp/x"}],
            },
        )
        session.add(report)
        session.flush()
        session.add(Perspective(report_id=report.id, story="Missile test", outlet_id="kcna",
                                outlet_name="KCNA", domain="kcna.kp", country="KP", ownership="state",
                                url="https://kcna.kp/x", headline="Routine test",
                                summary="Says it was routine.", stance="defiant"))
        session.commit()
        return report.id


def test_share_links_are_fixed_per_story_and_summary(authed):
    rid = seed_share(authed)
    first = authed.post(f"/api/reports/{rid}/share", json={"story_key": "missile-test"}).json()
    assert first["url"] == f"/share/{first['token']}" and len(first["token"]) >= 20
    assert authed.post(f"/api/reports/{rid}/share", json={"story_key": "missile-test"}).json() == first

    summary = authed.post(f"/api/reports/{rid}/share", json={"story_key": None}).json()
    assert summary["token"] != first["token"]
    assert authed.post(f"/api/reports/{rid}/share").json() == summary  # omitted body = whole briefing

    assert authed.post("/api/reports/999/share", json={"story_key": "x"}).status_code == 404


def test_public_share_json_resolves_story_claims_and_takes(authed):
    rid = seed_share(authed)
    token = authed.post(f"/api/reports/{rid}/share", json={"story_key": "missile-test"}).json()["token"]

    public = TestClient(authed.app)
    data = public.get(f"/api/share/{token}").json()
    assert data["kind"] == "story" and data["report_id"] == rid and data["topic_name"] == "Korea"
    assert data["title"] == "Briefing" and data["tldr"] == "It fired again."
    story = data["story"]
    assert story["key"] == "missile-test" and story["title"] == "Missile test"
    assert story["status"] == "update" and story["what_changed"] == "A second launch this week."
    assert story["text"] == "Pyongyang fired a missile (E1)."
    [claim] = story["claims"]
    assert claim["statement"] == "A missile was fired." and claim["status"] == "confirmed"
    assert claim["sources"] == [{"outlet": "KCNA", "title": "Test launch", "url": "https://kcna.kp/x"}]
    [take] = story["takes"]
    assert take["outlet_name"] == "KCNA" and take["headline"] == "Routine test" and take["domain"] == "kcna.kp"
    assert data["stories"] == []

    summary_token = authed.post(f"/api/reports/{rid}/share").json()["token"]
    summary = public.get(f"/api/share/{summary_token}").json()
    assert summary["kind"] == "summary" and summary["story"] is None
    assert summary["stories"] == [{"title": "Missile test", "status": "update"},
                                  {"title": "Talks stall", "status": "new"}]


def test_public_clipping_page_is_self_contained_and_social(authed):
    rid = seed_share(authed)
    token = authed.post(f"/api/reports/{rid}/share", json={"story_key": "missile-test"}).json()["token"]
    authed.app.state.settings.public_url = "https://news.example"

    public = TestClient(authed.app)
    res = public.get(f"/share/{token}")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/html")
    assert "Missile test" in res.text and "A second launch this week." in res.text
    assert "A missile was fired." in res.text and "KCNA" in res.text
    assert "<script" not in res.text.lower() and "d2231b" in res.text  # no JS, press-red folio
    assert 'property="og:title"' in res.text and 'name="twitter:card"' in res.text
    assert f'<link rel="canonical" href="https://news.example/share/{token}">' in res.text

    summary_token = authed.post(f"/api/reports/{rid}/share").json()["token"]
    summary = public.get(f"/share/{summary_token}")
    assert summary.status_code == 200 and "Briefing" in summary.text and "Talks stall" in summary.text


def test_share_404s_for_unknown_tokens_and_stories(authed):
    rid = seed_share(authed)
    public = TestClient(authed.app)
    assert public.get("/api/share/nope").status_code == 404
    not_found = public.get("/share/nope")
    assert not_found.status_code == 404 and "text/html" in not_found.headers["content-type"]

    gone = authed.post(f"/api/reports/{rid}/share", json={"story_key": "not-a-story"})
    assert gone.status_code == 404  # no fixed link is minted for a story the report doesn't have

def test_share_page_follows_the_readers_language_when_translated(authed):
    rid = seed_share(authed)
    token = authed.post(f"/api/reports/{rid}/share", json={"story_key": "missile-test"}).json()["token"]
    with authed.app.state.db.session() as session:
        report = session.get(Report, rid)
        take = session.query(Perspective).filter_by(report_id=rid).one()
        session.add(ReportTranslation(report_id=rid, language="lv", status="done", total_segments=8,
                                      done_segments=8, segments={
            "title": "Pārskats",
            "tldr": "Tas atkal notika.",
            "data.stories.0.title": "Raķešu tests",
            "data.stories.0.summary": "Tas atkal notika.",
            "data.stories.0.text": "Phenjana palaida raķeti (E1).",
            "data.stories.0.what_changed": "Otrs starts šonedēļ.",
            "data.claims.0.statement": "Raķete tika palaista.",
            f"p.{take.id}.summary": "Saka, ka tas bija parasts.",
            f"p.{take.id}.stance": "izaicinoša",
        }))
        session.commit()
        assert report is not None

    public = TestClient(authed.app)
    res = public.get(f"/share/{token}", headers={"Accept-Language": "lv-LV,lv;q=0.9,en;q=0.8"})
    assert res.status_code == 200
    assert "Raķešu tests" in res.text and "Otrs starts šonedēļ." in res.text
    assert "Pārbaudītie apgalvojumi" in res.text and "Apstiprināts" in res.text
    assert "Kā to stāsta laikraksti" in res.text and "Saka, ka tas bija parasts." in res.text
    assert '<html lang="lv">' in res.text

    data = public.get(f"/api/share/{token}?lang=lv").json()
    assert data["title"] == "Pārskats" and data["story"]["title"] == "Raķešu tests"
    assert data["story"]["what_changed"] == "Otrs starts šonedēļ."
    assert data["story"]["takes"][0]["summary"] == "Saka, ka tas bija parasts."
    # No translation for the summary link yet? It has none, so English.
    english = public.get(f"/api/share/{token}?lang=en").json()
    assert english["story"]["title"] == "Missile test"
