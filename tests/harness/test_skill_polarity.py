"""AAIF compliance, negative polarity, and PT-BR language checks for all 55 skills."""

from __future__ import annotations

import re
from pathlib import Path

import check_structure
import config
import pytest

SKILLS_DIR = config.REPO_ROOT / "plugin" / "skills"
SKILL_PATHS = tuple(sorted(SKILLS_DIR.glob("*/SKILL.md")))
EXPECTED_SKILL_COUNT = 55
SKILL_MAX_BYTES = 5_000
COMPATIBILITY_MAX = 500
AAIF_ALLOWED_FRONTMATTER_KEYS = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)
ELIGIBLE_COMPATIBILITY_SKILLS = frozenset(
    {
        "azure-terraform-waf",
        "conventional-commits-pr",
        "create-specialist",
        "cross-repo-handoff",
        "ecosystem-audit-triage",
        "ecosystem-delivery-orchestrator",
        "explainer-video",
        "fix-bug",
        "frontend-visual-craft",
        "git-worktree-flow",
        "harness-setup",
        "issue-craft",
        "pipeline-ci-cd",
        "playwright-edge-synthetic",
        "postgres-ci-integration",
        "pr-via-rest-api",
        "product-video-tutorial",
        "review",
        "spec-driven",
        "spec-fast-track",
        "terraform-iac",
        "write-tests",
    }
)
NEGATIVE_DESC_RE = re.compile(
    r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b",
    re.IGNORECASE,
)
NEGATIVE_BODY_RE = re.compile(
    r"(quando\s+n[aã]o\s+usar|n[aã]o\s+use\s+quando|fora\s+de\s+escopo|quando\s+n[aã]o\s+aplicar)",
    re.IGNORECASE,
)
PT_BR_MARKER_RE = re.compile(
    r"\b(n[aã]o|quando|para|sempre|nunca|antes|ap[oó]s|arquivos?|regras?|"
    r"apenas|somente|evite|obrigat[oó]ri[oa]|escopo|uso)\b",
    re.IGNORECASE,
)


def _validate_skill_text(
    text: str,
    slug: str,
    *,
    raw_lf_bytes: int,
    require_compatibility: bool = False,
) -> list[str]:
    """Validate AAIF frontmatter, byte ceiling, negative polarity, and PT-BR markers."""
    errors: list[str] = []
    if raw_lf_bytes > SKILL_MAX_BYTES:
        errors.append(f"{slug}: {raw_lf_bytes} B LF exceeds {SKILL_MAX_BYTES} B limit")

    meta = check_structure.parse_front_matter(text)
    if meta is None:
        return [*errors, f"{slug}: missing YAML frontmatter"]

    yaml_errs = check_structure.yaml_problems(text)
    errors.extend(f"{slug}: invalid YAML: {err}" for err in yaml_errs)

    unknown_keys = sorted(set(meta.keys()) - AAIF_ALLOWED_FRONTMATTER_KEYS)
    if unknown_keys:
        errors.append(f"{slug}: disallowed AAIF frontmatter keys: {', '.join(unknown_keys)}")

    description = meta.get("description", "")
    if not (check_structure.DESCRIPTION_MIN <= len(description) <= check_structure.DESCRIPTION_MAX):
        errors.append(
            f"{slug}: description length {len(description)} outside "
            f"{check_structure.DESCRIPTION_MIN}..{check_structure.DESCRIPTION_MAX}"
        )
    if not NEGATIVE_DESC_RE.search(description):
        errors.append(f"{slug}: missing negative polarity in frontmatter description")

    compatibility = meta.get("compatibility")
    if require_compatibility and not compatibility:
        errors.append(f"{slug}: missing required `compatibility` field")
    if compatibility is not None and not (1 <= len(compatibility) <= COMPATIBILITY_MAX):
        errors.append(
            f"{slug}: compatibility length {len(compatibility)} outside 1..{COMPATIBILITY_MAX}"
        )

    body = check_structure.body_of(text)
    if not NEGATIVE_BODY_RE.search(body):
        errors.append(f"{slug}: missing negative polarity section/clause in body")

    if not PT_BR_MARKER_RE.search(text):
        errors.append(f"{slug}: missing PT-BR language markers")

    return errors


