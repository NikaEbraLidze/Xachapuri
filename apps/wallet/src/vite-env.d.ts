/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
  readonly VITE_AGENT_API_BASE?: string;
  readonly VITE_WALLET_BANK_DEMO?: string;
  readonly VITE_WALLET_MODE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
