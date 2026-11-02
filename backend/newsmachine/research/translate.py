"""Translates finished reports with DeepSeek, once per language, and keeps the result.

A report is cut into segments: its title and summary, each Markdown block of the full report, story and claim
text, the regional views, and every outlet's take. Batches of segments go to DeepSeek in parallel as JSON;
each answer is checked (every key present, citation markers kept) before it is stored, so a translation
that is interrupted picks up where it stopped. The API lays the stored segments over the English original,
and anything that couldn't be translated simply stays in English.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from newsmachine.core.config import Settings
from newsmachine.core.db import Database
from newsmachine.core.models import Device, Perspective, Report, ReportTranslation, utcnow
from newsmachine.research.agent import Usage

log = logging.getLogger("newsmachine.translate")

LANGUAGES = {"lv": "Latvian"}
BATCH_CHARS = 5000  # source characters per request; Latvian output runs longer in tokens
BATCH_ITEMS = 40
RETRY_FAILED_AFTER = 600  # seconds before a failed translation is tried again on request
RETRY_GAPS_AFTER = 86400  # seconds before passages left in English are tried again on request

CITATION = re.compile(r"E\d+")
LONG_BLOCK = 2000  # longer Markdown blocks (lists, tables) are translated line by line
# "12. **LSM** (Latvia, public) — [headline](https://…)": a bibliography entry; names and headlines stay as published.
SOURCE_ENTRY = re.compile(r"^\s*\d+\.\s+\*\*.+\]\(https?://")

PROMPT = """You are a senior news translator. Translate every value of the JSON object you receive from English into \
{language}, as an experienced {language} news editor would write it: natural, fluent and accurate, in a neutral \
news register, with correct grammar, cases and diacritics.

