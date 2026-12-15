"""Structure-aware, bounded text chunking with overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

from app.config import settings
from app.knowledge.errors import DocumentChunkLimitError
from app.knowledge.extractor import ExtractedDocument

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class DocumentChunk:
    chunk_index: int
    content: str
    page_number: int | None
    section: str | None
    char_count: int


def _bounded_settings() -> Tuple[int, int, int]:
    try:
        size = int(settings.knowledge_chunk_size_chars)
    except (TypeError, ValueError):
        size = 1200
    size = max(200, min(size, 4000))
    try:
        overlap = int(settings.knowledge_chunk_overlap_chars)
    except (TypeError, ValueError):
        overlap = 200
    overlap = max(0, min(overlap, size // 2))
    try:
        max_chunks = int(settings.knowledge_max_chunks_per_document)
    except (TypeError, ValueError):
        max_chunks = 500
    max_chunks = max(1, min(max_chunks, 5000))
    return size, overlap, max_chunks


def _split_large_segment(text: str, size: int) -> List[str]:
    if len(text) <= size:
        return [text]
    pieces: List[str] = []
    sentences = [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]
    current = ""
    for sentence in sentences:
        if len(sentence) > size:
            if current:
                pieces.append(current)
                current = ""
            for start in range(0, len(sentence), size):
                piece = sentence[start : start + size].strip()
                if piece:
                    pieces.append(piece)
            continue
        if not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= size:
            current = current + " " + sentence
        else:
            pieces.append(current)
            current = sentence
    if current:
        pieces.append(current)
    return pieces or [text[:size]]


def _page_segments(
    text: str, size: int, *, track_markdown_headings: bool
) -> List[Tuple[str, str | None]]:
    """Returns (segment_text, section_hint) pairs for one page."""

    segments: List[Tuple[str, str | None]] = []
    current_section: str | None = None
    raw_blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    for block in raw_blocks:
        lines = block.split("\n")
        if track_markdown_headings:
            for line in lines:
                match = _HEADING_RE.match(line.strip())
                if match:
                    current_section = match.group(2).strip()[:200]
        for piece in _split_large_segment(block, size):
            cleaned = piece.strip()
            if cleaned:
                segments.append((cleaned, current_section))
    return segments


def chunk_document(extracted: ExtractedDocument) -> List[DocumentChunk]:
    size, overlap, max_chunks = _bounded_settings()
    track_headings = extracted.kind == "markdown"
    chunks: List[DocumentChunk] = []

    for page in extracted.pages:
        segments = _page_segments(
            page.text, size, track_markdown_headings=track_headings
        )
        if not segments:
            continue
        buffer = ""
        buffer_section: str | None = None
        for segment, section in segments:
            if not buffer:
                buffer = segment
                buffer_section = section
                continue
            candidate = buffer + "\n" + segment
            if len(candidate) <= size:
                buffer = candidate
                continue
            chunks.append(
                DocumentChunk(
                    chunk_index=len(chunks),
                    content=buffer,
                    page_number=page.page_number,
                    section=buffer_section,
                    char_count=len(buffer),
                )
            )
            if len(chunks) > max_chunks:
                raise DocumentChunkLimitError(
                    "The document produces too many chunks to process safely.",
                    error_code="chunk_limit_exceeded",
                )
            if overlap > 0 and segment:
                tail_budget = max(0, size - len(segment) - 1)
                allowed_overlap = min(overlap, tail_budget)
                if allowed_overlap > 0:
                    tail = buffer[-allowed_overlap:].strip()
                    buffer = (tail + "\n" + segment).strip() if tail else segment
                else:
                    buffer = segment
            else:
                buffer = segment
            buffer_section = section
        if buffer.strip():
            chunks.append(
                DocumentChunk(
                    chunk_index=len(chunks),
                    content=buffer.strip(),
                    page_number=page.page_number,
                    section=buffer_section,
                    char_count=len(buffer.strip()),
                )
            )
        if len(chunks) > max_chunks:
            raise DocumentChunkLimitError(
                "The document produces too many chunks to process safely.",
                error_code="chunk_limit_exceeded",
            )

    if not chunks:
        raise DocumentChunkLimitError(
            "No processable content was found in the document.",
            error_code="empty_document",
        )
    # Re-index globally in case page processing produced any gaps.
    return [
        DocumentChunk(
            chunk_index=index,
            content=chunk.content,
            page_number=chunk.page_number,
            section=chunk.section,
            char_count=len(chunk.content),
        )
        for index, chunk in enumerate(chunks)
    ]
