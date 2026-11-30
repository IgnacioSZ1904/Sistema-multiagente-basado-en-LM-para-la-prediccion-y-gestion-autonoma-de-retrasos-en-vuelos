/** Texto de un error capturado (en TS, lo que llega a un `catch` es `unknown`). */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
