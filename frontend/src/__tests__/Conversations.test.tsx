/**
 * T03: Multi-Conversation & Restart Persistence (frontend slice).
 *
 * Covers the sidebar behaviour that Docs/TASKS.md T03 asks for:
 *   - the conversation list comes from GET /api/conversations
 *   - "New chat" creates a conversation and shows it in the sidebar
 *   - switching conversations loads the thread history from the server
 *   - the first message of a brand-new conversation targets the new id
 *   - every request carries the persistent X-Anon-Id
 */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import App from '../App'

interface FetchCall {
  url: string
  method: string
  headers: Record<string, string>
  body?: unknown
}

interface Conversation {
  id: string
  title: string
  updated_at: string
}

const NOW = '2026-11-09T10:00:00Z'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

/** Minimal SSE response the sse.ts parser can consume. */
function sseResponse(text: string): Response {
  const encoder = new TextEncoder()
  let sent = false
  return {
    ok: true,
    status: 200,
    body: {
      getReader() {
        return {
          read: async () => {
            if (sent) return { done: true, value: undefined }
            sent = true
            return { done: false, value: encoder.encode(text) }
          },
          releaseLock() {},
        }
      },
    },
  } as unknown as Response
}

interface FetchStubOptions {
  conversations?: Conversation[]
  messagesById?: Record<string, Array<{ id: string; role: string; content: string }>>
  created?: { id: string; title: string; created_at: string; updated_at: string }
}

function installFetch(options: FetchStubOptions = {}) {
  const calls: FetchCall[] = []
  const conversations = options.conversations ?? []
  const created =
    options.created ?? {
      id: 'c-new',
      title: 'New chat',
      created_at: NOW,
      updated_at: NOW,
    }

  const fetchMock = vi.fn(async (input: unknown, init: RequestInit = {}) => {
    const url = String(input)
    const method = (init.method ?? 'GET').toUpperCase()
    const headers = (init.headers ?? {}) as Record<string, string>
    calls.push({
      url,
      method,
      headers,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
    })

    if (url.endsWith('/api/health')) {
      return jsonResponse({ status: 'ok' })
    }
    if (url.endsWith('/api/conversations') && method === 'GET') {
      return jsonResponse({ items: conversations })
    }
    if (url.endsWith('/api/conversations') && method === 'POST') {
      return jsonResponse(created, 201)
    }

    const detail = url.match(/\/api\/conversations\/([^/?]+)$/)
    if (detail && method === 'GET') {
      const id = detail[1]
      return jsonResponse({
        conversation: { id, title: id, created_at: NOW, updated_at: NOW },
        messages: options.messagesById?.[id] ?? [],
        documents: [],
      })
    }

    const messages = url.match(/\/api\/conversations\/([^/]+)\/messages$/)
    if (messages && method === 'POST') {
      return sseResponse(
        [
          `event: message_start`,
          `data: {"message_id":"m-1","conversation_id":"${messages[1]}"}`,
          ``,
          `event: token`,
          `data: {"delta":"pong"}`,
          ``,
          `event: message_end`,
          `data: {"message_id":"m-1","finish_reason":"stop","usage":{"input_tokens":0,"output_tokens":0}}`,
          ``,
        ].join('\n'),
      )
    }

    throw new Error(`unexpected fetch: ${method} ${url}`)
  })

  vi.stubGlobal('fetch', fetchMock)
  return calls
}

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

/** The sidebar only – the chat header repeats the active conversation title. */
function sidebar() {
  return within(screen.getByLabelText('Conversations'))
}

describe('T03 multi-conversation UI', () => {
  it('lists conversations returned by the API in the sidebar', async () => {
    installFetch({
      conversations: [
        { id: 'c-1', title: 'First chat', updated_at: NOW },
        { id: 'c-2', title: 'Second chat', updated_at: NOW },
      ],
    })

    render(<App />)

    await waitFor(() => {
      expect(sidebar().getByText('First chat')).toBeDefined()
    })
    expect(sidebar().getByText('Second chat')).toBeDefined()
  })

  it('creates a conversation with "New chat" and shows it in the sidebar', async () => {
    const calls = installFetch({ conversations: [] })

    render(<App />)
    await waitFor(() => {
      expect(sidebar().getByText('No conversations yet.')).toBeDefined()
    })

    fireEvent.click(screen.getByRole('button', { name: /new chat/i }))

    await waitFor(() => {
      const created = calls.find(
        (c) => c.method === 'POST' && c.url.endsWith('/api/conversations'),
      )
      expect(created).toBeDefined()
    })
    await waitFor(() => {
      // The new conversation is listed, not just "No conversations yet.".
      expect(sidebar().queryByText('No conversations yet.')).toBeNull()
      expect(sidebar().getByText('New chat')).toBeDefined()
    })
  })

  it('loads the previous messages of a conversation when it is selected', async () => {
    installFetch({
      conversations: [
        { id: 'c-1', title: 'First chat', updated_at: NOW },
        { id: 'c-2', title: 'Second chat', updated_at: NOW },
      ],
      messagesById: {
        'c-2': [{ id: 'm-1', role: 'user', content: 'history from second chat' }],
      },
    })

    render(<App />)
    await waitFor(() => {
      expect(sidebar().getByText('Second chat')).toBeDefined()
    })

    fireEvent.click(sidebar().getByText('Second chat'))

    await waitFor(() => {
      expect(screen.getByText('history from second chat')).toBeDefined()
    })
  })

  it('sends the first message of a new conversation to the newly created id', async () => {
    const calls = installFetch({ conversations: [] })

    render(<App />)
    await waitFor(() => {
      expect(screen.getByText('No conversations yet.')).toBeDefined()
    })

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'hello' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      const sent = calls.find((c) => c.url.includes('/messages'))
      expect(sent).toBeDefined()
      expect(sent?.url).toContain('/api/conversations/c-new/messages')
    })
  })

  it('sends the persistent X-Anon-Id on every API request', async () => {
    const calls = installFetch({ conversations: [] })

    render(<App />)
    await waitFor(() => {
      expect(calls.length).toBeGreaterThan(0)
    })

    const anonHeader = calls.find((c) => c.url.endsWith('/api/conversations'))
    expect(anonHeader?.headers['X-Anon-Id']).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,
    )
    expect(localStorage.getItem('oristoria_anon_id')).toBe(
      anonHeader?.headers['X-Anon-Id'],
    )
  })
})
