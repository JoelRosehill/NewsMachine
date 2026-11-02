"""An interrupted run resumes from its checkpoints instead of redoing (and re-paying for) finished stages."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from newsmachine.core.db import Database
from newsmachine.core.models import Report, Run, RunCheckpoint, Topic
from newsmachine.research import orchestrator
from newsmachine.research.pipeline import RunContext, TopicSnapshot
from newsmachine.research.schemas import (
    ClaimsResult,
    ClusterResult,
    DiscoverySummary,
    Digest,
    DigestReview,
    PerspectivesResult,
    ResearchBrief,
    StoryDossier,
)
from newsmachine.sources.registry import get_registry

BRIEF = ResearchBrief(
    focus="Korea", key_questions=["a", "b", "c"], entities=["KCNA"],
    countries=[{"code": c, "why": "x"} for c in ("KR", "KP", "CN", "RU", "JP")],
    queries=[{"terms": f"q{i}"} for i in range(8)], keywords=["k1", "k2", "k3", "k4", "k5"],
    outlets=["kcna", "rodong", "tass", "xinhua", "yonhap", "bbc", "nhk", "reuters", "ap", "afp"],
)
CLUSTERS = ClusterResult(stories=[
    {"key": "s1", "title": "Missile test", "summary": "x", "status": "new", "importance": 5, "article_ids": [1]},
    {"key": "s2", "title": "Talks", "summary": "y", "status": "new", "importance": 3, "article_ids": [2]},
])
DOSSIER = {"facts": [{"statement": "f", "evidence_ids": [1]}],
           "sources": [{"evidence_id": 1, "stance": "s", "summary": "a"}, {"evidence_id": 2, "stance": "s", "summary": "b"}]}

DIGEST = Digest(
    title="T", tldr="t", watch=["Next round of talks (E2)."],
    stories=[{"key": "s1", "text": "A missile was fired (E1)."}, {"key": "s2", "text": "Talks resumed (E2)."}],
    notes=[{"id": "F1", "headline": "Who blames whom", "worth_reading": True, "why": "new"},
           {"id": "C", "headline": "Everyone agrees", "worth_reading": False}],
)


class FakeToolkit:
    def __init__(self, *args, **kwargs):
        pass

    async def read_feeds(self, *a, **k): return ""
    async def news_search(self, *a, **k): return ""
    async def gdelt_search(self, *a, **k): return ""
    async def web_search(self, *a, **k): return ""
    async def coverage_status(self): return "coverage"
    async def memory_search(self, **k): return "no memory"
    def coverage(self): return {"candidates": 0, "outlets": 50, "countries": {c: 1 for c in "ABCDEFGHIJKLMNOP"}}
    def _article_line(self, a): return f"A{a.id}"


@asynccontextmanager
async def fake_client(_server):
    yield None


class ScriptedAgent:
    """Stands in for DeepSeek: returns a canned result per stage and can crash at a chosen stage."""

    def __init__(self, crash_at=None):
        self.calls: list[str] = []
        self.crash_at = crash_at

    async def run_stage(self, *, system, user, schema, mcp=None, allowed_tools=None, validate=None, max_rounds=None):
        name = schema.__name__
        self.calls.append(name)
        if name == self.crash_at:
            raise asyncio.CancelledError  # what a server restart looks like to the pipeline
        if name == "StoryDossier":
            key = "s1" if "Missile test" in user else "s2"
            return StoryDossier(story_key=key, **DOSSIER)
        return {
            "ResearchBrief": BRIEF,
            "DiscoverySummary": DiscoverySummary(notes="n"),
            "ClusterResult": CLUSTERS,
            "ClaimsResult": ClaimsResult(claims=[]),
            "PerspectivesResult": PerspectivesResult(regions=[], consensus="c", fault_lines="f"),
            "Digest": DIGEST,
            "DigestReview": DigestReview(ok=False, issues=["s2 overclaims"],
                                         stories=[{"key": "s2", "text": "Talks may resume (E2, E99)."}]),
        }[name]


def run_once(services, run_id, agent):
    ctx = RunContext(run_id=run_id, topic=TopicSnapshot(1, "Korea", "x", "daily"), set_stage=_no_stage)
    state = orchestrator._RunState(services, ctx)
    state.agent.run_stage = agent.run_stage
    asyncio.run(state.execute())
    return state


async def _no_stage(_stage):
    return None


def test_interrupted_run_resumes_without_redoing_finished_stages(settings, monkeypatch):
    monkeypatch.setattr(orchestrator, "ResearchToolkit", FakeToolkit)
    monkeypatch.setattr(orchestrator, "Client", fake_client)
    settings = settings.model_copy(update={"deepseek_api_key": "test"})
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        session.add(Topic(id=1, name="Korea", instructions="x", cadence="daily", send_time="08:00", timezone="UTC"))
        run = Run(topic_id=1, trigger="manual", status="running", tokens_in=1000, cost_usd=0.25)
        session.add(run)
        session.commit()
        run_id = run.id
    services = orchestrator.ResearchServices(settings, db, get_registry(), fetcher=None)

    first = ScriptedAgent(crash_at="ClaimsResult")
    with pytest.raises(asyncio.CancelledError):
        run_once(services, run_id, first)
    assert first.calls[:3] == ["ResearchBrief", "DiscoverySummary", "ClusterResult"]
    with db.session() as session:
        keys = {c.key for c in session.query(RunCheckpoint).filter_by(run_id=run_id)}
    assert {"brief", "discover", "cluster", "dossier:s1", "dossier:s2"} <= keys

    second = ScriptedAgent()
    state = run_once(services, run_id, second)
    # Only the stages after the crash ran again.
    assert second.calls == ["ClaimsResult", "PerspectivesResult", "Digest", "DigestReview"]
    assert state.agent.usage.prompt == 1000 and state.agent.usage.cost == pytest.approx(0.25)  # spend carried over
    with db.session() as session:
        report = session.query(Report).filter_by(run_id=run_id).one()
        data = report.data
    # The proofread's fix replaced the story text; a citation to evidence that doesn't exist was dropped.
    assert [s["text"] for s in data["stories"]] == ["A missile was fired.", "Talks may resume."]
    assert data["digest"]["notes"][0]["worth_reading"] and data["digest"]["watch"] == ["Next round of talks."]
    assert data["markdown_generated"] and "## The stories" in report.markdown

    third = ScriptedAgent()
    run_once(services, run_id, third)  # e.g. crashed after saving: nothing is redone
    assert third.calls == []
