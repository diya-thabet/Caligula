"""Filesystem-backed `SkillLibrary` reading Markdown playbooks with frontmatter."""

from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path

from caligula.application.ports.skills import SkillSpec

_SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def parse_skill(text: str, default_name: str = "") -> SkillSpec:
    """Parse a Markdown playbook with `---` frontmatter (`name`, `summary`, `specialists`, `claim_types`)."""
    meta: dict[str, str] = {}
    body = text.strip()
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) < 3:
            raise ValueError("unterminated skill frontmatter")
        for line in parts[1].splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                raise ValueError(f"invalid frontmatter line: {line!r}")
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
        body = parts[2].strip()
    name = meta.get("name") or default_name
    if not _SKILL_NAME.fullmatch(name):
        raise ValueError(f"invalid skill name: {name!r}")
    summary = meta.get("summary", "").strip()
    if not summary:
        raise ValueError(f"skill {name!r} is missing a summary")
    specialists = tuple(s.strip() for s in meta.get("specialists", "").split(",") if s.strip())
    claim_types = tuple(c.strip() for c in meta.get("claim_types", "").split(",") if c.strip())
    return SkillSpec(name=name, summary=summary, specialists=specialists, claim_types=claim_types, body=body)


class FileSkillLibrary:
    """Loads versioned Markdown playbooks from a directory (default: bundled playbooks)."""

    def __init__(self, root: Path | None = None):
        self._skills: dict[str, SkillSpec] = {}
        if root is None:
            entries = sorted(
                (p for p in files("caligula.adapters.skills").joinpath("playbooks").iterdir() if p.name.endswith(".md")),
                key=lambda p: p.name,
            )
            for entry in entries:
                spec = parse_skill(entry.read_text(encoding="utf-8"), default_name=Path(entry.name).stem)
                self._skills[spec.name] = spec
        else:
            for path in sorted(Path(root).glob("*.md")):
                spec = parse_skill(path.read_text(encoding="utf-8"), default_name=path.stem)
                self._skills[spec.name] = spec

    def index(self, specialist: str | None = None, claim_type: str | None = None) -> list[SkillSpec]:
        out: list[SkillSpec] = []
        ct = (claim_type or "").lower()
        for spec in sorted(self._skills.values(), key=lambda s: s.name):
            if specialist and spec.specialists and specialist not in spec.specialists:
                continue
            if ct and spec.claim_types and not any(k.lower() in ct for k in spec.claim_types):
                continue
            out.append(spec)
        return out

    def load(self, name: str) -> str | None:
        if not _SKILL_NAME.fullmatch(name):
            return None
        spec = self._skills.get(name)
        return spec.body if spec else None
