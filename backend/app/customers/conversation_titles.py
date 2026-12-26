"""Deterministic conversation titles for the customer chat.

Titles are generated once from the first meaningful user message and persisted
with the conversation. The generator is deliberately lightweight: it never
calls an LLM, understands common English and Roman Urdu phrasing, never invents
personal names, and strips emails, phone numbers and URLs so private data does
not leak into conversation lists.
"""

from __future__ import annotations

import re
from typing import List, Optional

DEFAULT_CONVERSATION_TITLE = "New Conversation"
MAX_TITLE_CHARS = 80

_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{6,}\d")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_MULTISPACE_RE = re.compile(r"\s+")

_NAME_PATTERNS = (
    re.compile(
        r"\b(?:my\s+name\s+is|i\s+am\s+called|you\s+can\s+call\s+me|call\s+me)\s+"
        r"([A-Za-z][A-Za-z' -]{0,40}?)(?=\s*(?:[.!?,;]|$|\band\b|\bfrom\b|\bhere\b))",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:mera|meri|meraa)\s+naam\s+([A-Za-z][A-Za-z' -]{0,40}?)\s+"
        r"(?:hai|hay|he|hoon|hun)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:naam|name)\s+(?:mera|meri)\s+([A-Za-z][A-Za-z' -]{0,40}?)\s+"
        r"(?:hai|hay|he|hoon|hun)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:main|mein|me)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s+"
        r"(?:hoon|hun|hu)\b"
    ),
)

_NAME_STOPWORDS = {
    "a",
    "an",
    "looking",
    "trying",
    "interested",
    "here",
    "new",
    "just",
    "the",
    "customer",
    "client",
    "user",
    "student",
    "business",
    "owner",
    "manager",
}

_TASK_RULES = (
    (
        re.compile(
            r"\b(?:existing|previous|my|current|pending|recent)\s+"
            r"(?:order|orders|purchase|purchases|invoice|invoices|payment|payments)\b"
            r"|\b(?:order|payment|purchase|invoice)\s+(?:status|tracking|track|help|issue|problem)\b"
            r"|\border\s+ka\s+(?:kya\s+)?(?:status|haal|hal)\b"
            r"|\b(?:mera|meri)\s+(?:order|payment|invoice)\b",
            re.IGNORECASE,
        ),
        "Existing Order Help",
    ),
    (
        re.compile(
            r"\b(?:owner|founder|co-founder|ceo|who\s+owns|who\s+started|who\s+runs|malik|malika)\b"
            r"|\b(?:company|is\s+company)\s+ka\s+(?:owner|malik)\b"
            r"|\bkaun\s+(?:hai|hay)\s+(?:owner|malik|founder)\b",
            re.IGNORECASE,
        ),
        "Company Owner",
    ),
    (
        re.compile(
            r"\b(?:services?|what\s+do\s+(?:you|they|this\s+company)\s+(?:do|offer|provide))\b"
            r"|\b(?:kya\s+(?:karte|dete|offer|provide))\b"
            r"|\b(?:services?|khidmat)\s+kya\b",
            re.IGNORECASE,
        ),
        "Company Services",
    ),
    (
        re.compile(
            r"\b(?:pricing|price|prices|cost|costs|how\s+much|rate|rates|fee|fees|budget)\b"
            r"|\b(?:kitne|kitna|qimat|qeemat|price)\b"
            r"|\b(?:paisa|paise|charges)\b",
            re.IGNORECASE,
        ),
        "Company Pricing",
    ),
    (
        re.compile(
            r"\b(?:policy|policies|refund|refunds|revision|revisions|terms|warranty|faq|faqs)\b"
            r"|\b(?:policy|refund)\s+kya\b",
            re.IGNORECASE,
        ),
        "Company Policies",
    ),
    (
        re.compile(
            r"\b(?:timeline|timelines|deadline|deadlines|how\s+long|duration|delivery\s+time)\b"
            r"|\b(?:kitna\s+(?:time|din|waqt))\b",
            re.IGNORECASE,
        ),
        "Project Timeline",
    ),
    (
        re.compile(
            r"\b(?:testimonial|testimonials|reviews?|ratings?)\b",
            re.IGNORECASE,
        ),
        "Company Reviews",
    ),
    (
        re.compile(
            r"\b(?:contact|email|phone|address|location|where\s+is)\b",
            re.IGNORECASE,
        ),
        "Contact Details",
    ),
)

_SERVICE_TERMS = (
    (re.compile(r"\bwebsites?\b|\bweb\s+site\b", re.IGNORECASE), "Website"),
    (re.compile(r"\blogos?\b", re.IGNORECASE), "Logo"),
    (re.compile(r"\bbrand(?:ing)?\b", re.IGNORECASE), "Branding"),
    (re.compile(r"\banimation|animations\b", re.IGNORECASE), "Animation"),
    (re.compile(r"\b(?:app|mobile\s+app|application)\b", re.IGNORECASE), "App"),
    (re.compile(r"\bseo\b|\bsearch\s+engine\b", re.IGNORECASE), "SEO"),
    (re.compile(r"\bhosting\b", re.IGNORECASE), "Hosting"),
    (re.compile(r"\bautomation\b", re.IGNORECASE), "Automation"),
    (re.compile(r"\bconsult(?:ing|ation)?\b", re.IGNORECASE), "Consulting"),
    (re.compile(r"\bcontent\b|\bcopywriting\b", re.IGNORECASE), "Content"),
)

_BUY_RE = re.compile(
    r"\b(?:buy|purchase|order|get|need|want|start|book|subscribe|kharid(?:na|ni|naa)?|lena|chahiye)\b",
    re.IGNORECASE,
)

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "can",
    "could",
    "do",
    "does",
    "for",
    "from",
    "get",
    "give",
    "hello",
    "help",
    "hey",
    "hi",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "need",
    "of",
    "on",
    "or",
    "please",
    "show",
    "tell",
    "that",
    "the",
    "this",
    "to",
    "want",
    "what",
    "when",
    "where",
    "which",
    "who",
    "with",
    "would",
    "you",
    "your",
    "about",
    "company",
    "kya",
    "hai",
    "hay",
    "ho",
    "ka",
    "ke",
    "ki",
    "ko",
    "me",
    "mera",
    "meri",
    "mujhe",
    "batao",
    "karo",
    "kar",
    "de",
    "do",
}

_SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to"}


def _clean_text(value: str) -> str:
    text = _CONTROL_RE.sub(" ", value or "")
    text = _EMAIL_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)
    text = _PHONE_RE.sub(" ", text)
    return _MULTISPACE_RE.sub(" ", text).strip()


def _title_words(value: str) -> str:
    words = [word for word in value.split(" ") if word]
    if not words:
        return ""
    # Keep already-capitalised names intact; title-case lowercase words.
    cleaned: List[str] = []
    for index, word in enumerate(words):
        bare = word.strip("'")
        if not bare:
            continue
        if any(char.isupper() for char in bare[1:]):
            cleaned.append(word)
        elif word.isupper() and len(word) <= 5:
            cleaned.append(word)
        elif index > 0 and word.lower() in _SMALL_WORDS:
            cleaned.append(word.lower())
        else:
            cleaned.append(word[:1].upper() + word[1:].lower())
    return " ".join(cleaned)


def _normalize_name(value: str) -> Optional[str]:
    name = _clean_text(value).strip(" -.,!?:;")
    name = re.sub(r"[^A-Za-z' -]", "", name)
    name = _MULTISPACE_RE.sub(" ", name).strip()
    if not name:
        return None
    words = name.split(" ")[:4]
    if any(word.lower() in _NAME_STOPWORDS for word in words):
        # Explicit introductions like "I am looking for..." are not names.
        if not re.search(r"\b(?:my\s+name\s+is|naam)\b", value, re.IGNORECASE):
            return None
    cleaned = " ".join(word[:1].upper() + word[1:].lower() for word in words if word)
    return cleaned[:60] or None


