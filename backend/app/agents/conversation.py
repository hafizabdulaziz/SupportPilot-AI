"""Deterministic conversational handling for the general support agent.

Greetings, introductions and meta questions ("can I share?") are not support
lookups. They are answered directly without invoking a business tool, without
claiming any action and without escalating to a human. This is intentionally
not an LLM: the replies are fixed, safe guidance.
"""

from __future__ import annotations

import re
from typing import Optional

_GREETING_WORDS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "salam",
        "salaam",
        "assalam",
        "alaikum",
        "good",
        "morning",
        "afternoon",
        "evening",
    }
)
_GREETING_FILLER = frozenset(
    {"there", "team", "support", "supportpilot", "bot", "assistant", "please", "and"}
)
_SUPPORT_HINT_RE = re.compile(
    r"\b(order|refund|return|delivery|deliver|shipping|shipment|tracking|track|"
    r"product|price|pricing|stock|warranty|invoice|payment|address|cancel|"
    r"damaged|wrong|late|delayed|missing|arrived|requirement|issue|problem|"
    r"error|broken|not working)\b",
    re.IGNORECASE,
)
_NON_NAME_RE = re.compile(
    r"\b(having|issue|problem|error|question|looking|trying|interested|here|"
    r"sorry|not|confused|need|want|help)\b",
    re.IGNORECASE,
)
_THANKS_WORDS = frozenset(
    {
        "thanks",
        "thank",
        "you",
        "thx",
        "appreciate",
        "it",
        "that",
        "so",
        "much",
        "for",
        "the",
        "help",
        "ok",
        "okay",
        "great",
    }
)
_FAREWELL_WORDS = frozenset({"bye", "goodbye", "see", "you", "later", "good", "night", "take", "care"})

GREETING_REPLY = (
    "Hello! I'm the SupportPilot support agent. I can help with order status, delivery "
    "questions, refunds, product information and your company's support knowledge. "
    "What can I help you with?"
)
INTRODUCTION_REPLY = (
    "Thanks for the introduction. How can I help you today? For an order or delivery "
    "question, include the Order ID so I can verify the right records."
)
SHARING_REPLY = (
    "Yes, please share your question. For order or delivery issues, include the Order ID "
    "and Customer ID. Never share passwords or payment card details."
)
CAPABILITY_REPLY = (
    "I can look up order and delivery details for your company, evaluate refund "
    "eligibility, search active products and answer from your company's FAQ and "
    "knowledge base. I cannot change orders or issue refunds directly."
)
THANKS_REPLY = "You're welcome. Is there anything else I can help you with?"
FAREWELL_REPLY = "Goodbye! If you need support later, start a new conversation."


def _normalize(message: str) -> str:
    text = " ".join((message or "").lower().split())
    return re.sub(r"[!?.,;:]+", " ", text).strip()


def conversational_reply(message: str) -> Optional[str]:
    """Returns a safe conversational reply, or None for a real support request.

    Anything that mentions a support topic always continues through the normal
    classification and tool path, even if it also contains a greeting.
    """

    text = _normalize(message)
    if not text or len(text) > 220:
        return None
    if _SUPPORT_HINT_RE.search(text):
        return None

    tokens = text.split()
    if (
        any(token in _GREETING_WORDS for token in tokens)
        and all(token in _GREETING_WORDS or token in _GREETING_FILLER for token in tokens)
    ):
        return GREETING_REPLY

    if re.search(r"\b(my name is|call me)\b", text):
        return INTRODUCTION_REPLY
    if (
        re.match(r"^(i am|i'm|this is)\s+[a-z][a-z .'-]{0,40}$", text)
        and not _NON_NAME_RE.search(text)
    ):
        return INTRODUCTION_REPLY

    if re.search(r"\b(can|may|could) i (share|send|ask|tell|explain)\b", text) or re.search(
        r"\bi have a question\b", text
    ):
        return SHARING_REPLY

    if re.search(
        r"\b(what can you do|how can you help|what do you do|can you help|help me)\b",
        text,
    ):
        return CAPABILITY_REPLY

    if tokens and all(token in _THANKS_WORDS for token in tokens) and any(
        token in ("thanks", "thank", "thx", "appreciate") for token in tokens
    ):
        return THANKS_REPLY

    if tokens and all(token in _FAREWELL_WORDS for token in tokens) and any(
        token in ("bye", "goodbye") for token in tokens
    ):
        return FAREWELL_REPLY

    return None
