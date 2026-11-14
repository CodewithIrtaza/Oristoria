/**
 * useChatStream – owns the message list and streaming state machine.
 *
 * The hook owns the thread history too: whenever the active conversation
 * changes it reloads the messages from the server (they live in the
 * LangGraph checkpointer, not in the browser).
 *
 * `send` takes the target conversation id explicitly so a message sent
 * right after creating a conversation can never land on a stale id.
 * Stop-button abort arrives in Task 4; the hook already builds on
 * AbortController for that.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { getConversation, sendMessageStream, type ServerMessage } from '../api/client'
import { parseSSEStream } from '../api/sse'

export interface ChatMessage {
  /** Server message id when known (stable React key), temp id otherwise. */
  id: string
  role: 'user' | 'assistant'
  content: string
  stopped?: boolean
  error?: string
  tools?: Array<{ name: string; chunks: number }>
}

export interface ChatStream {
  messages: ChatMessage[]
  streaming: boolean
  send: (conversationId: string, content: string) => Promise<void>
  stop: () => void
  errorBanner: string | null
  dismissError: () => void
}

let tempId = 0

function toChatMessages(messages: ServerMessage[]): ChatMessage[] {
  return messages.map((m) => ({
    id: m.id,
    role: m.role,
    content: m.content,
    stopped: m.stopped,
    tools: m.tools,
  }))
}

export function useChatStream(
  conversationId: string | null,
  anonId: string,
): ChatStream {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [streaming, setStreaming] = useState(false)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)
  const controller = useRef<AbortController | null>(null)

  // Reload the thread history whenever the active conversation changes.
  useEffect(() => {
    let cancelled = false
    setMessages([])
    if (!conversationId) return () => { cancelled = true }
    void (async () => {
      try {
        const detail = await getConversation(conversationId, anonId)
        if (!cancelled) setMessages(toChatMessages(detail.messages))
      } catch {
        if (!cancelled) setMessages([])
      }
    })()
    return () => {
      cancelled = true
    }
  }, [conversationId, anonId])

  const stop = useCallback(() => {
    controller.current?.abort()
    controller.current = null
    setStreaming(false)
  }, [])

  const dismissError = useCallback(() => {
    setErrorBanner(null)
  }, [])

  const send = useCallback(
    async (targetId: string, content: string) => {
      const text = content.trim()
      if (!text || !targetId || controller.current) return

      tempId += 1
      setMessages((prev) => [
        ...prev,
        { id: `user-${tempId}`, role: 'user', content: text },
        { id: `assistant-${tempId}`, role: 'assistant', content: '', tools: [] },
      ])
      setStreaming(true)
      controller.current = new AbortController()

      try {
        const response = await sendMessageStream(
          targetId,
          text,
          anonId,
          controller.current.signal,
        )
        for await (const ev of parseSSEStream(response)) {
          if (ev.event === 'message_start' || ev.event === 'message_end') {
            // The server id is the stable React key; set it once the
            // stream names the message. Both events carry message_id.
            const messageId = String((ev.data as { message_id: string }).message_id)
            setMessages((prev) => patchLastAssistant(prev, (m) => ({ ...m, id: messageId })))
          } else if (ev.event === 'token') {
            const delta = String((ev.data as { delta: string }).delta)
            setMessages((prev) => patchLastAssistant(prev, (m) => ({ ...m, content: m.content + delta })))
          } else if (ev.event === 'tool_start') {
            const data = ev.data as { tool_name: string; tool_call_id: string }
            setMessages((prev) => patchLastAssistant(prev, (m) => ({
              ...m,
              tools: [...(m.tools || []), { name: data.tool_name, chunks: 0 }],
            })))
          } else if (ev.event === 'tool_end') {
            const data = ev.data as { tool_name: string; tool_call_id: string; chunks: number }
            setMessages((prev) => patchLastAssistant(prev, (m) => ({
              ...m,
              tools: (m.tools || []).map(t =>
                t.name === data.tool_name ? { ...t, chunks: data.chunks } : t
              ),
            })))
          } else if (ev.event === 'error') {
            const data = ev.data as { message?: string; error?: { message?: string; code?: string } }
            const message = data.message ?? data.error?.message ?? 'Stream failed'
            const code = data.error?.code
            // Show banner for rate limit / busy / service unavailable
            if (code === 'rate_limited' || code === 'busy' || code === 'service_unavailable') {
              setErrorBanner(message)
            }
            setMessages((prev) => patchLastAssistant(prev, (m) => ({ ...m, error: message })))
          }
        }
      } catch (err) {
        // Ignore AbortError - it's expected when the user clicks Stop.
        if (err instanceof Error && err.name === 'AbortError') {
          return
        }
        setMessages((prev) =>
          patchLastAssistant(prev, (m) => ({
            ...m,
            error: err instanceof Error ? err.message : 'Stream failed',
          })),
        )
      } finally {
        controller.current = null
        setStreaming(false)
      }
    },
    [anonId],
  )

  return { messages, streaming, send, stop, errorBanner, dismissError }
}

/** Patch the trailing assistant bubble – the one currently streaming. */
function patchLastAssistant(
  messages: ChatMessage[],
  patch: (m: ChatMessage) => ChatMessage,
): ChatMessage[] {
  let last = -1
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (messages[i].role === 'assistant') {
      last = i
      break
    }
  }
  if (last === -1) return messages
  return messages.map((m, i) => (i === last ? patch(m) : m))
}
