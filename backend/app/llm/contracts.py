"""Small, provider-independent LLM contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

_ALLOWED_ROLES = frozenset({"system", "user", "assistant", "tool"})
_MAX_MESSAGE_CHARS = 32000


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str

    def __post_init__(self) -> None:
        role = (self.role or "").strip().lower()
        if role not in _ALLOWED_ROLES:
            raise ValueError("Unsupported chat role.")
        content = self.content if isinstance(self.content, str) else str(self.content or "")
        if not content.strip():
            raise ValueError("Chat message content cannot be blank.")
        if len(content) > _MAX_MESSAGE_CHARS:
            content = content[:_MAX_MESSAGE_CHARS]
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "content", content)

    def as_dict(self) -> dict:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int = 0
    parameter_billions: Optional[float] = None
    family: Optional[str] = None

    @property
    def base_name(self) -> str:
        return self.name.split(":", 1)[0]


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    provider: str
    duration_ms: int
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None


@dataclass(frozen=True)
class LLMStatus:
    provider: str
    available: bool
    model: Optional[str] = None
    installed_models: Tuple[str, ...] = ()
    error_code: Optional[str] = None
    detail: str = ""

    def as_public_dict(self) -> dict:
        return {
            "provider": self.provider,
            "available": self.available,
            "model": self.model,
            "installed_models": list(self.installed_models),
            "error_code": self.error_code,
            "detail": self.detail,
        }
