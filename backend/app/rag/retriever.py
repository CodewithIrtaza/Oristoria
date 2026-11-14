"""Vector-store retriever for per-conversation document chunks.

T07: Implements async retrieve function using pgvector cosine similarity,
scoped strictly by thread_id (conversation_id).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from psycopg_pool import AsyncConnectionPool


async def retrieve_chunks(
    query: str,
    thread_id: str,
    pool: "AsyncConnectionPool",
    top_k: int = 4,
) -> list[dict]:
    """Retrieve top-k most relevant chunks for a query within a conversation.

    Uses pgvector cosine similarity on the embedding column. Strictly scoped
    to the given thread_id (conversation_id) to enforce per-conversation isolation.

    Args:
        query: The search query text
        thread_id: The conversation UUID (must match doc_chunks.thread_id)
        pool: Async database connection pool
        top_k: Number of chunks to return (default 4)

    Returns:
        List of dicts with keys: content, page, document_id, filename, similarity
    """
    from sentence_transformers import SentenceTransformer

    # Generate query embedding
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    query_embedding = model.encode(query, convert_to_numpy=True, show_progress_bar=False).tolist()

    # Format embedding for pgvector
    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

    async with pool.connection() as conn:
        rows = await conn.execute(
            """
            SELECT
                dc.content,
                dc.page,
                dc.document_id,
                d.filename,
                1 - (dc.embedding <=> %s::vector) AS similarity
            FROM doc_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE dc.thread_id = %s
            ORDER BY dc.embedding <=> %s::vector
            LIMIT %s
            """,
            (embedding_str, thread_id, embedding_str, top_k),
        )
        results = []
        async for row in rows:
            results.append({
                "content": row[0],
                "page": row[1],
                "document_id": str(row[2]),
                "filename": row[3],
                "similarity": float(row[4]),
            })
        return results