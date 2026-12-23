import argparse
import asyncio
import csv
import json
from pathlib import Path

from asyncpg import PostgresError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import create_engine, postgres_url

from .files import intents, load, write
from .store import ingest, stats, verify
from .synthetic import generate


async def run(args):
    if args.command == "intents":
        return {"intents": len(intents(args.path))}
    if args.command == "generate":
        data = generate()
        write(args.path, args.format, data)
    elif args.command in {"validate", "import"}:
        data = load(args.path, args.format)
    if args.command in {"generate", "validate"}:
        return {
            "source": data.source,
            "restaurants": len(data.restaurants),
            "dishes": len(data.dishes),
        }
    settings = Settings()
    if not settings.database_url:
        raise ValueError("Set DATABASE_URL for database commands")
    target = postgres_url(settings.database_url)
    if getattr(args, "replace_synthetic", False) and (
        settings.app_env != "development"
        or (
            (
                target.host not in {"localhost", "127.0.0.1", "::1"}
                or target.query
                or target.database not in {"twiggy", "twiggy_dev", "twiggy_test"}
            )
            and not args.configured_development
        )
        or data.source != "official"
    ):
        raise ValueError(
            "Replacement requires development, official input and an allowed or explicitly configured database"
        )
    engine = create_engine(settings.database_url)
    try:
        async with AsyncSession(engine) as session:
            if args.command == "import":
                return await ingest(
                    session, data, dry_run=args.dry_run, replace=args.replace_synthetic
                )
            return await (
                verify(session) if args.command == "verify" else stats(session)
            )
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Twiggy catalogue management. Run python -m app.ingestion COMMAND --help for options.",
        epilog="Example: python -m app.ingestion generate ../data/raw/synthetic --format csv",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in {
        "generate": "Write SYNTHETIC development files to a new directory",
        "validate": "Validate both files without a database",
        "import": "Merge a validated catalogue in one transaction",
    }.items():
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument(
            "path", type=Path, help="Directory containing restaurants and dishes files"
        )
        cmd.add_argument(
            "--format",
            choices=["json", "csv"],
            default="json",
            help="CSV list and object fields use JSON encoding. Blank means unknown.",
        )
        if name == "import":
            cmd.add_argument(
                "--configured-development",
                action="store_true",
                help="Allow explicit synthetic retirement in the configured remote development database",
            )
            cmd.add_argument(
                "--dry-run",
                action="store_true",
                help="Execute and roll back the whole import",
            )
            cmd.add_argument(
                "--replace-synthetic",
                action="store_true",
                help="Development only. Retire synthetic restaurants while preserving references and history",
            )
    commands.add_parser("stats", help="Count active catalogue records by scope")
    commands.add_parser("verify", help="Check integrity and synthetic counts")
    commands.add_parser(
        "intents", help="Validate a separate evaluation file without importing it"
    ).add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(asyncio.run(run(args))))
    except (SQLAlchemyError, PostgresError, OSError) as exc:
        parser.exit(
            1,
            f"File or database operation failed ({type(exc).__name__}). Check path, permissions, connection and migrations.\n",
        )
    except (ValueError, csv.Error) as exc:
        parser.exit(1, f"Validation failed: {exc}\n")


if __name__ == "__main__":
    main()