def _explicit_name(message: str) -> Optional[str]:
    for pattern in _NAME_PATTERNS:
        match = pattern.search(message)
        if not match:
            continue
        candidate = _normalize_name(match.group(1))
        if candidate and len(candidate) >= 2:
            return candidate
    return None


def _trim_title(value: str) -> str:
    title = _MULTISPACE_RE.sub(" ", value).strip(" .,!?:;-")
    if len(title) > MAX_TITLE_CHARS:
        title = title[:MAX_TITLE_CHARS].rsplit(" ", 1)[0].strip(" .,!?:;-") or title[:MAX_TITLE_CHARS]
    return title or DEFAULT_CONVERSATION_TITLE


def generate_conversation_title(message: str) -> str:
    """Derives a stable, concise conversation title from the first message."""
    raw = (message or "").strip()
    if not raw:
        return DEFAULT_CONVERSATION_TITLE
    cleaned = _clean_text(raw)
    if not cleaned:
        return DEFAULT_CONVERSATION_TITLE

    explicit_name = _explicit_name(raw)
    if explicit_name:
        return _trim_title(explicit_name)

    for pattern, title in _TASK_RULES:
        if pattern.search(cleaned):
            # A purchase request for a concrete service is more useful than a
            # generic pricing title.
            if title == "Company Pricing" and _BUY_RE.search(cleaned):
                for service_pattern, service_label in _SERVICE_TERMS:
                    if service_pattern.search(cleaned):
                        return f"Buy a {service_label}"
            return title

    for service_pattern, service_label in _SERVICE_TERMS:
        if _BUY_RE.search(cleaned) and service_pattern.search(cleaned):
            return f"Buy a {service_label}"

    # Fall back to a concise keyword phrase (2-6 words) with sensitive tokens
    # already stripped. Avoid inventing words not present in the message.
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&+-]*", cleaned)
    meaningful: List[str] = []
    for token in tokens:
        lower = token.lower()
        if lower in _STOPWORDS or len(token) <= 1:
            continue
        if token.isdigit():
            continue
        meaningful.append(token)
        if len(meaningful) >= 6:
            break
    if not meaningful:
        return DEFAULT_CONVERSATION_TITLE
    phrase = _title_words(" ".join(meaningful[:6]))
    if len(phrase) < 2:
        return DEFAULT_CONVERSATION_TITLE
    return _trim_title(phrase)


def sanitize_manual_title(value: str) -> Optional[str]:
    """Validates and sanitises a customer-supplied conversation title."""
    cleaned = _CONTROL_RE.sub(" ", value or "")
    cleaned = _EMAIL_RE.sub("", cleaned)
    cleaned = _URL_RE.sub("", cleaned)
    cleaned = _PHONE_RE.sub("", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_TITLE_CHARS:
        cleaned = cleaned[:MAX_TITLE_CHARS].rsplit(" ", 1)[0].strip() or cleaned[:MAX_TITLE_CHARS]
    return cleaned or None

_VERIFICATION_CODE_RE = re.compile(r"\b[A-Za-z]{2,8}-\d{4}\b")


def redact_sensitive_text(value: str, extra: Optional[str] = None) -> str:
    """Removes emails, URLs, phone numbers and verification-code-like tokens.

    Used for persisted conversation summaries so secrets never reach the model
    context even if a customer typed them into a chat message.
    """
    text = value or ""
    if extra:
        text = re.sub(re.escape(extra), "[redacted]", text, flags=re.IGNORECASE)
    text = _EMAIL_RE.sub("[redacted]", text)
    text = _URL_RE.sub("[redacted]", text)
    text = _PHONE_RE.sub("[redacted]", text)
    text = _VERIFICATION_CODE_RE.sub("[redacted]", text)
    return text

