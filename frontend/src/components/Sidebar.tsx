/** Sidebar – conversation list with "New chat", switching, rename, delete, document pills, and memory. */
import { useState, type FormEvent } from 'react'
import { UploadButton } from './UploadButton'
import { DocumentPill } from './DocumentPill'
import type { ConversationListItem, Document, MemoryItem } from '../api/client'

export interface SidebarProps {
  conversations: ConversationListItem[]
  active: string | null
  loading: boolean
  error: string | null
  onCreate: () => void
  onSelect: (id: string) => void
  onRename: (id: string, title: string) => void
  onDelete: (id: string) => void
  documents: Document[]
  documentsLoading: boolean
  onUpload: (file: File) => void
  onDeleteDocument: (docId: string) => void
  memories: MemoryItem[]
  memoriesLoading: boolean
  onRefreshMemories: () => Promise<void>
  onClearMemories: () => Promise<void>
}

function MemorySection({
  memories,
  loading,
  onRefresh,
  onClear,
}: {
  memories: MemoryItem[]
  loading: boolean
  onRefresh: () => Promise<void>
  onClear: () => Promise<void>
}) {
  if (loading) {
    return (
      <div className="mt-4 border-t border-neutral-800 pt-4 space-y-2">
        <div className="flex items-center gap-2">
          <span className="text-xs uppercase tracking-widest text-neutral-500">
            Memory
          </span>
          <span className="text-xs text-neutral-400">Loading…</span>
        </div>
      </div>
    )
  }

  return (
    <div className="mt-4 border-t border-neutral-800 pt-4 space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs uppercase tracking-widest text-neutral-500">
          Memory
        </span>
        <span className="text-xs text-neutral-400">{memories.length}</span>
      </div>

      {memories.length === 0 ? (
        <p className="text-xs text-neutral-500">No memories stored</p>
      ) : (
        <div className="space-y-1 max-h-40 overflow-y-auto">
          {memories.map((mem) => (
            <div
              key={mem.key}
              className="p-2 rounded bg-neutral-800/50 border border-neutral-700 text-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-phosphor">{mem.key}</span>
              </div>
              <div className="mt-1 text-neutral-300 truncate">{mem.value}</div>
            </div>
          ))}
        </div>
      )}

      <div className="flex gap-2 mt-2">
        <button
          onClick={onRefresh}
          disabled={loading}
          className="flex-1 rounded border border-neutral-700 bg-neutral-800 px-2 py-1 text-xs text-neutral-300 hover:bg-neutral-700 disabled:opacity-50"
        >
          Refresh
        </button>
        <button
          onClick={() => {
            if (window.confirm('Clear all memories? This cannot be undone.')) {
              onClear()
            }
          }}
          disabled={loading || memories.length === 0}
          className="flex-1 rounded border border-red-600/30 bg-red-600/10 px-2 py-1 text-xs text-red-400 hover:bg-red-600/20 disabled:opacity-50"
        >
          Clear All
        </button>
      </div>
    </div>
  )
}

export function Sidebar({
  conversations,
  active,
  loading,
  error,
  onCreate,
  onSelect,
  onRename,
  onDelete,
  documents,
  documentsLoading,
  onUpload,
  onDeleteDocument,
  memories,
  memoriesLoading,
  onRefreshMemories,
  onClearMemories,
}: SidebarProps) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editTitle, setEditTitle] = useState('')

  const handleRenameSubmit = (e: FormEvent, conv: ConversationListItem) => {
    e.preventDefault()
    const title = editTitle.trim()
    if (!title || title === conv.title) {
      setEditingId(null)
      return
    }
    onRename(conv.id, title)
    setEditingId(null)
  }

  const handleDeleteClick = (e: React.MouseEvent, conv: ConversationListItem) => {
    e.stopPropagation()
    if (window.confirm(`Delete "${conv.title}"? This cannot be undone.`)) {
      onDelete(conv.id)
    }
  }

  return (
    <aside
      aria-label="Conversations"
      className="w-80 shrink-0 border-r border-neutral-800 bg-neutral-900/50 p-4 flex flex-col"
    >
      <div className="mb-4 flex items-center gap-2">
        <button
          onClick={onCreate}
          disabled={loading}
          className="flex-1 rounded border border-neutral-700 bg-neutral-800 px-3 py-1.5 text-sm text-neutral-100 hover:bg-neutral-700 disabled:opacity-50"
        >
          + New chat
        </button>
      </div>

      {error ? (
        <p className="text-xs text-red-400" role="alert">
          {error}
        </p>
      ) : loading ? (
        <p className="text-xs text-neutral-400">Loading…</p>
      ) : conversations.length === 0 ? (
        <p className="text-xs text-neutral-500">No conversations yet.</p>
      ) : (
        <ul className="space-y-1 flex-1 overflow-y-auto">
          {conversations.map((conv) => (
            <li key={conv.id}>
              {editingId === conv.id ? (
                <form onSubmit={(e) => handleRenameSubmit(e, conv)} className="w-full">
                  <input
                    autoFocus
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    onBlur={() => handleRenameSubmit(e as unknown as FormEvent, conv)}
                    className="w-full rounded border border-neutral-700 bg-neutral-800 px-3 py-1.5 text-sm text-neutral-100 outline-none focus:border-emerald-600"
                    maxLength={80}
                  />
                </form>
              ) : (
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => onSelect(conv.id)}
                    aria-current={active === conv.id}
                    className={`flex-1 rounded px-3 py-2 text-left text-sm truncate ${
                      active === conv.id
                        ? 'border border-emerald-600/30 bg-emerald-600/10 text-emerald-400'
                        : 'text-neutral-300 hover:bg-neutral-800'
                    }`}
                  >
                    {conv.title}
                  </button>
                  <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100">
                    <button
                      onClick={(e) => {
                        e.stopPropagation()
                        setEditingId(conv.id)
                        setEditTitle(conv.title)
                      }}
                      className="p-1 text-neutral-500 hover:text-neutral-200 rounded"
                      aria-label="Rename"
                    >
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                      </svg>
                    </button>
                    <button
                      onClick={(e) => handleDeleteClick(e, conv)}
                      className="p-1 text-neutral-500 hover:text-red-400 rounded"
                      aria-label="Delete"
                    >
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                      </svg>
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {active && (
        <div className="mt-4 border-t border-neutral-800 pt-4 space-y-2">
          <div className="flex items-center gap-2">
            <span className="text-xs uppercase tracking-widest text-neutral-500">
              Documents
            </span>
            <span className="text-xs text-neutral-400">{documents.length}/3</span>
          </div>

          <UploadButton
            conversationId={active}
            anonId=""
            onUploaded={onUpload}
          />

          {documentsLoading ? (
            <p className="text-xs text-neutral-400">Loading documents…</p>
          ) : documents.length === 0 ? (
            <p className="text-xs text-neutral-500">No documents attached</p>
          ) : (
            <div className="space-y-1.5">
              {documents.map((doc) => (
                <DocumentPill
                  key={doc.id}
                  doc={doc}
                  conversationId={active}
                  anonId=""
                  onDeleted={onDeleteDocument}
                />
              ))}
            </div>
          )}

          <MemorySection
            memories={memories}
            loading={memoriesLoading}
            onRefresh={onRefreshMemories}
            onClear={onClearMemories}
          />
        </div>
      )}
    </aside>
  )
}