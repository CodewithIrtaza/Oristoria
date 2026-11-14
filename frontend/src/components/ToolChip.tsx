/** Tool activity chip ("searched your PDF"). T07: shows when RAG tool runs. */
interface ToolChipProps {
  toolName: string
  chunks?: number
}

export function ToolChip({ toolName, chunks = 0 }: ToolChipProps) {
  const label = toolName === 'search_documents'
    ? `searched your PDF${chunks > 0 ? ` (${chunks} chunk${chunks > 1 ? 's' : ''})` : ''}`
    : toolName

  return (
    <span
      data-testid="tool-chip"
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs bg-neutral-800/50 border border-neutral-700 text-neutral-300 font-mono"
    >
      <svg className="w-3 h-3 text-phosphor" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <circle cx="11" cy="11" r="8" />
        <path d="m21 21-4.3-4.3" />
      </svg>
      {label}
    </span>
  )
}