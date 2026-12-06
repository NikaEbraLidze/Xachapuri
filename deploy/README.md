# GAIA DevOps & VPS Deployment

This folder contains the server bootstrap, reverse-proxy routing (Caddy HTTPS), and deployment scripts for the GAIA Agent Wallet stack.

## Recommended Server

A single **Ubuntu 24.04 LTS (x86_64)** VPS is sufficient for all services and Devnet builds:
- **CPU:** 4 vCPU (2 vCPU minimum)
- **RAM:** 8 GB (4 GB minimum, 8 GB prevents OOM during Docker/Rust/Next.js builds)
- **Disk:** 60 GB+ SSD/NVMe
- **Network:** Public IPv4 + DNS A-record pointing your domain (or `nip.io` / `sslip.io` / DuckDNS) to the VPS IP so Caddy can issue a Let's Encrypt TLS certificate for Flitt/Stripe webhooks.

## 1. Local Development with Docker

```bash
cp .env.example .env
docker compose up --build
```

Services started by default:
- `postgres` on `127.0.0.1:5432`
- `gatekeeper` on `http://localhost:8000/docs`
- `solana-adapter` on `http://localhost:8005/docs`
- `payments` on the internal Docker network at `payments:8010`; Caddy exposes its health/order API under `/pay/` and provider callbacks at `/v1/webhooks/*`.

Uncomment the `wallet`, `agent`, `merchant`, and `payments` entries in [docker-compose.yml](../docker-compose.yml) and [deploy/Caddyfile](Caddyfile) as each teammate finishes their service.

## 2. First-Time VPS Setup

SSH into the fresh Ubuntu 24.04 server as a sudo-capable user:

```bash
git clone https://github.com/NikaEbraLidze/Xachapuri.git GAIA
cd GAIA
chmod +x deploy/setup-server.sh deploy/deploy.sh
./deploy/setup-server.sh
```

Log out and back in so the `docker` group and `~/.cargo/env` / Solana PATH take effect.

## 3. Configure `.env` and Deploy

```bash
cp .env.example .env
# Edit .env: set DOMAIN, SOLANA_RPC_URL, PAYMENT_PUBLIC_BASE_URL, and checkout return URLs.
# For the hosted wallet, use https://<DOMAIN>/checkout/success and /checkout/cancel.
./deploy/deploy.sh
```

Verify external HTTPS routing:
```bash
curl https://<DOMAIN>/api/gatekeeper/health
curl https://<DOMAIN>/api/solana/health
curl https://<DOMAIN>/pay/health
```

Set `PAYMENT_PUBLIC_BASE_URL=https://<DOMAIN>` so Flitt can POST to
`https://<DOMAIN>/v1/webhooks/flitt`. The callback route is server-to-server;
the browser return URLs are separate. Never point Flitt's callback at
`localhost`.
