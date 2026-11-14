/** useMemory – manages cross-conversation memory list and deletion. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { listMemory, deleteMemory, type MemoryItem } from '../api/client'

export interface UseMemory {
  memories: MemoryItem[]
  loading: boolean
  error: string | null
  refresh: () => Promise<void>
  clear: () => Promise<void>
}

export function useMemory(anonId: string): UseMemory {
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const initialized = useRef(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const { items } = await listMemory(anonId)
      setMemories(items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load memories')
    } finally {
      setLoading(false)
    }
  }, [anonId])

  const clear = useCallback(async () => {
    setLoading(true)
    try {
      await deleteMemory(anonId)
      setMemories([])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to clear memories')
    } finally {
      setLoading(false)
    }
  }, [anonId])

  useEffect(() => {
    if (!initialized.current) {
      initialized.current = true
      refresh()
    }
  }, [refresh])

  return { memories, loading, error, refresh, clear }
}