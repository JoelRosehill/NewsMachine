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

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
