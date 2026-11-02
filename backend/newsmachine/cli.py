from __future__ import annotations

import argparse
import logging

from newsmachine.core.config import get_settings


def _serve(args: argparse.Namespace) -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "newsmachine.app:create_app",
        factory=True,
        host=args.host or settings.host,
        port=args.port or settings.port,
        reload=args.reload,
        reload_dirs=[str(settings.root / "backend" / "newsmachine")] if args.reload else None,
        # Only trust X-Forwarded-* from the local reverse proxy (Caddy, milestone 3).
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        log_level="info",
    )


def _code(_args: argparse.Namespace) -> None:
    from newsmachine.core.db import Database
    from newsmachine.core.security import ensure_access_code

    settings = get_settings()
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        print(ensure_access_code(session, settings.access_code_file))


def _migrate(_args: argparse.Namespace) -> None:
    from newsmachine.core.db import Database

    Database.from_settings(get_settings()).migrate()
    print("database is up to date")


def _backup(_args: argparse.Namespace) -> None:
    from newsmachine.core.db import Database
    from newsmachine.core.maintenance import run_maintenance

    settings = get_settings()
    db = Database.from_settings(settings)
    db.migrate()
    result = run_maintenance(settings, db)
    print(f"backup: {result.backup}")
    print(f"pruned {result.pruned_articles} old candidate articles and {result.pruned_evidence} old article texts")


def _quality(args: argparse.Namespace) -> None:
    from sqlalchemy import select

    from newsmachine.core.db import Database
    from newsmachine.core.models import Perspective, Report
    from newsmachine.research.quality import check_report

    settings = get_settings()
    db = Database.from_settings(settings)
    with db.session() as session:
        query = select(Report).order_by(Report.id.desc())
        query = query.where(Report.id.in_(args.reports)) if args.reports else query.limit(10)
        for report in session.scalars(query):
            perspectives = list(session.scalars(select(Perspective).where(Perspective.report_id == report.id)))
            q = check_report(report, perspectives, settings)
            if q["score"] is None:
                print(f"R{report.id} {report.title[:70]}: nothing new, not scored")
                continue
            print(f"R{report.id} {report.title[:70]}: {q['passed']}/{q['total']} checks passed")
            for c in q["checks"]:
                print(f"   {'ok ' if c['ok'] else 'NO '} {c['name']:16} {c['detail']}")


def _digest(args: argparse.Namespace) -> None:
    import asyncio

    from newsmachine.core.db import Database
    from newsmachine.research.digest import redo_digest
    from newsmachine.sources.registry import get_registry

    settings = get_settings()
    if not settings.deepseek_api_key:
        raise SystemExit("DEEPSEEK_API_KEY is not set in .env")
    db = Database.from_settings(settings)
    print(asyncio.run(redo_digest(settings, db, get_registry(), args.report)))


def _run(args: argparse.Namespace) -> None:
    import asyncio

    from newsmachine.app import _configure_logging, build_services
    from newsmachine.core.db import Database
    from newsmachine.core.models import Report, Run, Topic
    from newsmachine.research.orchestrator import ResearchPipeline
    from newsmachine.research.runner import RunExecutor

    _configure_logging()
    settings = get_settings()
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        topic = session.get(Topic, args.topic)
        if topic is None:
            raise SystemExit(f"No topic {args.topic}. Create one in the web app first.")
        run = Run(topic_id=topic.id, trigger="manual")
        session.add(run)
        session.commit()
        run_id = run.id
    services, tor = build_services(settings, db)
    executor = RunExecutor(db, 1, settings.max_run_attempts, ResearchPipeline(services))

    async def go() -> None:
        executor.start()
        try:
            await executor.run_to_completion(run_id)
        finally:
            await executor.shutdown()
            await services.fetcher.aclose()
            tor.stop()

    asyncio.run(go())
    with db.session() as session:
        run = session.get(Run, run_id)
        report = run.report
        print(f"run {run_id}: {run.status}  tokens in/cached/out {run.tokens_in}/{run.tokens_cached}/{run.tokens_out}"
              f"  cost ${run.cost_usd:.3f}")
        if run.error:
            print(run.error)
        if isinstance(report, Report):
            print(f"report {report.id}: {report.title}  →  /reports/{report.id}")


