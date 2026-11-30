/**
 * URL base de la API (evolutivo B9-frontend-typescript).
 *
 * Vite expone a la aplicación las variables de entorno que empiezan por
 * `VITE_` a través de `import.meta.env`, sustituyéndolas al compilar.
 * Si no se define (ver `.env.example`), se usa el backend local.
 */
export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api'
