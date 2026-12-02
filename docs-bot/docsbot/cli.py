"""Command line: docsbot init-db | add-user | ingest | ask | serve."""

import argparse
import os
import sys
from pathlib import Path
from collections.abc import Callable, Mapping

from docsbot import db
from docsbot.config import Settings, resolve_env
from docsbot.ingest import ingest_path
from docsbot.llm import LocalLLM
from docsbot.rag import answer_question


def _groups(raw: str) -> list[str]:
    return sorted({g.strip() for g in raw.split(",") if g.strip()})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="docsbot", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="create tables (safe to re-run)")
    p = sub.add_parser("add-user", help="create a user and print their API key")
    p.add_argument("username")
    p.add_argument("--groups", default="everyone", help="comma-separated, default: everyone")
    p = sub.add_parser("remove-user", help="revoke a user's access")
    p.add_argument("username")
    sub.add_parser("list-users", help="show users and their groups")
    p = sub.add_parser("purge-audit", help="delete audit entries past a retention period")
    p.add_argument("--older-than-days", type=int, required=True)
    p = sub.add_parser("ingest", help="index a file or folder (re-run to pick up changes)")
    p.add_argument("path", type=Path)
    p.add_argument("--groups", required=True, help="comma-separated groups allowed to see it")
    p.add_argument("--prune", action="store_true", help="forget files deleted from the folder")
    p = sub.add_parser("ask", help="ask a question as a given user")
    p.add_argument("--as", dest="username", required=True)
    p.add_argument("question")
    p = sub.add_parser("serve", help="run the web app")
    p.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to serve your network")
    p.add_argument("--port", type=int, default=8000)
    return parser


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    llm_factory: Callable[[Settings], object] = LocalLLM.from_settings,
) -> int:
    args = _parser().parse_args(argv)
    settings = Settings.from_env(resolve_env(os.environ) if env is None else env)

    if args.command == "serve":
        import uvicorn

        from docsbot.api import create_app

        uvicorn.run(create_app(settings, llm=llm_factory(settings)), host=args.host, port=args.port)
        return 0

    with db.connect(settings.database_url) as conn:
        if args.command == "init-db":
            db.init_schema(conn, settings.embed_dim)
            print(f"Database ready (embedding size {settings.embed_dim}).")
        elif args.command == "add-user":
            key = db.create_user(conn, args.username, _groups(args.groups))
            print(f"API key for {args.username} (shown once, store it safely):\n{key}")
        elif args.command == "remove-user":
            if not db.delete_user(conn, args.username):
                print(f"No user named {args.username!r}")
                return 1
            print(f"Removed {args.username}; their API key no longer works.")
        elif args.command == "purge-audit":
            removed = db.purge_audit(conn, older_than_days=args.older_than_days)
            print(f"{removed} audit entries removed")
        elif args.command == "list-users":
            for listed in db.list_users(conn):
                print(f"{listed.username}\t{', '.join(listed.groups)}")
        elif args.command == "ingest":
            report = ingest_path(
                conn, llm_factory(settings), args.path, _groups(args.groups), prune=args.prune
            )
            print(
                f"{report.added} added, {report.updated} updated, "
                f"{report.unchanged} unchanged, {report.removed} removed"
            )
            for path, reason in report.failed:
                print(f"  skipped {path}: {reason}")
        elif args.command == "ask":
            user = db.user_by_username(conn, args.username)
            if user is None:
                print(f"No user named {args.username!r}")
                return 1
            llm = llm_factory(settings)
            result = answer_question(conn, llm, user, args.question, settings.top_k)
            print(result.text)
            for s in result.sources:
                print(f"  [{s.number}] {s.title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
