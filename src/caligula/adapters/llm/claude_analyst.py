"""`ClaimAnalyst` adapter on the Claude API (structured outputs).

Prompts and schemas are shared with the other providers (`analyst_base`).
"""

from __future__ import annotations

import time
from collections.abc import Callable

import anthropic

from caligula.adapters.llm.analyst_base import RefusalError, StructuredAnalyst, T
from caligula.application.ports.llm import UsageRecord

MODEL = "claude-opus-5"
# Route policy declines to Anthropic's recommended fallback model instead of failing the call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

__all__ = ["FALLBACK_BETA", "MODEL", "ClaudeAnalyst", "RefusalError"]


class ClaudeAnalyst(StructuredAnalyst):
    def __init__(self, client: anthropic.Anthropic | None = None, model: str = MODEL,
                 on_usage: Callable[[UsageRecord], None] | None = None):
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.on_usage = on_usage

    def _parse(self, system: str, prompt: str, schema: type[T]) -> T:
        started = time.monotonic()
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        if self.on_usage:
            usage = getattr(response, "usage", None)
            self.on_usage(UsageRecord(
                role="analyst",
                model=self.model,
                input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
                output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
                latency_ms=int((time.monotonic() - started) * 1000),
            ))
        if response.stop_reason == "refusal":
            raise RefusalError(f"request declined: {response.stop_details}")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise RuntimeError(f"no parsable output (stop_reason={response.stop_reason})")
        return response.parsed_output
