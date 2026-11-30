import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConversationList } from './ConversationList'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ConversationList', () => {
  it('lista las conversaciones y avisa al seleccionar una', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify([
            { id: 'c1', title: 'Retrasos en ATL', created_at: '2026-11-30T09:00:00', updated_at: '2026-11-30T09:05:00' },
          ]),
        ),
      ),
    )
    const onSelect = vi.fn()

    render(<ConversationList activeId={null} onSelect={onSelect} onNew={() => {}} refreshKey={0} />)
    await userEvent.click(await screen.findByText('Retrasos en ATL'))

    expect(onSelect).toHaveBeenCalledWith('c1')
  })

  it('muestra el estado vacío', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('[]')))

    render(<ConversationList activeId={null} onSelect={() => {}} onNew={() => {}} refreshKey={0} />)

    expect(await screen.findByText('Sin conversaciones todavía.')).toBeInTheDocument()
  })
})
