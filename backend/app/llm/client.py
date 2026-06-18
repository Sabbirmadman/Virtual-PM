"""Provider-agnostic LLM client.

Uses **Instructor** over OpenAI Structured Outputs / Anthropic tool-use to return
Pydantic-validated objects. All four task methods (``extract``, ``classify``,
``adjudicate``, ``draft``) share one code path: they assemble a cache-friendly
prompt (static system text first), call the provider with ``response_model=`` set,
and centralize retries (tenacity), timeouts, and graceful degradation.

Graceful degradation (build-contract requirement): if no API key is configured,
the SDK/Instructor packages are not installed, or the call fails after retries,
we DO NOT raise — we log and return a deterministic *stub* instance of the
requested ``response_model`` built by introspecting its fields and filling
defaults / empty values. This lets the rest of the system run offline in dev.

Imports of instructor/openai/anthropic/tenacity are guarded so this module
imports even when those packages are absent (the stub path is taken instead).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

from app.core.config import settings

if TYPE_CHECKING:  # pragma: no cover
    from app.models.core import Project

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# ---------------------------------------------------------------------------
# Optional dependencies — guarded so app.llm imports without the SDKs present.
# ---------------------------------------------------------------------------
try:  # Instructor + provider SDKs
    import instructor  # type: ignore

    _HAS_INSTRUCTOR = True
except Exception:  # noqa: BLE001
    instructor = None  # type: ignore
    _HAS_INSTRUCTOR = False

try:
    from openai import AsyncOpenAI  # type: ignore

    _HAS_OPENAI = True
except Exception:  # noqa: BLE001
    AsyncOpenAI = None  # type: ignore
    _HAS_OPENAI = False

try:
    from anthropic import AsyncAnthropic  # type: ignore

    _HAS_ANTHROPIC = True
except Exception:  # noqa: BLE001
    AsyncAnthropic = None  # type: ignore
    _HAS_ANTHROPIC = False

try:
    from tenacity import (  # type: ignore
        retry,
        retry_if_exception_type,
        stop_after_attempt,
        wait_exponential,
    )

    _HAS_TENACITY = True
except Exception:  # noqa: BLE001
    _HAS_TENACITY = False


# Tuning knobs (kept module-level so tests can tweak).
_MAX_ATTEMPTS = 3
_REQUEST_TIMEOUT_SECONDS = 60.0
_MAX_OUTPUT_TOKENS = 4096
# Default system text placed FIRST in every call so providers can cache the head.
_DEFAULT_SYSTEM = (
    "You are a precise requirements-engineering assistant. "
    "Return ONLY data that conforms exactly to the provided schema."
)


class LLMConfig(BaseModel):
    """Resolved provider configuration for one client."""

    provider: str  # "openai" | "anthropic"
    model: str
    api_key: str | None = None


def _stub_instance(model: type[T]) -> T:
    """Construct a minimal valid instance of ``model`` using field defaults.

    Every schema field defines a default (see app.llm.schemas), so a bare
    ``model()`` validates. If a model lacking defaults is ever passed, we fall
    back to filling each required field with a type-appropriate empty value.
    """
    try:
        return model()  # all pipeline schemas have defaults on every field
    except Exception:  # noqa: BLE001 - introspect + fill empties as a last resort
        values: dict[str, Any] = {}
        for name, field in model.model_fields.items():
            if not field.is_required():
                continue
            ann = field.annotation
            values[name] = _empty_for_annotation(ann)
        return model(**values)


def _empty_for_annotation(ann: Any) -> Any:
    """Best-effort empty value for a type annotation (used only as a fallback)."""
    origin = getattr(ann, "__origin__", None)
    if ann in (str,):
        return ""
    if ann in (int,):
        return 0
    if ann in (float,):
        return 0.0
    if ann in (bool,):
        return False
    if origin in (list, set, tuple) or ann in (list, set, tuple):
        return []
    if origin in (dict,) or ann in (dict,):
        return {}
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return _stub_instance(ann)
    return None


class LLMClient:
    """Provider-agnostic, structured-output LLM client with offline fallback."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client: Any | None = None
        self._init_error: str | None = None
        self._build_client()

    # -- construction --------------------------------------------------------

    def _build_client(self) -> None:
        """Build the Instructor-wrapped async client, or record why we can't."""
        if not self.config.api_key:
            self._init_error = "no api_key configured"
            return
        if not _HAS_INSTRUCTOR:
            self._init_error = "instructor not installed"
            return

        provider = self.config.provider.lower()
        try:
            if provider == "openai":
                if not _HAS_OPENAI:
                    self._init_error = "openai SDK not installed"
                    return
                base = AsyncOpenAI(
                    api_key=self.config.api_key, timeout=_REQUEST_TIMEOUT_SECONDS
                )
                self._client = instructor.from_openai(base)
            elif provider == "anthropic":
                if not _HAS_ANTHROPIC:
                    self._init_error = "anthropic SDK not installed"
                    return
                base = AsyncAnthropic(
                    api_key=self.config.api_key, timeout=_REQUEST_TIMEOUT_SECONDS
                )
                self._client = instructor.from_anthropic(base)
            else:
                self._init_error = f"unknown provider {self.config.provider!r}"
        except Exception as exc:  # noqa: BLE001
            self._init_error = f"client init failed: {exc}"
            self._client = None

    @property
    def available(self) -> bool:
        """True when a real provider call can be attempted."""
        return self._client is not None

    # -- public task methods (all share one path) ----------------------------

    async def extract(
        self, prompt: str, response_model: type[T], *, system: str | None = None
    ) -> T:
        return await self._call(prompt, response_model, system=system, task="extract")

    async def classify(
        self, prompt: str, response_model: type[T], *, system: str | None = None
    ) -> T:
        return await self._call(prompt, response_model, system=system, task="classify")

    async def adjudicate(
        self, prompt: str, response_model: type[T], *, system: str | None = None
    ) -> T:
        return await self._call(prompt, response_model, system=system, task="adjudicate")

    async def draft(
        self, prompt: str, response_model: type[T], *, system: str | None = None
    ) -> T:
        return await self._call(prompt, response_model, system=system, task="draft")

    # -- internals -----------------------------------------------------------

    def _messages(self, prompt: str, system: str | None) -> tuple[str, list[dict]]:
        """Assemble cache-friendly inputs: static system text first, then prompt.

        Returns (system_text, user_messages). Keeping the system head stable across
        calls maximizes provider prompt-cache hits.
        """
        system_text = system or _DEFAULT_SYSTEM
        messages = [{"role": "user", "content": prompt}]
        return system_text, messages

    async def _call(
        self,
        prompt: str,
        response_model: type[T],
        *,
        system: str | None,
        task: str,
    ) -> T:
        if not self.available:
            logger.info(
                "LLM stub used for task=%s model=%s (%s)",
                task,
                response_model.__name__,
                self._init_error or "client unavailable",
            )
            return _stub_instance(response_model)

        system_text, messages = self._messages(prompt, system)

        async def _do_request() -> T:
            kwargs: dict[str, Any] = {
                "model": self.config.model,
                "response_model": response_model,
                "messages": messages,
            }
            if self.config.provider.lower() == "anthropic":
                # Anthropic requires system as a top-level arg + max_tokens.
                kwargs["system"] = system_text
                kwargs["max_tokens"] = _MAX_OUTPUT_TOKENS
            else:
                # OpenAI: prepend the static system message (cache-friendly head).
                kwargs["messages"] = [
                    {"role": "system", "content": system_text},
                    *messages,
                ]
            return await self._client.chat.completions.create(**kwargs)

        try:
            if _HAS_TENACITY:
                runner = retry(
                    reraise=True,
                    stop=stop_after_attempt(_MAX_ATTEMPTS),
                    wait=wait_exponential(multiplier=0.5, min=0.5, max=8),
                    retry=retry_if_exception_type(Exception),
                )(_do_request)
                return await runner()
            return await _do_request()
        except Exception as exc:  # noqa: BLE001 - degrade to deterministic stub
            logger.warning(
                "LLM call failed for task=%s model=%s after retries (%s); using stub",
                task,
                response_model.__name__,
                exc,
            )
            return _stub_instance(response_model)


def get_llm_client(project: "Project | None" = None) -> LLMClient:
    """Build an :class:`LLMClient` from a Project, falling back to settings.

    Provider/model come from the project when set, else from global settings.
    The API key is selected by the resolved provider.
    """
    provider = (getattr(project, "llm_provider", None) or settings.llm_provider).lower()
    model = getattr(project, "llm_model", None) or settings.llm_model

    if provider == "anthropic":
        api_key = settings.anthropic_api_key
    else:
        api_key = settings.openai_api_key

    return LLMClient(LLMConfig(provider=provider, model=model, api_key=api_key))


__all__ = ["LLMConfig", "LLMClient", "get_llm_client"]
