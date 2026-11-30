/// <reference types="vite/client" />

// Variables de entorno propias: así `import.meta.env.VITE_API_BASE_URL` está tipada.
interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
