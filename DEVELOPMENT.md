# Development guide

Follow [local setup and all check commands](README.md). Run commands from the relevant application directory. Keep Python code Ruff-formatted with explicit types at API boundaries. Use strict TypeScript, server components by default and client components for browser state. Keep tests next to web components and split Python tests by unit and integration scope.

## Dependencies

Use uv add or uv add --dev and npm install or npm install -D. Review and include both manifest and corresponding lockfile. CI uses uv sync --locked and npm ci. Use npm run typecheck to generate Next types before tsc on a clean checkout. shadcn/ui uses components.json, Tailwind v4 and the cn utility. Add components only when used. ESLint 10 uses the Next plugin directly to avoid incompatible preset peers.

A Windows Python 3.12 dry run constrained by the runtime lock resolved mcp 1.30.0 and langgraph 1.3.5 together. Neither is installed. This checks packaging only. Recheck Linux resolution, SDK transport, lifespan, auth, streaming and cancellation before integration. See the [official SDK](https://github.com/modelcontextprotocol/python-sdk) and [LangGraph quickstart](https://docs.langchain.com/oss/python/langgraph/quickstart).

```powershell
uv export --locked --no-dev --no-emit-project --no-hashes | Set-Content -Encoding ascii "$env:TEMP/twiggy-check.txt"
uv pip install --dry-run -c "$env:TEMP/twiggy-check.txt" "mcp>=1,<2" "langgraph>=1,<2"
```

## Database and migrations

Use a percent-encoded PostgreSQL URL with explicit host and database. The backend accepts postgresql or postgresql+asyncpg and normalizes the driver. For Supabase use a direct connection where IPv6 is reachable, or session pooling for IPv4. Follow the project's certificate instructions, using asyncpg-compatible TLS options such as ssl=verify-full with the required CA installed. Translate libpq-specific parameters before use. Budget SQLAlchemy pool connections across workers. Avoid transaction pooling with this prepared-statement configuration. Prefer direct access for DDL. See [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres).

Alembic selects MIGRATION_DATABASE_URL first, then DATABASE_URL. The runtime ignores the override. Use a separate DDL role where possible. Offline SQL can run without a URL. Confirm the target privately before any online command. Phase 1 has empty metadata and no revisions.

```sh
uv run alembic heads
uv run alembic upgrade head --sql
# Future phases only, against a dedicated development database
uv run alembic current
uv run alembic revision --autogenerate -m "describe change"
# Review generated upgrade and downgrade before applying
uv run alembic upgrade head
uv run alembic downgrade -1
```

Import future mapped classes before Alembic reads Base.metadata. Services own transaction boundaries. get_session rolls back on errors and closes on exit. Never commit implicitly in routes or at startup.

## Errors and logs

Return safe error.code, error.message and request_id for REST failures. Preserve status and protocol headers. Keep MCP responses native. Emit JSON request records with method, route template, status and request ID. The launcher disables server access logs to avoid raw query strings. DEBUG never enables tracebacks. Keep secrets in ignored environment files or a deployment secret store. Never log settings, tokens, bodies or SQL parameters. Treat IDs as correlation data only.

## Next phases

Follow [the architecture](ARCHITECTURE.md). Test isolation and race conditions before enabling writes. Avoid network dependencies in routine tests. Update requirements and the build log with real outcomes. Keep credentials out of frontend builds, test fixtures and CI. Never derive official data columns from guesses.