Rules:
- Reply with a JSON object that has exactly the same keys; each value is the translation of that key's text.
- Keep citation markers such as E12, [E12] or (E3, E78) exactly as they are, in the same places.
- Keep Markdown syntax (#, **, *, -, |, >, links) and line breaks. Translate link text, never URLs.
- Keep numbers and dates exact; write them the {language} way (e.g. "1. novembrī", decimal comma).
- Media outlets keep their usual names (RIA Novosti, BBC, Xinhua, LSM). People and places follow the \
conventions of {language} news media (for Latvian, as LSM and LETA write them: Vladimirs Putins, Kaļiņingrada).
- Translate quotations too. Add nothing: no notes, explanations or comments."""

Complete = Callable[[list[dict]], Awaitable[tuple[str, Any, str | None]]]  # -> (content, usage, finish_reason)


# ── Segments ───────────────────────────────────────────────────────────────

def markdown_blocks(text: str) -> list[str]:
    return (text or "").split("\n\n")


def _markdown_segments(markdown: str) -> dict[str, str]:
    out = {}
    for i, block in enumerate(markdown_blocks(markdown)):
        if _whole(block):
            out[f"md.{i}"] = block
            continue
        for j, line in enumerate(block.split("\n")):
            if not SOURCE_ENTRY.match(line):
                out[f"md.{i}.{j}"] = line
    return out


def _whole(block: str) -> bool:
    """Translate the block in one piece, or line by line (long blocks, and any with bibliography entries)."""
    return len(block) <= LONG_BLOCK and not any(SOURCE_ENTRY.match(line) for line in block.split("\n"))


def segments_for(report: Report, perspectives: list[Perspective]) -> dict[str, str]:
    """Every piece of report text a reader sees, keyed by where it lives."""
    out: dict[str, Any] = {"title": report.title, "tldr": report.tldr}
    data = report.data or {}
    if not data.get("markdown_generated"):  # a written report; a generated one is rebuilt from the parts below
        out.update(_markdown_segments(report.markdown))

    def fields(prefix: str, items: list | None, names: tuple[str, ...]) -> None:
        for i, item in enumerate(items or []):
            if isinstance(item, dict):
                for name in names:
                    out[f"{prefix}.{i}.{name}"] = item.get(name)

    fields("data.stories", data.get("stories"), ("title", "summary", "text", "what_changed"))
    fields("data.covered", data.get("covered"), ("title", "reason"))
    fields("data.claims", data.get("claims"), ("statement", "explanation"))
    views = data.get("perspectives") or {}
    fields("data.perspectives.regions", views.get("regions"), ("summary",))
    fields("data.perspectives.blindspots", views.get("blindspots"), ("description",))
    out["data.perspectives.consensus"] = views.get("consensus")
    out["data.perspectives.fault_lines"] = views.get("fault_lines")
    digest = data.get("digest") or {}
    fields("data.digest.notes", digest.get("notes"), ("headline", "why", "changed"))
    for i, text in enumerate(digest.get("watch") or []):
        out[f"data.digest.watch.{i}"] = text
    for p in perspectives:
        out[f"p.{p.id}.summary"] = p.summary
        out[f"p.{p.id}.stance"] = p.stance
    return {k: v for k, v in out.items() if isinstance(v, str) and v.strip()}


def _overlay(node: Any, parts: list[str], value: str) -> None:
    for i, part in enumerate(parts):
        key: Any = int(part) if isinstance(node, list) else part
        last = i == len(parts) - 1
        if isinstance(node, list):
            if not 0 <= key < len(node):
                return
        elif not isinstance(node, dict) or key not in node:
            return
        if last:
            node[key] = value
        else:
            node = node[key]


def translated_data(data: dict, segments: dict[str, str]) -> dict:
    out = copy.deepcopy(data or {})
    for key, value in segments.items():
        if key.startswith("data."):
            _overlay(out, key.split(".")[1:], value)
    return out


def translated_markdown(markdown: str, segments: dict[str, str]) -> str:
    def block(i: int, text: str) -> str:
        if _whole(text):
            return segments.get(f"md.{i}", text)
        return "\n".join(segments.get(f"md.{i}.{j}", line) for j, line in enumerate(text.split("\n")))

    return "\n\n".join(block(i, text) for i, text in enumerate(markdown_blocks(markdown)))


def story_titles(data: dict, segments: dict[str, str]) -> dict[str, str]:
    """English story title -> translated title; outlet takes refer to their story by title."""
    return {s.get("title"): segments[f"data.stories.{i}.title"]
            for i, s in enumerate((data or {}).get("stories", []))
            if isinstance(s, dict) and f"data.stories.{i}.title" in segments}


def batches(segments: dict[str, str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    current: dict[str, str] = {}
    size = 0
    for key, text in segments.items():
        if current and (size + len(text) > BATCH_CHARS or len(current) >= BATCH_ITEMS):
            out.append(current)
            current, size = {}, 0
        current[key] = text
        size += len(text)
    if current:
        out.append(current)
    return out


def citations_kept(source: str, translation: str) -> bool:
    return sorted(CITATION.findall(source)) == sorted(CITATION.findall(translation))


def wanted_languages(session) -> set[str]:
    """Languages some signed-in device reads in, besides English."""
    rows = session.scalars(select(Device.language).where(Device.revoked_at.is_(None))).all()
    return {lang for lang in rows if lang in LANGUAGES}


# ── Translator ─────────────────────────────────────────────────────────────

class ReportTranslator:
    def __init__(self, settings: Settings, db: Database, complete: Complete | None = None):
        self.settings = settings
        self.db = db
        self._complete = complete or self._deepseek
        self._client: AsyncOpenAI | None = None
        self._tasks: dict[tuple[int, str], asyncio.Task] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._write_lock = threading.Lock()

    @property
    def available(self) -> bool:
        return bool(self.settings.deepseek_api_key) or self._complete != self._deepseek

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._semaphore = asyncio.Semaphore(self.settings.translate_concurrency)
        # Translations cut short by a restart carry on.
        unfinished = await run_in_threadpool(self._unfinished) if self.available else []
        for report_id, language in unfinished:
            self.request(report_id, language)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _unfinished(self) -> list[tuple[int, str]]:
        with self.db.session() as session:
            return [(r.report_id, r.language) for r in session.scalars(
                select(ReportTranslation).where(ReportTranslation.status.in_(("pending", "running"))))]

    def ensure(self, session, report_id: int, language: str) -> ReportTranslation | None:
        """The translation row for a report, starting the work if it isn't done (called from API handlers)."""
        if language not in LANGUAGES:
            return None
        row = session.scalar(select(ReportTranslation).where(ReportTranslation.report_id == report_id,
                                                             ReportTranslation.language == language))
        if row is None:
            if not self.available:
                return None
            row = ReportTranslation(report_id=report_id, language=language, status="pending", segments={})
            session.add(row)
            session.commit()
        age = (utcnow() - row.finished_at).total_seconds() if row.finished_at else 0
        retry = ((row.status == "failed" and age > RETRY_FAILED_AFTER)
                 # Passages that stayed in English get another go now and then (only those are sent again).
                 or (row.status == "done" and row.done_segments < row.total_segments and age > RETRY_GAPS_AFTER))
        if (row.status in ("pending", "running") or retry) and self.available:
            self.request_threadsafe(report_id, language)
        return row

    def request_threadsafe(self, report_id: int, language: str) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self.request, report_id, language)

    def request(self, report_id: int, language: str) -> None:
        key = (report_id, language)
        if key in self._tasks:
            return
        task = asyncio.create_task(self.translate(report_id, language), name=f"translate-{report_id}-{language}")
        self._tasks[key] = task
        task.add_done_callback(lambda _t: self._tasks.pop(key, None))

    async def after_run(self, run_id: int) -> None:
        """A run just produced a report: translate it right away for every language a device reads in,
        so it is ready by the time the notification goes out."""
        def wanted() -> tuple[int | None, set[str]]:
            with self.db.session() as session:
                report_id = session.scalar(select(Report.id).where(Report.run_id == run_id))
                langs = wanted_languages(session) if report_id else set()
                for lang in langs:
                    self.ensure(session, report_id, lang)
                return report_id, langs

        report_id, langs = await run_in_threadpool(wanted)
        if report_id and langs:
            log.info("translating report %s into %s", report_id, ", ".join(sorted(langs)))

    async def translate(self, report_id: int, language: str) -> None:
        try:
            todo = await run_in_threadpool(self._begin, report_id, language)
            if todo is None:
                return
            usage = Usage()

            async def work(batch: dict[str, str]) -> None:
                assert self._semaphore is not None
                async with self._semaphore:
                    result = await self._batch(batch, language, usage)
                await run_in_threadpool(self._save, report_id, language, result, usage)

            await asyncio.gather(*(work(b) for b in batches(todo)))
            await run_in_threadpool(self._finish, report_id, language, None)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("translating report %s into %s failed", report_id, language)
            await run_in_threadpool(self._finish, report_id, language, str(exc)[:500])

    def _row(self, session, report_id: int, language: str) -> ReportTranslation | None:
        return session.scalar(select(ReportTranslation).where(ReportTranslation.report_id == report_id,
                                                              ReportTranslation.language == language))

    def _begin(self, report_id: int, language: str) -> dict[str, str] | None:
        with self.db.session() as session:
            report = session.get(Report, report_id)
            row = self._row(session, report_id, language)
            if report is None or row is None:
                return None
            perspectives = session.scalars(select(Perspective).where(Perspective.report_id == report_id)).all()
            segments = segments_for(report, list(perspectives))
            done = {k: v for k, v in (row.segments or {}).items() if k in segments}
            row.status, row.error, row.finished_at = "running", None, None
            row.segments, row.total_segments, row.done_segments = done, len(segments), len(done)
            session.commit()
            todo = {k: v for k, v in segments.items() if k not in done}
            log.info("report %s → %s: %d segments to translate (%d kept from before)",
                     report_id, language, len(todo), len(done))
            return todo

    def _save(self, report_id: int, language: str, result: dict[str, str], usage: Usage) -> None:
        with self._write_lock, self.db.session() as session:
            row = self._row(session, report_id, language)
            if row is None:
                return
            row.segments = {**(row.segments or {}), **result}  # a new dict, so the JSON column is written
            row.done_segments = len(row.segments)
            row.tokens_in, row.tokens_out, row.cost_usd = usage.prompt, usage.completion, round(usage.cost, 4)
            session.commit()

    def _finish(self, report_id: int, language: str, error: str | None) -> None:
        with self._write_lock, self.db.session() as session:
            row = self._row(session, report_id, language)
            if row is None:
                return
            row.finished_at = utcnow()
            if error:
                row.status, row.error = "failed", error
            else:
                row.status = "done"
                missing = row.total_segments - row.done_segments
                row.error = f"{missing} passages stayed in English" if missing else None
                log.info("report %s → %s done (%d/%d segments, $%.3f)", report_id, language,
                         row.done_segments, row.total_segments, row.cost_usd)
            session.commit()

    async def _batch(self, batch: dict[str, str], language: str, usage: Usage, tries: int = 2) -> dict[str, str]:
        result: dict[str, str] = {}
        todo = dict(batch)
        for _ in range(tries):
            if not todo:
                break
            got, truncated = await self._ask(todo, language, usage)
            if truncated and len(todo) > 1:  # the answer ran out of room: halve the batch
                items = list(todo.items())
                half = len(items) // 2
                for part in (items[:half], items[half:]):
                    result.update(await self._batch(dict(part), language, usage))
                return result
            result.update(got)
            todo = {k: v for k, v in todo.items() if k not in got}
        if todo and len(batch) > 1:  # what still failed gets one go on its own
            for key, text in todo.items():
                result.update(await self._batch({key: text}, language, usage, tries=1))
        return result

    async def _ask(self, todo: dict[str, str], language: str, usage: Usage) -> tuple[dict[str, str], bool]:
        keys = list(todo)
        payload = {str(i): todo[k] for i, k in enumerate(keys)}
        messages = [{"role": "system", "content": PROMPT.format(language=LANGUAGES[language])},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        content, raw_usage, finish = await self._complete(messages)
        usage.add(self.settings.deepseek_model, raw_usage)
        try:
            answer = json.loads(content)
        except ValueError:
            return {}, finish == "length"
        if not isinstance(answer, dict):
            return {}, False
        good = {}
        for i, key in enumerate(keys):
            value = answer.get(str(i))
            if isinstance(value, str) and value.strip() and citations_kept(todo[key], value):
                good[key] = value.strip("\n") if not key.startswith("md.") else value
        return good, finish == "length"

    async def _deepseek(self, messages: list[dict]) -> tuple[str, Any, str | None]:
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self.settings.deepseek_api_key,
                                       base_url=self.settings.deepseek_base_url, timeout=300, max_retries=0)
        delay = 5
        for _ in range(6):
            try:
                response = await self._client.chat.completions.create(
                    model=self.settings.deepseek_model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    max_tokens=8192,
                    temperature=0.7,  # careful wording over variety: higher settings let typos through
                    extra_body={"thinking": {"type": "disabled"}},  # plain translation needs no reasoning
                )
                choice = response.choices[0]
                return choice.message.content or "", response.usage, choice.finish_reason
            except (RateLimitError, APIConnectionError) as exc:
                err: Exception = exc
            except APIStatusError as exc:
                if exc.status_code < 500:
                    raise
                err = exc
            log.warning("DeepSeek translation call failed (%s), retrying in %ss", err, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
        raise RuntimeError("DeepSeek API kept failing")
