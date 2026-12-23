/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional API origin. Empty in development: Vite proxies /api and /health. Never a secret. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
