/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The API's address, e.g. https://rotala-api.onrender.com; unset in development (Q-50). */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
