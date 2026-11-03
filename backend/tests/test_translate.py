import asyncio
import json
from datetime import timedelta

from fastapi.testclient import TestClient

from newsmachine.app import create_app
from newsmachine.core.models import Device, Notification, Perspective, Report, ReportTranslation, Run, Topic, utcnow
from newsmachine.notify.notifier import Notifier
from newsmachine.research.translate import segments_for, translated_markdown

from .conftest import FakeSender, instant_pipeline, read_code
from .test_push import SUB, wait_for

MARKDOWN = "\n\n".join([
    "## What happened",
    "Latvia failed to intercept the object [E1].",
    "## Sources\n1. **LSM** (Latvia, public) — [Air alert is over](https://eng.lsm.lv/a)\n"
    "2. **TASS** (Russia, state) — [Заявление](https://tass.ru/b)",
])


class FakeDeepSeek:
    """Answers like the translation model: "LV " before each text. `lose_citation` drops E-markers from texts
    containing that phrase, which the translator must reject."""

    def __init__(self, lose_citation: str | None = None):
        self.lose_citation = lose_citation
        self.requests: list[dict] = []

    async def __call__(self, messages):
        payload = json.loads(messages[-1]["content"])
        self.requests.append(payload)
        out = {}
        for key, text in payload.items():
            out[key] = "LV " + (text.replace("[E1]", "") if self.lose_citation and self.lose_citation in text else text)
        return json.dumps(out, ensure_ascii=False), None, "stop"


def make_client(settings, fake):
    app = create_app(settings, pipeline=instant_pipeline, push_sender=FakeSender(), start_scheduler=False,
                     translate_with=fake)
    client = TestClient(app)
    client.__enter__()
    assert client.post("/api/auth/unlock", json={"code": read_code(settings)}).status_code == 204
    return client


def seed(client) -> int:
    with client.app.state.db.session() as session:
        topic = Topic(name="Baltic", instructions="x", cadence="daily", send_time="08:00", timezone="UTC")
        session.add(topic)
        session.flush()
        run = Run(topic_id=topic.id, trigger="manual", status="succeeded")
        session.add(run)
        session.flush()
        report = Report(run_id=run.id, topic_id=topic.id, title="Failed intercept", tldr="Latvia missed it.",
                        markdown=MARKDOWN, data={
                            "stories": [{"key": "lv", "title": "Airspace breach", "summary": "An object crossed.",
                                         "status": "new"}],
                            "claims": [{"story_key": "lv", "statement": "Alert at 18:57 [E1]", "status": "confirmed",
                                        "evidence_ids": [1], "explanation": "Two outlets."}],
                            "perspectives": {"regions": [{"region": "eastern_europe", "summary": "Calm (E1)."}],
                                             "consensus": "It happened.", "fault_lines": "Origin."},
                            "sources": [{"n": 1, "evidence_id": 1, "url": "https://eng.lsm.lv/a", "title": "t"}],
                        })
        session.add(report)
        session.flush()
        session.add(Perspective(report_id=report.id, story="Airspace breach", outlet_name="LSM", domain="lsm.lv",
                                url="https://eng.lsm.lv/a", headline="Air alert is over",
                                summary="Relays the army statement.", stance="sober"))
        session.commit()
        return report.id


def test_segments_skip_the_bibliography_and_round_trip():
    report = Report(title="T", tldr="S", markdown=MARKDOWN, data={})
    segments = segments_for(report, [])
    assert set(segments) == {"title", "tldr", "md.0", "md.1", "md.2.0"}  # source entries stay as published
    assert segments["md.2.0"] == "## Sources"
    assert translated_markdown(MARKDOWN, {}) == MARKDOWN
    assert translated_markdown(MARKDOWN, {"md.1": "Latvija nepārtvēra [E1]."}).split("\n\n")[1] == \
        "Latvija nepārtvēra [E1]."


def test_report_is_translated_once_and_laid_over_the_english(settings):
    fake = FakeDeepSeek()
    client = make_client(settings, fake)
    try:
        rid = seed(client)
        assert client.get(f"/api/reports/{rid}").json()["translation"] is None  # English needs nothing
        first = client.get(f"/api/reports/{rid}", params={"lang": "lv"}).json()
        assert first["translation"]["status"] in ("pending", "running", "done")
        assert wait_for(lambda: client.get(f"/api/reports/{rid}", params={"lang": "lv"})
                        .json()["translation"]["status"] == "done")

        report = client.get(f"/api/reports/{rid}", params={"lang": "lv"}).json()
        assert report["title"] == "LV Failed intercept" and report["tldr"] == "LV Latvia missed it."
        story = report["data"]["stories"][0]
        assert story["title"] == "LV Airspace breach" and story["key"] == "lv"  # keys and ids untouched
        assert report["data"]["claims"][0]["statement"] == "LV Alert at 18:57 [E1]"
        assert report["data"]["perspectives"]["regions"][0]["summary"] == "LV Calm (E1)."
        [take] = report["perspectives"]
        assert take["summary"] == "LV Relays the army statement." and take["stance"] == "LV sober"
        assert take["story"] == "LV Airspace breach"  # still matches its story in the page
        assert "https://tass.ru/b" in report["markdown"] and "LV Latvia failed" in report["html"]
        assert report["quality"]["checks"] == [] or report["quality"]["checks"][0]["name"] == "Valstis"

        [summary] = client.get("/api/reports", params={"lang": "lv"}).json()
        assert summary["title"] == "LV Failed intercept"
        assert client.get("/api/reports").json()[0]["title"] == "Failed intercept"

        calls = len(fake.requests)
        client.get(f"/api/reports/{rid}", params={"lang": "lv"})
        assert len(fake.requests) == calls  # kept, not translated again
    finally:
        client.__exit__(None, None, None)


