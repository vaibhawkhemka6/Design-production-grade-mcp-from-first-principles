"""Turns payslip line items into plain English with the Claude API.

The 2026-07-28 spec has no sampling, so a server that wants an LLM calls one
itself. Only the line items and amounts are sent, never the employee's name.
Tests use `CannedExplainer`, so no test calls the real API.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

import anthropic
from mcp_core.resilience.errors import Permanent, Retryable

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = (
    "You explain Indian payslips to employees in plain English. Use only the line "
    "items given. For each earning and deduction, say in one short sentence what it "
    "is. End with how gross pay becomes net pay. No advice, no guesses about other months."
)


class Explainer(Protocol):
    async def explain(self, payslip: dict[str, Any]) -> str: ...


class ClaudeExplainer:
    def __init__(self, client: anthropic.AsyncAnthropic, model: str = DEFAULT_MODEL) -> None:
        self._client = client
        self._model = model

    @classmethod
    def from_env(cls) -> ClaudeExplainer:
        # Credentials come from the environment (ANTHROPIC_API_KEY or `ant auth login`).
        return cls(
            anthropic.AsyncAnthropic(), os.environ.get("PEOPLEDESK_LLM_MODEL", DEFAULT_MODEL)
        )

    async def explain(self, payslip: dict[str, Any]) -> str:
        lines = {
            k: payslip[k]
            for k in (
                "month",
                "currency",
                "earnings",
                "deductions",
                "gross",
                "total_deductions",
                "net_pay",
            )
        }
        try:
            response = await self._client.beta.messages.create(
                model=self._model,
                max_tokens=2000,
                system=SYSTEM_PROMPT,
                output_config={"effort": "low"},
                # If the model declines, the API retries on a fallback model in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=[{"role": "user", "content": json.dumps(lines)}],
            )
        except anthropic.RateLimitError:
            raise Retryable("The explanation service is busy.", retry_after_s=30) from None
        except (anthropic.APIConnectionError, anthropic.InternalServerError):
            raise Retryable("The explanation service is unavailable.", retry_after_s=30) from None
        except anthropic.APIStatusError:
            raise Permanent("The explanation service rejected the request.") from None
        if response.stop_reason == "refusal":
            raise Permanent("The explanation service declined. Show the raw payslip instead.")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise Permanent("The explanation came back empty. Show the raw payslip instead.")
        return text


class CannedExplainer:
    """Deterministic stand-in for tests and offline demos."""

    async def explain(self, payslip: dict[str, Any]) -> str:
        return (
            f"Gross pay {payslip['gross']} minus deductions {payslip['total_deductions']} "
            f"gives net pay {payslip['net_pay']} {payslip['currency']}."
        )
