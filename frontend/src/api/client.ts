/**
 * Cliente tipado de la API de SGIDA (evolutivo B9-frontend-typescript).
 *
 * Los tipos salen de `schema.d.ts`, generado desde el OpenAPI del backend
 * con `npm run gen:api`. Si el backend cambia un campo, este fichero (y
 * los componentes que lo usan) dejan de compilar.
 */
import { API_BASE_URL } from './config'
import type { components } from './schema'

type Schemas = components['schemas']

export type HealthResponse = Schemas['HealthResponse']
export type DashboardResponse = Schemas['DashboardResponse']
export type ActivityEntry = Schemas['ActivityEntry']
export type NotificationEntry = Schemas['NotificationEntry']
export type RoutesResponse = Schemas['RoutesResponse']
export type ConversationSummary = Schemas['ConversationSummary']
export type ConversationDetail = Schemas['ConversationDetail']
export type MessageOut = Schemas['MessageOut']
export type DraftOut = Schemas['DraftOut']
export type ProgressStep = Schemas['ProgressStep']
export type QueryRequest = Schemas['QueryRequest']
export type QueryResponse = Schemas['QueryResponse']
export type DraftSendResponse = Schemas['DraftSendResponse']

/** Error HTTP con el código de estado, para que quien llama decida (p. ej. 404 o 409). */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, errorMessage: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
  if (!response.ok) throw new ApiError(response.status, errorMessage)
  return (await response.json()) as T
}

export function getHealth(): Promise<HealthResponse> {
  return request('/health', 'No se pudo consultar el estado del backend')
}

export function getDashboard(): Promise<DashboardResponse> {
  return request('/dashboard', 'No se pudo cargar el panel de estado')
}

export function getRoutes(): Promise<RoutesResponse> {
  return request('/routes', 'No se pudieron cargar las rutas')
}

export function listConversations(): Promise<ConversationSummary[]> {
  return request('/conversations', 'No se pudo cargar el historial')
}

/** Devuelve `null` si la conversación ya no existe (404). */
export async function getConversation(id: string): Promise<ConversationDetail | null> {
  try {
    return await request<ConversationDetail>(
      `/conversations/${encodeURIComponent(id)}`,
      'No se pudo cargar la conversación',
    )
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export function sendDraft(draftId: number): Promise<DraftSendResponse> {
  return request(`/drafts/${draftId}/send`, 'No se pudo enviar la notificación', { method: 'POST' })
}

export function queryStreamUrl(): string {
  return `${API_BASE_URL}/query/stream`
}
