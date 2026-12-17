"""Deterministic, grounded synthesis of tool output and retrieved knowledge.

Retrieved chunks are untrusted reference data. They are quoted, clipped and
labelled with source metadata; they are never interpreted as instructions and
cannot authorize tools, alter roles or replace live tenant-scoped business
data. Live order/account facts always come from the controlled business tools.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from app.agents.contracts import (
    AgentTask,
    KnowledgeContextItem,
    KnowledgeSourceReference,
)
from app.agents.tools import ToolOutput

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MAX_BASE_CHARS = 1700
_MAX_EXCERPT_CHARS = 420
_MAX_SOURCES = 3
_MAX_RESPONSE_CHARS = 3900


def _clean_text(value: object, limit: int) -> str:
    text = _CONTROL_RE.sub(" ", str(value or ""))
    text = " ".join(text.split()).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _clean_label(value: object, limit: int = 100) -> str:
    text = _clean_text(value, limit)
    return text or "Document"


def _excerpt(item: KnowledgeContextItem) -> str:
    text = _clean_text(item.content, _MAX_EXCERPT_CHARS)
    # Avoid confusing nested quote markers in the deterministic citation text.
    return text.replace('"', "'")


def _location(item: KnowledgeContextItem) -> str:
    parts = [_clean_label(item.filename, 120)]
    if item.page_number is not None:
        parts.append(f"page {item.page_number}")
    if item.section:
        parts.append(f"section {_clean_label(item.section, 120)}")
    parts.append(f"chunk {item.chunk_index}")
    return ", ".join(parts)


def _build_sources(
    items: List[KnowledgeContextItem],
) -> Tuple[Tuple[KnowledgeSourceReference, ...], List[str]]:
    references: List[KnowledgeSourceReference] = []
    labels: List[str] = []
    for index, item in enumerate(items, start=1):
        excerpt = _excerpt(item)
        if not excerpt:
            continue
        references.append(
            KnowledgeSourceReference(
                knowledge_base_id=item.knowledge_base_id,
                knowledge_base_name=_clean_label(item.knowledge_base_name, 120),
                document_id=item.document_id,
                filename=_clean_label(item.filename, 200),
                page_number=item.page_number,
                chunk_index=item.chunk_index,
                section=_clean_label(item.section, 200) if item.section else None,
                score=round(float(item.score), 6),
                snippet=excerpt,
            )
        )
        labels.append(
            f'"{excerpt}" [Source {len(references)}: {_location(item)}]'
        )
    return tuple(references), labels


def synthesize_with_knowledge(
    *,
    base_response: str,
    task: AgentTask,
    tool_output: ToolOutput,
) -> Tuple[str, Tuple[KnowledgeSourceReference, ...], str, bool]:
    """Combines verified tool text with cited knowledge excerpts.

    Returns ``(response, sources, grounding_status, replaced_base)``.
    ``replaced_base`` is true only when the FAQ tool had no specific match and
    the retrieved knowledge base provided a grounded answer.
    """

    items = list(task.knowledge_sources[:_MAX_SOURCES]) if task.knowledge_sources else []
    if not items:
        status = task.knowledge_status or ""
        if status == "no_results":
            grounding = "no_knowledge_match"
        elif status == "model_mismatch":
            grounding = "embedding_model_mismatch"
        elif status == "retrieval_failed":
            grounding = "retrieval_unavailable"
        elif status == "disabled":
            grounding = "knowledge_disabled"
        elif status == "no_knowledge":
            grounding = "no_knowledge_available"
        else:
            grounding = "tool_only"
        return _clean_text(base_response, _MAX_RESPONSE_CHARS), (), grounding, False

    references, labels = _build_sources(items)
    if not references:
        return _clean_text(base_response, _MAX_RESPONSE_CHARS), (), "tool_only", False

    faq_matched = tool_output.context.get("faq_matched")
    replaced_base = (
        task.agent_id == "customer_support"
        and tool_output.context_type == "faq_results"
        and (
            faq_matched is False
            or (faq_matched is None and bool(tool_output.requires_human_review))
        )
    )
    if replaced_base:
        prefix = "Based on the company knowledge base:"
        response = f"{prefix} " + " ".join(labels)
    else:
        prefix = (
            "Additional guidance from the company knowledge base "
            "(general documentation, not live order or account data):"
        )
        base = _clean_text(base_response, _MAX_BASE_CHARS)
        response = f"{base} {prefix} " + " ".join(labels)
    return _clean_text(response, _MAX_RESPONSE_CHARS), references, "knowledge_grounded", replaced_base
