"""Declarative investigative skills port.

Skills are reusable investigative playbooks (e.g. how to verify a rewritten
official page via Wayback, or how to pivot FR/AR queries before recording an
absence). They advise strategy only: they never bypass validation, provenance
collapsing, privacy masking, or legal gates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SkillSpec:
    name: str
    summary: str
    specialists: tuple[str, ...] = ()
    claim_types: tuple[str, ...] = ()
    body: str = ""


class SkillLibrary(Protocol):
    """Provides progressive-disclosure skill indexes and bodies on demand."""

    def index(self, specialist: str | None = None, claim_type: str | None = None) -> list[SkillSpec]: ...

    def load(self, name: str) -> str | None: ...