def test_plugin_has_exact_55_skills() -> None:
    assert len(SKILL_PATHS) == EXPECTED_SKILL_COUNT


@pytest.mark.parametrize("skill_path", SKILL_PATHS, ids=lambda path: path.parent.name)
def test_skill_aaif_and_polarity(skill_path: Path) -> None:
    slug = skill_path.parent.name
    raw_lf_bytes = len(skill_path.read_bytes().replace(b"\r\n", b"\n"))
    text = skill_path.read_text(encoding="utf-8")
    errors = _validate_skill_text(
        text,
        slug,
        raw_lf_bytes=raw_lf_bytes,
        require_compatibility=slug in ELIGIBLE_COMPATIBILITY_SKILLS,
    )
    assert errors == []


@pytest.mark.parametrize("slug", sorted(ELIGIBLE_COMPATIBILITY_SKILLS))
def test_eligible_skill_declares_compatibility(slug: str) -> None:
    skill_path = SKILLS_DIR / slug / "SKILL.md"
    meta = check_structure.parse_front_matter(skill_path.read_text(encoding="utf-8"))
    assert meta is not None
    compatibility = meta.get("compatibility", "")
    assert 1 <= len(compatibility) <= COMPATIBILITY_MAX


def test_synthetic_missing_description_polarity_fails(tmp_path: Path) -> None:
    skill_file = tmp_path / "demo" / "SKILL.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text(
        "---\n"
        "name: demo\n"
        'description: "Executa validação determinística de contratos de dados."\n'
        "license: MIT\n"
        "---\n\n"
        "# Demo\n\n"
        "## Quando NÃO usar\n\n"
        "- Quando não houver contratos.\n",
        encoding="utf-8",
    )
    raw_lf = len(skill_file.read_bytes().replace(b"\r\n", b"\n"))
    errors = _validate_skill_text(
        skill_file.read_text(encoding="utf-8"),
        "demo",
        raw_lf_bytes=raw_lf,
    )
    assert errors == ["demo: missing negative polarity in frontmatter description"]


def test_synthetic_missing_body_polarity_fails(tmp_path: Path) -> None:
    skill_file = tmp_path / "demo" / "SKILL.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text(
        "---\n"
        "name: demo\n"
        'description: "Valida contratos de dados. Não use para scripts genéricos."\n'
        "license: MIT\n"
        "---\n\n"
        "# Demo\n\n"
        "## Uso\n\n"
        "- Sempre valide o contrato antes do deploy.\n",
        encoding="utf-8",
    )
    raw_lf = len(skill_file.read_bytes().replace(b"\r\n", b"\n"))
    errors = _validate_skill_text(
        skill_file.read_text(encoding="utf-8"),
        "demo",
        raw_lf_bytes=raw_lf,
    )
    assert errors == ["demo: missing negative polarity section/clause in body"]


def test_synthetic_non_ptbr_skill_fails(tmp_path: Path) -> None:
    skill_file = tmp_path / "demo" / "SKILL.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text(
        "---\n"
        "name: demo\n"
        'description: "Validates database migrations and schema contracts strictly."\n'
        "license: MIT\n"
        "---\n\n"
        "# Demo\n\n"
        "## Scope\n\n"
        "- Validates schemas.\n",
        encoding="utf-8",
    )
    raw_lf = len(skill_file.read_bytes().replace(b"\r\n", b"\n"))
    errors = _validate_skill_text(
        skill_file.read_text(encoding="utf-8"),
        "demo",
        raw_lf_bytes=raw_lf,
    )
    assert "demo: missing PT-BR language markers" in errors
