"""The contract between the run executor and a research pipeline (see research/orchestrator.py)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

# The research stages in order, as runs report them (Run.stage, RunEvent.stage).
STAGES = [
    ("brief", "Plan"),
    ("recall", "Recall"),
    ("discover", "Discover"),
    ("cluster", "Cluster"),
    ("deep_read", "Read"),
    ("verify", "Verify"),
    ("perspectives", "Compare"),
    ("write", "Write"),
    ("qa", "Proofread"),
    ("save", "Save"),
]


@dataclass(frozen=True)
class TopicSnapshot:
    id: int
    name: str
    instructions: str
    cadence: str


@dataclass
class RunContext:
    run_id: int
    topic: TopicSnapshot
    set_stage: Callable[[str], Awaitable[None]]


Pipeline = Callable[[RunContext], Awaitable[None]]
