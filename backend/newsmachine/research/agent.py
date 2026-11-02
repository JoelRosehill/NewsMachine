"""DeepSeek agent loop: thinking mode at max effort, MCP tools, and a validated `submit` tool.

Each research stage is one call to `run_stage`. The model may use any allowed MCP tool as many times as it
likes (parallel calls run concurrently) and finishes by calling `submit` with the stage's schema. Invalid or
insufficient submissions are returned to the model as tool errors so it can fix them.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar

from mcp import Client
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError
from pydantic import BaseModel, ValidationError

from newsmachine.core.config import Settings

log = logging.getLogger("newsmachine.agent")

T = TypeVar("T", bound=BaseModel)
MAX_TOOL_RESULT = 16_000
SUBMIT = "submit"

# Prices per 1M tokens (USD) for deepseek-flash: (cache hit, cache miss, output), peak; off-peak is half.
PRICES = {"deepseek-flash": (0.006, 0.30, 1.20), "deepseek-v4-pro": (0.044, 1.32, 3.96)}

EventSink = Callable[[str, str, dict | None], Awaitable[None]]  # (kind, title, payload)


def is_peak(now: datetime) -> bool:
    """DeepSeek peak pricing: 01-04 and 06-10 UTC on weekdays."""
    now = now.astimezone(timezone.utc)
    return now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)


@dataclass
class Usage:
    prompt: int = 0
    cached: int = 0
    completion: int = 0
    cost: float = 0.0

    def add(self, model: str, usage: Any) -> None:
        if usage is None:
            return
        extra = usage.model_extra or {}
        hit = extra.get("prompt_cache_hit_tokens") or 0
        miss = extra.get("prompt_cache_miss_tokens", usage.prompt_tokens - hit)
        self.prompt += usage.prompt_tokens
        self.cached += hit
        self.completion += usage.completion_tokens
        p_hit, p_miss, p_out = PRICES.get(model, PRICES["deepseek-flash"])
        factor = 1.0 if is_peak(datetime.now(timezone.utc)) else 0.5
        self.cost += factor * (hit * p_hit + miss * p_miss + usage.completion_tokens * p_out) / 1e6


def inline_refs(schema: dict) -> dict:
    """Inline pydantic `$defs` so function schemas are self-contained."""
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


@dataclass
class DeepSeekAgent:
    settings: Settings
    emit: EventSink
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self) -> None:
        self.client = AsyncOpenAI(api_key=self.settings.deepseek_api_key,
                                  base_url=self.settings.deepseek_base_url,
                                  timeout=900, max_retries=0)

    async def _complete(self, messages: list[dict], tools: list[dict]):
        delay = 5
        for attempt in range(8):
            try:
                return await self.client.chat.completions.create(
                    model=self.settings.deepseek_model,
                    messages=messages,
                    tools=tools,
                    reasoning_effort=self.settings.deepseek_reasoning_effort,
                    extra_body={"thinking": {"type": "enabled"}},
                )
            except (RateLimitError, APIConnectionError) as exc:
                err: Exception = exc
            except APIStatusError as exc:
                if exc.status_code < 500:
                    raise
                err = exc
            log.warning("DeepSeek call failed (%s), retrying in %ss", err, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)
        raise RuntimeError("DeepSeek API kept failing")

    async def run_stage(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        mcp: Client | None = None,
        allowed_tools: set[str] | None = None,
        validate: Callable[[T, int], Awaitable[str | None]] | None = None,
        max_rounds: int | None = None,
    ) -> T:
        """Run one stage to completion and return its validated output.

        `validate(output, rejections)` may return an error message to send the model back to work.
        """
        max_rounds = max_rounds or self.settings.max_tool_rounds
        tools: list[dict] = []
        if mcp is not None and allowed_tools:
            for tool in (await mcp.list_tools()).tools:
                if tool.name in allowed_tools:
                    tools.append({"type": "function", "function": {
                        "name": tool.name, "description": tool.description or "",
                        "parameters": tool.input_schema}})
        submit_tool = {"type": "function", "function": {
            "name": SUBMIT,
            "description": "Submit the final result of this stage. Call it exactly once, when the work is done.",
            "parameters": inline_refs(schema.model_json_schema())}}
        tools.append(submit_tool)

        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        rejections = 0
        tool_calls_made = 0
        for round_no in range(1, max_rounds + 2):
            final_round = round_no > max_rounds
            if final_round:
                messages.append({"role": "user", "content":
                                 "Tool budget for this stage is used up. Call `submit` now with the best result "
                                 "you can give from what you already have."})
            response = await self._complete(messages, [submit_tool] if final_round else tools)
            self.usage.add(self.settings.deepseek_model, response.usage)
            message = response.choices[0].message
            extra = message.model_extra or {}
            assistant: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
            if extra.get("reasoning_content"):
                assistant["reasoning_content"] = extra["reasoning_content"]
            if message.tool_calls:
                assistant["tool_calls"] = [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.function.name, "arguments": c.function.arguments}}
                    for c in message.tool_calls
                ]
            messages.append(assistant)

            if not message.tool_calls:
                messages.append({"role": "user", "content":
                                 "Continue the work with the tools, and finish by calling `submit`."})
                continue

            async def run_call(call) -> tuple[str, str, T | None]:
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                except json.JSONDecodeError as exc:
                    return call.id, f"Invalid JSON arguments: {exc}", None
                if name == SUBMIT:
                    try:
                        output = schema.model_validate(args)
                    except ValidationError as exc:
                        return call.id, f"Submission rejected, fix these fields:\n{exc}", None
                    return call.id, "submitted", output
                if name not in {t["function"]["name"] for t in tools}:
                    return call.id, f"Unknown tool {name}", None
                await self.emit("tool", f"{name}({_short_args(args)})", {"tool": name, "args": args})
                try:
                    result = await mcp.call_tool(name, args)
                    text = "\n".join(getattr(c, "text", "") for c in result.content)
                except Exception as exc:  # tool crashed; let the model route around it
                    log.exception("tool %s failed", name)
                    text = f"Tool error: {exc}"
                if len(text) > MAX_TOOL_RESULT:
                    text = text[:MAX_TOOL_RESULT] + f"\n[… truncated {len(text) - MAX_TOOL_RESULT} chars]"
                return call.id, text, None

            results = await asyncio.gather(*(run_call(c) for c in message.tool_calls))
            submitted: T | None = None
            for call_id, text, output in results:
                if output is not None and submitted is None:
                    problem = await validate(output, rejections) if validate else None
                    if problem:
                        rejections += 1
                        text = f"Not done yet: {problem}"
                        await self.emit("warning", "submission sent back", {"reason": problem})
                    else:
                        submitted = output
                messages.append({"role": "tool", "tool_call_id": call_id, "content": text})
            tool_calls_made += sum(1 for c in message.tool_calls if c.function.name != SUBMIT)
            if submitted is not None:
                await self.emit("model", f"stage finished after {round_no} rounds, {tool_calls_made} tool calls",
                                {"rounds": round_no, "tool_calls": tool_calls_made,
                                 "tokens_in": self.usage.prompt, "tokens_out": self.usage.completion})
                return submitted
        raise RuntimeError("model did not submit a result")


def _short_args(args: dict) -> str:
    text = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in args.items())
    return text if len(text) <= 140 else text[:137] + "…"
