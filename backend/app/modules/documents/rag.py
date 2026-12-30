from dataclasses import dataclass
import math
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.documents.embeddings import (
    EmbeddingProviderError,
    get_embedding_provider,
    validate_embedding_vectors,
)
from app.modules.documents.models import DocumentChunk
from app.modules.documents.vector_store import query_chroma_chunks


def cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_number: int
    content: str
    similarity: float


def retrieve_relevant_chunks(
    db: Session,
    *,
    user_id: uuid.UUID,
    query: str,
    document_id: uuid.UUID | None = None,
    top_k: int = 5,
    min_similarity: float = 0.25,
    provider_name: str | None = None,
) -> list[RetrievedChunk]:
    """Retrieve top-K semantically relevant chunks from ChromaDB with relational ownership verification."""
    cleaned_query = (query or "").strip()
    if not cleaned_query or top_k <= 0:
        return []

    provider = get_embedding_provider(provider_name)
    query_vec = provider.embed_query(cleaned_query)
    if not query_vec:
        return []

    query_dim = validate_embedding_vectors(
        [query_vec],
        expected_count=1,
        expected_dim=provider.dimensions if provider.dimensions > 0 else None,
        provider=provider.name,
    )

    chroma_hits = query_chroma_chunks(
        user_id=user_id,
        query_embedding=query_vec,
        embedding_provider=provider.name,
        embedding_model=provider.model,
        embedding_dimensions=query_dim,
        document_id=document_id,
        top_k=top_k,
    )
    if not chroma_hits:
        return []

    # Verify chunk validity & ownership against relational DB
    candidate_ids = [uuid.UUID(h["chunk_id"]) for h in chroma_hits]
    valid_rows = db.scalars(
        select(DocumentChunk.id)
        .where(DocumentChunk.id.in_(candidate_ids))
        .where(DocumentChunk.user_id == user_id)
        .where(DocumentChunk.embedding_provider == provider.name)
        .where(DocumentChunk.embedding_model == provider.model)
        .where(DocumentChunk.embedding_dimensions == query_dim)
    ).all()
    valid_id_set = {str(cid) for cid in valid_rows}

    results: list[RetrievedChunk] = []
    for hit in chroma_hits:
        if hit["chunk_id"] not in valid_id_set:
            continue
        sim_val = float(hit["similarity"])
        if sim_val >= min_similarity:
            meta = hit["metadata"]
            results.append(
                RetrievedChunk(
                    chunk_id=uuid.UUID(hit["chunk_id"]),
                    document_id=uuid.UUID(str(meta["document_id"])),
                    filename=str(meta.get("filename", "")),
                    page_number=int(meta.get("page_number", 1)),
                    content=str(hit["content"]),
                    similarity=round(sim_val, 4),
                )
            )
    results.sort(key=lambda r: r.similarity, reverse=True)
    return results[:top_k]


def embed_document_chunks_batch(texts: list[str], provider_name: str | None = None):
    """Generate semantic embeddings for a batch of document chunk texts."""
    if not texts:
        raise EmbeddingProviderError("Cannot embed empty chunk list.", provider="unknown")
    provider = get_embedding_provider(provider_name)
    return provider.embed_texts(texts)
