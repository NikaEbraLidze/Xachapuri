FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY contracts ./contracts
COPY services ./services
COPY solana/adapter ./solana/adapter

EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", "services.gatekeeper.main:app", "--host", "0.0.0.0", "--port", "8000"]
