FROM python:3.13-slim

# Pinned tool image; update deliberately.
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY bot ./bot
COPY data ./data

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

# Long polling, exactly one instance (it takes a database lock).
CMD ["python", "-m", "bot.main"]
