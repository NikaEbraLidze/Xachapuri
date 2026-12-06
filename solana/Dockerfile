FROM node:22-bookworm-slim AS solana-node

WORKDIR /app/solana
COPY solana/package.json solana/package-lock.json ./
RUN npm ci

FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY --from=solana-node /usr/local/bin/node /usr/local/bin/node
COPY --from=solana-node /app/solana/node_modules ./solana/node_modules

COPY contracts ./contracts
COPY services ./services
COPY solana/package.json ./solana/package.json
COPY solana/tsconfig.json ./solana/tsconfig.json
COPY solana/adapter ./solana/adapter
COPY solana/idl ./solana/idl
COPY solana/scripts ./solana/scripts

RUN node -v && node solana/node_modules/tsx/dist/cli.mjs --version

EXPOSE 8005

CMD ["uv", "run", "--no-sync", "uvicorn", "solana.adapter.main:app", "--host", "0.0.0.0", "--port", "8005"]
