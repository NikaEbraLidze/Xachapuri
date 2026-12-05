#!/usr/bin/env bash
set -euo pipefail

# Idempotent VPS bootstrap for Ubuntu 24.04 LTS (x86_64).
# Installs Docker, UFW rules, uv, Node.js 22, Rust, Solana/Agave CLI, and Anchor 0.30.1.

if [[ "${EUID}" -eq 0 ]]; then
  SUDO=""
else
  SUDO="sudo"
fi

echo "==> [1/6] Installing system packages..."
${SUDO} apt-get update -y
${SUDO} apt-get install -y --no-install-recommends \
  ca-certificates \
  curl \
  git \
  jq \
  ufw \
  build-essential \
  pkg-config \
  libssl-dev \
  libudev-dev \
  llvm \
  libclang-dev \
  protobuf-compiler

echo "==> [2/6] Configuring UFW firewall (22, 80, 443)..."
${SUDO} ufw allow 22/tcp
${SUDO} ufw allow 80/tcp
${SUDO} ufw allow 443/tcp
${SUDO} ufw --force enable

echo "==> [3/6] Installing Docker Engine & Compose plugin..."
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | ${SUDO} sh
fi
if [[ -n "${SUDO}" ]]; then
  ${SUDO} usermod -aG docker "${USER}" || true
fi

echo "==> [4/6] Installing uv and Node.js 22 + Yarn..."
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
if ! command -v node >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | ${SUDO} -E bash -
  ${SUDO} apt-get install -y nodejs
fi
if ! command -v yarn >/dev/null 2>&1; then
  ${SUDO} npm install -g yarn
fi

echo "==> [5/6] Installing Rust toolchain..."
if [[ ! -f "${HOME}/.cargo/env" ]]; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
fi
# shellcheck source=/dev/null
source "${HOME}/.cargo/env"
rustup update stable

echo "==> [6/6] Installing Solana (Agave) CLI and Anchor 0.30.1..."
if ! command -v solana >/dev/null 2>&1; then
  sh -c "$(curl -sSfL https://release.anza.xyz/v2.1.15/install)"
fi
export PATH="${HOME}/.local/share/solana/install/active_release/bin:${PATH}"

if ! command -v avm >/dev/null 2>&1; then
  cargo install --git https://github.com/coral-xyz/anchor avm --locked --force
fi
avm install 0.30.1
avm use 0.30.1

echo ""
echo "========================================================"
echo "VPS setup complete! Open a new shell (or source ~/.cargo/env) and verify:"
echo "  docker --version && docker compose version"
echo "  uv --version && node --version && yarn --version"
echo "  rustc --version && solana --version && anchor --version"
echo ""
echo "Next steps:"
echo "  1. Clone repo and copy .env.example -> .env"
echo "  2. Set DOMAIN, SOLANA_RPC_URL (Helius/QuickNode), and provider test keys in .env"
echo "  3. Generate/fund Devnet deploy keypair: solana-keygen new && solana config set --url devnet"
echo "  4. Build & deploy Anchor program in solana/: anchor build && anchor keys sync && anchor build && anchor deploy"
echo "  5. Start stack: ./deploy/deploy.sh"
echo "========================================================"
