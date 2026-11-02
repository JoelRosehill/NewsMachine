"""The agent loop against a scripted fake DeepSeek and a tiny in-process MCP server."""

import asyncio
import json
from types import SimpleNamespace

from mcp import Client
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from newsmachine.research.agent import DeepSeekAgent, inline_refs


class Answer(BaseModel):
    value: int


def _call(cid, name, args):
    return SimpleNamespace(id=cid, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


def _response(tool_calls=None, content=""):
    usage = SimpleNamespace(prompt_tokens=100, completion_tokens=10,
                            model_extra={"prompt_cache_hit_tokens": 40, "prompt_cache_miss_tokens": 60})
    message = SimpleNamespace(content=content, tool_calls=tool_calls, model_extra={"reasoning_content": "thinking"})
    return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=message)])


class FakeCompletions:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.script.pop(0)


def test_agent_uses_tools_retries_invalid_submit_and_returns(settings):
    server = MCPServer(name="test")

    @server.tool()
    async def double(x: int) -> str:
        """Double a number."""
        return str(2 * x)

    script = [
        _response([_call("c1", "double", {"x": 21})]),
        _response(content="I think it's 42"),                       # no tool call → nudged
        _response([_call("c2", "submit", {"value": "not a number"})]),  # invalid → error back
        _response([_call("c3", "submit", {"value": 41})]),           # rejected by validator
        _response([_call("c4", "submit", {"value": 42})]),
    ]
    events = []

    async def emit(kind, title, payload=None):
        events.append((kind, title))

    async def validate(answer: Answer, rejections: int):
        return None if answer.value == 42 else "wrong answer"

    async def scenario():
        agent = DeepSeekAgent(settings.model_copy(update={"deepseek_api_key": "test"}), emit)
        fake = FakeCompletions(script)
        agent.client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
        async with Client(server) as mcp:
            result = await agent.run_stage(system="s", user="u", schema=Answer, mcp=mcp,
                                           allowed_tools={"double"}, validate=validate)
        return agent, fake, result

    agent, fake, result = asyncio.run(scenario())
    assert result.value == 42
    # Reasoning is passed back on every later request, and tool results reach the model.
    second = fake.requests[1]["messages"]
    assert second[2]["reasoning_content"] == "thinking"
    assert second[3] == {"role": "tool", "tool_call_id": "c1", "content": "42"}
    assert fake.requests[0]["reasoning_effort"] == settings.deepseek_reasoning_effort
    assert fake.requests[0]["extra_body"] == {"thinking": {"type": "enabled"}}
    assert {t["function"]["name"] for t in fake.requests[0]["tools"]} == {"double", "submit"}
    assert agent.usage.prompt == 500 and agent.usage.cached == 200 and agent.usage.completion == 50
    assert ("warning", "submission sent back") in events


def test_inline_refs_removes_defs():
    class Inner(BaseModel):
        a: int

    class Outer(BaseModel):
        items: list[Inner]

    schema = inline_refs(Outer.model_json_schema())
    assert "$defs" not in json.dumps(schema) and "$ref" not in json.dumps(schema)
    assert schema["properties"]["items"]["items"]["properties"]["a"]["type"] == "integer"
