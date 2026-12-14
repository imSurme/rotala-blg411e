/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The API's address, e.g. https://rotala-api.onrender.com; unset in development (Q-50). */
  readonly VITE_API_BASE_URL?: string
  /** Map tile address with {z}, {x} and {y}; OpenStreetMap's when empty (NFR-29). */
  readonly VITE_VECTOR_URL?: string
  readonly VITE_TILE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
