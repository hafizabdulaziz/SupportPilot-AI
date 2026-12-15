"""Tenant-scoped vector retrieval over SQLite-persisted embeddings.

Tenant boundaries are enforced inside the SQL query itself: a chunk is only
considered when the chunk, document and knowledge base all belong to the
authenticated company and the knowledge base/document are active/completed.
There is no global search followed by client-side filtering.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.config import settings
from app.knowledge.embeddings import EmbeddingProvider, create_embedding_provider
from app.knowledge.errors import KnowledgeValidationError
from app.models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeRetrievalLog,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    document_id: int
    knowledge_base_id: int
    knowledge_base_name: str
    filename: str
    page_number: Optional[int]
    chunk_index: int
    section: Optional[str]
    content: str
    score: float


@dataclass
class SearchOutcome:
    results: List[RetrievedChunk]
    status: str  # ok, no_results, no_knowledge, model_mismatch
    performed: bool
    provider: Optional[str]
    model: Optional[str]
    dimension: Optional[int]
    duration_ms: int
    candidate_count: int = 0


def _top_k(value: Optional[int]) -> int:
    try:
        maximum = max(1, min(int(settings.knowledge_retrieval_max_top_k), 20))
    except (TypeError, ValueError):
        maximum = 10
    if value is None:
        try:
            default = int(settings.knowledge_retrieval_default_top_k)
        except (TypeError, ValueError):
            default = 5
        return max(1, min(default, maximum))
    if isinstance(value, bool) or not isinstance(value, int):
        raise KnowledgeValidationError("top_k must be an integer.")
    return max(1, min(int(value), maximum))


def _min_score(value: Optional[float]) -> float:
    if value is None:
        try:
            threshold = float(settings.knowledge_retrieval_min_score)
        except (TypeError, ValueError):
            threshold = 0.08
        return max(0.0, min(threshold, 1.0))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise KnowledgeValidationError("min_score must be a number.")
    return max(0.0, min(float(value), 1.0))


def _normalize_kb_ids(knowledge_base_ids: Optional[Sequence[int]]) -> Optional[List[int]]:
    if knowledge_base_ids is None:
        return None
    if not isinstance(knowledge_base_ids, (list, tuple)):
        raise KnowledgeValidationError("knowledge_base_ids must be a list.")
    if len(knowledge_base_ids) > 10:
        raise KnowledgeValidationError("Too many knowledge bases were requested.")
    cleaned: List[int] = []
    for item in knowledge_base_ids:
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise KnowledgeValidationError("Knowledge base ids must be positive integers.")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = math.fsum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(math.fsum(a * a for a in left))
    right_norm = math.sqrt(math.fsum(b * b for b in right))
    if left_norm <= 0 or right_norm <= 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _eligible_chunk_query(db: Session, company_id: int, kb_ids: Optional[List[int]]):
    query = (
        db.query(KnowledgeChunk)
        .join(
            KnowledgeDocument,
            and_(
                KnowledgeChunk.document_id == KnowledgeDocument.id,
                KnowledgeDocument.company_id == KnowledgeChunk.company_id,
                KnowledgeDocument.knowledge_base_id == KnowledgeChunk.knowledge_base_id,
            ),
        )
        .join(
            KnowledgeBase,
            and_(
                KnowledgeBase.id == KnowledgeChunk.knowledge_base_id,
                KnowledgeBase.company_id == KnowledgeChunk.company_id,
            ),
        )
        .filter(
            KnowledgeChunk.company_id == company_id,
            KnowledgeDocument.company_id == company_id,
            KnowledgeBase.company_id == company_id,
            KnowledgeBase.is_enabled.is_(True),
            KnowledgeBase.is_archived.is_(False),
            KnowledgeDocument.status == "completed",
        )
    )
    if kb_ids is not None:
        if not kb_ids:
            # Explicit empty list means no scope was selected: return no rows.
            query = query.filter(KnowledgeChunk.id < 0)
        else:
            query = query.filter(KnowledgeBase.id.in_(kb_ids))
    return query


def search_knowledge(
    db: Session,
    *,
    company_id: int,
    query: str,
    knowledge_base_ids: Optional[Sequence[int]] = None,
    top_k: Optional[int] = None,
    min_score: Optional[float] = None,
    provider: Optional[EmbeddingProvider] = None,
) -> SearchOutcome:
    started = time.monotonic()
    if isinstance(company_id, bool) or not isinstance(company_id, int) or company_id <= 0:
        raise KnowledgeValidationError("Invalid company context.")
    if not isinstance(query, str):
        raise KnowledgeValidationError("Search query must be text.")
    cleaned_query = " ".join(query.split())
    if not cleaned_query:
        raise KnowledgeValidationError("Search query cannot be blank.")
    if len(cleaned_query) > 2000:
        raise KnowledgeValidationError("Search query is too long.")
    limit = _top_k(top_k)
    threshold = _min_score(min_score)
    kb_ids = _normalize_kb_ids(knowledge_base_ids)

    try:
        max_candidates = max(1, min(int(settings.knowledge_max_candidates), 20000))
    except (TypeError, ValueError):
        max_candidates = 5000

    eligible = _eligible_chunk_query(db, company_id, kb_ids)
    if eligible.first() is None:
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "knowledge.retrieval.completed company_id=%s status=no_knowledge results=0 duration_ms=%s",
            company_id,
            duration_ms,
        )
        return SearchOutcome(
            results=[],
            status="no_knowledge",
            performed=False,
            provider=None,
            model=None,
            dimension=None,
            duration_ms=duration_ms,
        )

    embedding_provider = provider or create_embedding_provider()
    identities = (
        _eligible_chunk_query(db, company_id, kb_ids)
        .with_entities(
            KnowledgeChunk.embedding_provider,
            KnowledgeChunk.embedding_model,
            KnowledgeChunk.embedding_dimension,
        )
        .distinct()
        .limit(32)
        .all()
    )
    matching_identity = any(
        row[0] == embedding_provider.provider_name and row[1] == embedding_provider.model_id
        for row in identities
    )
    if not matching_identity:
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "knowledge.retrieval.completed company_id=%s status=model_mismatch results=0 duration_ms=%s",
            company_id,
            duration_ms,
        )
        return SearchOutcome(
            results=[],
            status="model_mismatch",
            performed=True,
            provider=embedding_provider.provider_name,
            model=embedding_provider.model_id,
            dimension=None,
            duration_ms=duration_ms,
        )

    embedded = embedding_provider.embed([cleaned_query])
    query_vector = embedded.vectors[0]
    dimension = embedded.dimension

    rows = (
        _eligible_chunk_query(db, company_id, kb_ids)
        .filter(
            KnowledgeChunk.embedding_provider == embedding_provider.provider_name,
            KnowledgeChunk.embedding_model == embedding_provider.model_id,
            KnowledgeChunk.embedding_dimension == dimension,
        )
        .with_entities(
            KnowledgeChunk,
            KnowledgeDocument.filename,
            KnowledgeBase.name,
        )
        .order_by(KnowledgeChunk.id.asc())
        .limit(max_candidates)
        .all()
    )
    if not rows:
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "knowledge.retrieval.completed company_id=%s status=model_mismatch results=0 duration_ms=%s",
            company_id,
            duration_ms,
        )
        return SearchOutcome(
            results=[],
            status="model_mismatch",
            performed=True,
            provider=embedded.provider,
            model=embedded.model,
            dimension=dimension,
            duration_ms=duration_ms,
            candidate_count=0,
        )

    scored: List[RetrievedChunk] = []
    skipped_invalid = 0
    for chunk, filename, kb_name in rows:
        try:
            parsed: Any = json.loads(chunk.embedding_json)
        except (TypeError, ValueError):
            skipped_invalid += 1
            continue
        if not isinstance(parsed, list) or len(parsed) != dimension:
            skipped_invalid += 1
            continue
        try:
            vector = [float(value) for value in parsed]
        except (TypeError, ValueError):
            skipped_invalid += 1
            continue
        if any(not math.isfinite(value) for value in vector):
            skipped_invalid += 1
            continue
        score = _cosine(query_vector, vector)
        if not math.isfinite(score) or score < threshold:
            continue
        scored.append(
            RetrievedChunk(
                chunk_id=int(chunk.id),
                document_id=int(chunk.document_id),
                knowledge_base_id=int(chunk.knowledge_base_id),
                knowledge_base_name=str(kb_name),
                filename=str(filename),
                page_number=int(chunk.page_number) if chunk.page_number is not None else None,
                chunk_index=int(chunk.chunk_index),
                section=chunk.section,
                content=str(chunk.content),
                score=round(float(score), 6),
            )
        )
    scored.sort(key=lambda item: (-item.score, item.chunk_id))
    results = scored[:limit]
    status = "ok" if results else "no_results"
    duration_ms = int((time.monotonic() - started) * 1000)
    if skipped_invalid:
        logger.warning(
            "knowledge.retrieval.skipped_invalid_embeddings company_id=%s count=%s",
            company_id,
            skipped_invalid,
        )
    logger.info(
        "knowledge.retrieval.completed company_id=%s status=%s results=%s candidates=%s duration_ms=%s",
        company_id,
        status,
        len(results),
        len(rows),
        duration_ms,
    )
    return SearchOutcome(
        results=results,
        status=status,
        performed=True,
        provider=embedded.provider,
        model=embedded.model,
        dimension=dimension,
        duration_ms=duration_ms,
        candidate_count=len(rows),
    )


def create_retrieval_log(
    *,
    company_id: int,
    user_id: Optional[int],
    execution_id: Optional[str],
    source: str,
    knowledge_base_ids: Optional[Sequence[int]],
    top_k: int,
    result_count: int,
    status: str,
    duration_ms: int,
) -> KnowledgeRetrievalLog:
    """Builds audit metadata without storing queries, content or embeddings."""

    ids_payload = None
    if knowledge_base_ids is not None:
        try:
            ids_payload = json.dumps([int(item) for item in knowledge_base_ids])
        except (TypeError, ValueError):
            ids_payload = None
    return KnowledgeRetrievalLog(
        company_id=int(company_id),
        user_id=int(user_id) if user_id is not None else None,
        execution_id=execution_id,
        source=source,
        knowledge_base_ids=ids_payload,
        top_k=max(1, min(int(top_k), 20)),
        result_count=max(0, int(result_count)),
        status=status[:64],
        duration_ms=max(0, int(duration_ms)),
    )