def test_translation_that_drops_citations_keeps_the_english(settings):
    client = make_client(settings, FakeDeepSeek(lose_citation="Alert at"))
    try:
        rid = seed(client)
        client.get(f"/api/reports/{rid}", params={"lang": "lv"})
        assert wait_for(lambda: client.get(f"/api/reports/{rid}", params={"lang": "lv"})
                        .json()["translation"]["status"] == "done")
        report = client.get(f"/api/reports/{rid}", params={"lang": "lv"}).json()
        assert report["data"]["claims"][0]["statement"] == "Alert at 18:57 [E1]"  # citation would be lost
        assert report["title"] == "LV Failed intercept"
        assert report["translation"]["error"] == "1 passages stayed in English"
    finally:
        client.__exit__(None, None, None)


def test_language_setting_and_new_reports_translated_before_notifying(settings):
    client = make_client(settings, FakeDeepSeek())
    try:
        assert client.put("/api/devices/current/language", json={"language": "lv"}).status_code == 204
        assert client.get("/api/auth/status").json()["language"] == "lv"
        assert client.put("/api/devices/current/language", json={"language": "de"}).status_code == 422
        rid = seed(client)
        run_id = client.get(f"/api/reports/{rid}").json()["run_id"]
        asyncio.run(client.app.state.translator.after_run(run_id))  # what the runner does on success
        with client.app.state.db.session() as session:
            assert session.query(ReportTranslation).filter_by(report_id=rid, language="lv").count() == 1
    finally:
        client.__exit__(None, None, None)


def test_latvian_devices_get_latvian_notifications_after_the_translation(settings):
    from .test_push import setup_db

    db = setup_db(settings, slot_at=utcnow() - timedelta(minutes=1))
    with db.session() as session:
        session.query(Device).one().language = "lv"
        report_id = session.query(Report).one().id
        session.add(ReportTranslation(report_id=report_id, language="lv", status="running", segments={}))
        session.commit()
    sender = FakeSender()
    notifier = Notifier(db, sender)
    asyncio.run(notifier.tick())
    assert sender.sent == []  # waits for the translation, so the tap opens a Latvian report
    with db.session() as session:
        session.query(ReportTranslation).one().status = "done"
        session.commit()
    asyncio.run(notifier.tick())
    [(_, payload, _)] = sender.sent
    assert payload["body"] == "Šodienas pārskats ir gatavs." and payload["title"] == "Korean Peninsula"
    with db.session() as session:
        assert session.query(Notification).one().dispatched_at is not None


def test_pairing_link_signs_in_the_home_screen_app_once(authed, settings):
    authed.put("/api/devices/current/language", json={"language": "lv"})
    pairing = authed.post("/api/auth/pair").json()
    token = pairing["token"]
    manifest = authed.get("/manifest.webmanifest", params={"pair": token}).json()
    assert manifest["start_url"] == f"/pair/{token}" and manifest["id"] == "/"

    app = TestClient(authed.app)  # a fresh cookie jar, like the iPhone home-screen app
    first = app.get(f"/pair/{token}", follow_redirects=False)
    assert first.status_code == 303 and first.headers["location"] == "/?welcome=1"
    app.cookies = first.cookies
    assert app.get("/api/auth/status").json() == {"authenticated": True, "language": "lv", "role": "owner"}
    # Relaunching from the same start address just opens the app.
    assert app.get(f"/pair/{token}", follow_redirects=False).headers["location"] == "/"

    page = authed.get("/setup", params={"pair": token})
    if page.status_code == 200:  # only when the frontend is built
        assert f'href="/manifest.webmanifest?pair={token}"' in page.text

    stranger = TestClient(authed.app)
    again = stranger.get(f"/pair/{token}", follow_redirects=False)
    assert again.headers["location"] == "/unlock?link=expired"  # one use only
    assert stranger.get("/?pair=" + token, follow_redirects=False).headers["location"] == f"/pair/{token}"
    assert TestClient(authed.app).post("/api/auth/pair").status_code == 401
