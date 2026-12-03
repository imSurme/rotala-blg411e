/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Map tile address with {z}, {x} and {y}; OpenStreetMap's when empty (NFR-29). */
  readonly VITE_TILE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
