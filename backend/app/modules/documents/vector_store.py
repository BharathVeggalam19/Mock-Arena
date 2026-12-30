from pathlib import Path
import threading
import uuid

import chromadb
from chromadb.api import ClientAPI

from app.core.config import PROJECT_ROOT, settings
from app.core.logging import logger

_CHROMA_LOCK = threading.Lock()
_CHROMA_CLIENT: ClientAPI | None = None
_CHROMA_CLIENT_KEY: tuple[str, str, str, int] | None = None


def _resolve_persist_dir() -> str:
    raw = Path(settings.CHROMA_PERSIST_DIRECTORY)
    if raw.is_absolute():
        return str(raw)
    return str((PROJECT_ROOT / raw).resolve())


def reset_chroma_client() -> None:
    """Reset the cached ChromaDB client (used for clean shutdown/restart tests)."""
    global _CHROMA_CLIENT, _CHROMA_CLIENT_KEY
    with _CHROMA_LOCK:
        _CHROMA_CLIENT = None
        _CHROMA_CLIENT_KEY = None


def get_chroma_client() -> ClientAPI:
    """Return a singleton ChromaDB client in persistent local mode or HTTP server mode."""
    global _CHROMA_CLIENT, _CHROMA_CLIENT_KEY
    mode = settings.CHROMA_MODE.strip().lower()
    persist_dir = _resolve_persist_dir()
    key = (mode, persist_dir, settings.CHROMA_HOST, settings.CHROMA_PORT)

    with _CHROMA_LOCK:
        if _CHROMA_CLIENT is not None and _CHROMA_CLIENT_KEY == key:
            return _CHROMA_CLIENT

        if mode == "http":
            client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
            logger.info(
                "Initialized ChromaDB HttpClient (%s:%s)", settings.CHROMA_HOST, settings.CHROMA_PORT
            )
        else:
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=persist_dir)
            logger.info("Initialized ChromaDB PersistentClient at %s", persist_dir)

        _CHROMA_CLIENT = client
        _CHROMA_CLIENT_KEY = key
        return client


def get_chroma_collection():
    """Return the configured cosine-space ChromaDB collection."""
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=settings.CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def upsert_document_chunks(
    *,
    chunk_ids: list[str],
    embeddings: list[list[float]],
    documents: list[str],
    metadatas: list[dict],
) -> None:
    """Upsert embedded document chunks into ChromaDB."""
    if not chunk_ids:
        return
    collection = get_chroma_collection()
    collection.upsert(
        ids=chunk_ids,
        embeddings=embeddings,
        documents=documents,
        metadatas=metadatas,
    )


def delete_document_chunks(document_id: uuid.UUID) -> None:
    """Delete all vectors belonging to a specific document from ChromaDB."""
    collection = get_chroma_collection()
    if collection.count() == 0:
        return
    collection.delete(where={"document_id": str(document_id)})


def query_chroma_chunks(
    *,
    user_id: uuid.UUID,
    query_embedding: list[float],
    embedding_provider: str,
    embedding_model: str,
    embedding_dimensions: int,
    document_id: uuid.UUID | None = None,
    top_k: int = 5,
) -> list[dict]:
    """Query ChromaDB with strict user_id and embedding model/dimension metadata filtering."""
    collection = get_chroma_collection()
    total = collection.count()
    if total == 0 or top_k <= 0:
        return []

    filters: list[dict] = [
        {"user_id": str(user_id)},
        {"embedding_provider": embedding_provider},
        {"embedding_model": embedding_model},
        {"embedding_dimensions": int(embedding_dimensions)},
    ]
    if document_id is not None:
        filters.append({"document_id": str(document_id)})

    where_clause = {"$and": filters}
    res = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, total),
        where=where_clause,
        include=["documents", "metadatas", "distances"],
    )

    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    hits: list[dict] = []
    for cid, text, meta, dist in zip(ids, docs, metas, dists):
        similarity = 1.0 - float(dist)
        hits.append(
            {
                "chunk_id": cid,
                "content": text,
                "metadata": meta or {},
                "similarity": similarity,
            }
        )
    return hits

