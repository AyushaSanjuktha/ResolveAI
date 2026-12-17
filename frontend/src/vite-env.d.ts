/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL for API requests. Empty means relative (dev proxy). */
  readonly VITE_API_BASE_URL: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}