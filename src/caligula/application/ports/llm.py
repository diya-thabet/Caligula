"""Model ports: structured analysis calls, the attribution judge, and agent tool loops.

The investigation workflow depends on these interfaces only; which model
and SDK run behind them is an adapter's business.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from caligula.domain.model.attribution import JudgeRating
from caligula.domain.model.claims import Allegation
from caligula.domain.model.documents import Document
from caligula.domain.model.evidence import EvidenceEdge, FinancialFigure
from caligula.domain.model.intake import Intake

if TYPE_CHECKING:
    from caligula.application.investigation.plan import PlanDraft

Tool = Callable[..., str]


@dataclass(frozen=True)
class UsageRecord:
    """Telemetry for one model request: tokens, latency, retries, and optional error."""

    role: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    retries: int = 0
    error: str | None = None


class ToolRefusal(Exception):
    """Raised by a tool to refuse a call; the message goes back to the agent as a tool error."""


class ClaimAnalyst(Protocol):
    """Single structured calls. Outputs are proposals that code validates."""

    def classify(self, text: str) -> Intake: ...

    def decompose(self, allegation_id: str, text: str) -> Allegation: ...

    def plan(self, allegation: Allegation) -> PlanDraft: ...

    def read(self, allegation: Allegation, doc: Document) -> tuple[list[EvidenceEdge], list[FinancialFigure]]: ...


class AttributionJudge(Protocol):
    """Reads one summary sentence against the quotes it cites. Its "supported" is kept only
    if code finds the words it points to in a cited quote."""

    def judge(self, sentence: str, evidence: list[tuple[str, str]]) -> JudgeRating: ...


class AgentRunner(Protocol):
    """Runs one agent: a model-driven loop over `tools` until it stops calling them.

    Tools are plain functions whose signature and docstring describe them; a
    tool refuses a call by raising `ToolRefusal`.
    """

    def run(
        self,
        system: str,
        tools: list[Tool],
        brief: str,
        max_iterations: int,
        done: Callable[[], bool],
        web_search: bool = False,
        deep: bool = False,
    ) -> str:
        """Returns the final stop reason. `deep` asks for longer reasoning per turn,
        for roles where judgment matters more than speed (the reviewer)."""
        ...
