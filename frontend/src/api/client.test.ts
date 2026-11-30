import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getConversation, getDashboard, sendDraft } from './client'
import { API_BASE_URL } from './config'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('cliente de la API', () => {
  it('pide el panel a la URL base configurada', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ recent_activity: [], metrics: { total_queries: 0, total_disruptions: 0, severity_distribution: {} }, notifications: [] }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const dashboard = await getDashboard()

    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE_URL}/dashboard`, undefined)
    expect(dashboard.metrics.total_queries).toBe(0)
  })

  it('lanza ApiError con el código HTTP si la respuesta no es correcta', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({}, 409)))

    const error = await sendDraft(5).catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(409)
  })

  it('devuelve null si la conversación ya no existe', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Not found' }, 404)))

    await expect(getConversation('borrada')).resolves.toBeNull()
  })
})
