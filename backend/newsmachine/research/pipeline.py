"""Research pipeline entry point.

Milestone 1 ships a stub so scheduling and run bookkeeping can be exercised end to end.
Milestone 2 replaces `run_pipeline` with the staged DeepSeek + MCP workflow (see PLAN.md §2.1).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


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


async def run_pipeline(ctx: RunContext) -> None:
    await ctx.set_stage("stub")
    await asyncio.sleep(2)