def _sources_check(args: argparse.Namespace) -> None:
    import asyncio

    from newsmachine.app import build_services
    from newsmachine.core.db import Database
    from newsmachine.fetch.extract import is_feed, parse_feed, scan_links
    from newsmachine.fetch.http import FetchError

    settings = get_settings()
    services, tor = build_services(settings, Database.from_settings(settings))
    outlets = [o for o in services.registry.outlets if (o.feeds or o.listing)
               and (not args.only or o.id in args.only)]

    async def check(outlet, url, semaphore):
        async with semaphore:
            try:
                result = await services.fetcher.get(url, route=outlet.route)
            except FetchError as exc:
                return outlet, url, None, "; ".join(exc.attempts)
            items = (parse_feed(result.content) if is_feed(result.content, result.content_type)
                     else scan_links(result.text, result.final_url))
            return outlet, url, len(items), result.route

    async def go():
        semaphore = asyncio.Semaphore(12)
        try:
            return await asyncio.gather(*(check(o, u, semaphore) for o in outlets for u in (*o.feeds, *o.listing)))
        finally:
            await services.fetcher.aclose()
            tor.stop()

    results = asyncio.run(go())
    bad = 0
    for outlet, url, count, info in sorted(results, key=lambda r: (r[2] is not None and r[2] > 0, r[0].id)):
        ok = bool(count)
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {outlet.id:18} {str(count if count is not None else '-'):>4} items  {info[:90]:90}  {url}")
    print()
    print(f"{len(results) - bad}/{len(results)} feeds working")


def _mcp(args: argparse.Namespace) -> None:
    """Serve the research tools over stdio for other MCP clients (e.g. Claude Desktop)."""
    import asyncio

    import httpx

    from newsmachine.app import build_services
    from newsmachine.core.db import Database
    from newsmachine.core.models import Run, Topic
    from newsmachine.mcp_server.server import build_server
    from newsmachine.mcp_server.toolkit import ResearchToolkit, ToolContext

    settings = get_settings()
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        if session.get(Topic, args.topic) is None:
            raise SystemExit(f"No topic {args.topic}.")
        run = Run(topic_id=args.topic, trigger="mcp", status="running")
        session.add(run)
        session.commit()
        run_id = run.id
    services, tor = build_services(settings, db)

    async def go() -> None:
        async with httpx.AsyncClient() as http:
            toolkit = ResearchToolkit(settings, db, services.registry, services.fetcher, http,
                                      ToolContext(run_id, args.topic))
            try:
                await build_server(toolkit).run_stdio_async()
            finally:
                await services.fetcher.aclose()
                tor.stop()

    asyncio.run(go())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="newsmachine")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the web app, API and scheduler")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--reload", action="store_true", help="auto-reload on code changes (dev)")
    serve.set_defaults(func=_serve)

    sub.add_parser("code", help="print the current one-time access code").set_defaults(func=_code)
    sub.add_parser("migrate", help="apply database migrations").set_defaults(func=_migrate)
    sub.add_parser("backup", help="back up the database now and prune old raw material").set_defaults(func=_backup)
    quality = sub.add_parser("quality", help="show the automatic quality checks for recent reports")
    quality.add_argument("reports", nargs="*", type=int, help="report ids (default: the 10 most recent)")
    quality.set_defaults(func=_quality)

    digest = sub.add_parser("digest", help="add story texts and section highlights to a report made before 0.7")
    digest.add_argument("report", type=int, help="report id")
    digest.set_defaults(func=_digest)

    run = sub.add_parser("run", help="research a topic now, in the foreground")
    run.add_argument("topic", type=int, help="topic id")
    run.set_defaults(func=_run)

    sources = sub.add_parser("sources", help="outlet registry tools")
    sources_sub = sources.add_subparsers(dest="sources_command", required=True)
    check = sources_sub.add_parser("check", help="test every feed and listing page")
    check.add_argument("only", nargs="*", help="limit to these outlet ids")
    check.set_defaults(func=_sources_check)

    mcp = sub.add_parser("mcp", help="serve the research tools over stdio (MCP)")
    mcp.add_argument("--topic", type=int, required=True, help="topic whose memory the tools use")
    mcp.set_defaults(func=_mcp)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
