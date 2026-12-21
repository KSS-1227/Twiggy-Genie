FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/srv/.venv/bin:$PATH" HOST=0.0.0.0
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache && useradd --create-home twiggy
COPY app app
COPY alembic.ini .
COPY migrations migrations
USER twiggy
EXPOSE 8000
CMD ["python", "-m", "app.main"]
