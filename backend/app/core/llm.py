"""Thin OpenAI-compatible LLM client."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class LLMClient:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._client: Optional[OpenAI] = None

    @property
    def available(self) -> bool:
        return self.settings.has_llm()

    @property
    def client(self) -> OpenAI:
        if not self.available:
            raise RuntimeError(
                "LLM is not configured. Set LLM_API_KEY in .env "
                "(OpenAI, Groq, OpenRouter, or any OpenAI-compatible endpoint)."
            )
        if self._client is None:
            self._client = OpenAI(
                api_key=self.settings.llm_api_key,
                base_url=self.settings.llm_base_url,
            )
        return self._client

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        response_format: Optional[Dict[str, Any]] = None,
    ) -> str:
        limit = self.settings.llm_max_tokens if max_tokens is None else max_tokens
        kwargs: Dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": (
                self.settings.llm_temperature if temperature is None else temperature
            ),
            "max_tokens": limit,
        }
        if response_format is not None:
            kwargs["response_format"] = response_format

        response = self._create(**kwargs)

        message = response.choices[0].message
        content = message.content or ""
        # Thinking models may expose chain-of-thought separately.
        if not content:
            content = (
                getattr(message, "reasoning_content", None)
                or getattr(message, "reasoning", None)
                or ""
            )
        return _strip_thinking_leak(str(content).strip())

    def _create(self, **kwargs: Any) -> Any:
        """Create a chat completion, adapting params newer OpenAI models reject."""
        try:
            return self.client.chat.completions.create(**kwargs)
        except Exception as exc:
            msg = str(exc).lower()
            # Newer OpenAI models want max_completion_tokens instead of max_tokens.
            if "max_tokens" in kwargs and "max_completion_tokens" in msg:
                logger.warning("Retrying chat with max_completion_tokens")
                adapted = dict(kwargs)
                adapted["max_completion_tokens"] = adapted.pop("max_tokens")
                try:
                    return self.client.chat.completions.create(**adapted)
                except Exception as exc2:
                    msg2 = str(exc2).lower()
                    # Some reasoning models also reject custom temperature.
                    if "temperature" in adapted and "temperature" in msg2:
                        adapted.pop("temperature", None)
                        return self.client.chat.completions.create(**adapted)
                    raise
            # Some Bedrock/Mantle models reject response_format.
            if kwargs.get("response_format") is not None:
                logger.warning("Retrying chat without response_format")
                adapted = dict(kwargs)
                adapted.pop("response_format", None)
                return self.client.chat.completions.create(**adapted)
            raise

    def chat_json(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: Optional[int] = None,
    ) -> Any:
        # Ask for JSON in the prompt as well — Mantle/thinking models often
        # ignore OpenAI response_format.
        reinforced = list(messages)
        if reinforced and reinforced[-1].get("role") == "user":
            reinforced[-1] = {
                **reinforced[-1],
                "content": (
                    reinforced[-1]["content"]
                    + "\n\nReturn a single valid JSON object only. No markdown."
                ),
            }
        try:
            raw = self.chat(
                reinforced,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
        except Exception:
            raw = self.chat(
                reinforced,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        extracted = _extract_json_payload(raw)
        if extracted is not None:
            return extracted
        logger.exception("Failed to parse LLM JSON: %s", raw[:500])
        raise json.JSONDecodeError("Expecting value", raw or "", 0)


def _strip_thinking_leak(text: str) -> str:
    """Drop chain-of-thought / meta narration that thinking models leak into content."""
    if not text:
        return text
    # Prefer explicit final-answer markers (allow soft variants).
    marker_re = re.compile(
        r"(?im)^\s*(?:final\s+answer|answer|plain english|plain-language summary)\s*:\s*"
    )
    matches = list(marker_re.finditer(text))
    if matches:
        return text[matches[-1].end() :].strip()

    # Common Mantle/Kimi leak: restates the instruction / plans the answer.
    leak_starts = (
        "the user wants me to",
        "the user asked me to",
        "i need to rewrite",
        "i will rewrite",
        "let me rewrite",
        "let me structure",
        "let me double-check",
        "let me verify",
        "let me check",
        "this seems perfect",
        "this flows better",
        "this is good",
        "attempt 1",
        "attempt 2",
        "final check",
        "okay, i need to",
        "looking at the evidence",
        "i'll answer based",
        "i need to be careful",
        "based on the provided evidence, i",
        "that's 3 sentences",
        "that's 2 sentences",
    )
    planning_cues = (
        "let me structure",
        "let me double-check",
        "let me verify",
        "this seems perfect",
        "this flows better",
        "final check",
        "i should",
        "the evidence is synthetic",
        "final answer should",
        "i need to be careful",
        "do not invent terms",
        "clear plain english for non-lawyer",
        "all key details are preserved",
    )
    lower = text.lower()
    looks_like_cot = any(
        lower.startswith(p) or f"\n{p}" in lower[:500] for p in leak_starts
    ) or sum(1 for c in planning_cues if c in lower) >= 2
    if looks_like_cot:
        parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if len(parts) >= 2:
            for part in reversed(parts):
                pl = part.lower()
                if any(pl.startswith(p) for p in leak_starts):
                    continue
                if any(c in pl for c in planning_cues):
                    continue
                if len(part) > 40:
                    return part
    return text


def _extract_json_payload(raw: str) -> Any:
    """Parse JSON from model output, including thinking/prose wrappers."""
    if not raw:
        return None
    text = raw.strip()
    # Strip markdown fences if present.
    if "```" in text:
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
        if fence:
            text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Prefer object / array spans; scan from first brace/bracket.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start >= 0 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None
