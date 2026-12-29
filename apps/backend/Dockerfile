FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml ./
RUN uv sync --no-dev
COPY marketing_manager/ ./marketing_manager/
ENV PATH="/app/.venv/bin:$PATH"
CMD ["sh", "-c", "exec uvicorn marketing_manager.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
