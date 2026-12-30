"""Deterministic offline tests for the universal `issue-craft` skill."""

from __future__ import annotations

import re

import check_structure
import config

SKILL_DIR = config.REPO_ROOT / "plugin" / "skills" / "issue-craft"
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_TEMPLATES = SKILL_DIR / "references" / "issue-templates.md"
REF_LIFECYCLE = SKILL_DIR / "references" / "triage-and-lifecycle.md"
SKILL_MAX_BYTES = 5_000
COMPATIBILITY_MAX = 500
NEGATIVE_DESC_RE = re.compile(
    r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b",
    re.IGNORECASE,
)


def _skill_text() -> str:
    assert SKILL_MD.is_file(), f"missing skill file: {SKILL_MD}"
    return SKILL_MD.read_text(encoding="utf-8")


def _bundle_text() -> str:
    parts = [_skill_text()]
    for ref in (REF_TEMPLATES, REF_LIFECYCLE):
        assert ref.is_file(), f"missing reference file: {ref}"
        parts.append(ref.read_text(encoding="utf-8"))
    return "\n\n".join(parts)


def test_skill_md_ptbr_size_lf_and_references() -> None:
    """Requisito 1.1: SKILL.md PT-BR <= 5.000 B LF com links validos para references/*.md."""
    raw = SKILL_MD.read_bytes()
    assert b"\r\n" not in raw, "SKILL.md must use LF line endings only"
    assert len(raw) <= SKILL_MAX_BYTES, f"SKILL.md is {len(raw)} bytes (limit {SKILL_MAX_BYTES})"

    text = raw.decode("utf-8")
    assert "references/issue-templates.md" in text
    assert "references/triage-and-lifecycle.md" in text
    assert REF_TEMPLATES.is_file()
    assert REF_LIFECYCLE.is_file()
    for ref in (REF_TEMPLATES, REF_LIFECYCLE):
        assert b"\r\n" not in ref.read_bytes(), f"{ref.name} must use LF line endings only"


def test_skill_aaif_frontmatter() -> None:
    """Requisito 1.2: frontmatter AAIF valido com polaridade negativa e compatibility <= 500."""
    text = _skill_text()
    meta = check_structure.parse_front_matter(text)
    assert meta is not None, "missing YAML frontmatter"
    assert check_structure.yaml_problems(text) == []
    assert meta.get("name") == "issue-craft"
    assert meta.get("license") == "MIT"

    description = meta.get("description", "")
    assert check_structure.DESCRIPTION_MIN <= len(description) <= check_structure.DESCRIPTION_MAX
    assert NEGATIVE_DESC_RE.search(description), "description must declare negative polarity"

    compatibility = meta.get("compatibility", "")
    assert 1 <= len(compatibility) <= COMPATIBILITY_MAX


def test_skill_no_py_and_no_forbidden_references() -> None:
    """Requisito 1.3: secao Quando NAO usar, zero .py e zero referencias proibidas."""
    text = _skill_text()
    assert "## Quando NÃO usar" in text

    py_files = list(SKILL_DIR.rglob("*.py"))
    assert py_files == [], f"unexpected Python files inside skill dir: {py_files}"

    bundle = _bundle_text()
    # Split tokens to keep this test file clean from literal leak terms if scanned.
    forbidden = (
        "MANAGER_" + "MEMORY.md",
        "Open" + "Bot",
        "knowledge-" + "gap",
        "deep-" + "research",
        "{" + "{",
    )
    for token in forbidden:
        assert token not in bundle, f"forbidden reference found in issue-craft bundle: {token!r}"


def test_skill_title_format_rules() -> None:
    """Requisito 2.1: formato Conventional Commits para features e bugs sem ID de roadmap."""
    bundle = _bundle_text()
    assert "<tipo>(<escopo>): <resumo claro> [PREFIXO-XXX]" in bundle
    assert "fix(<escopo>): <resumo objetivo>" in bundle
    assert "sem ID de roadmap" in bundle


def test_skill_external_title_normalization() -> None:
    """Requisito 2.2: nao rejeitar issue externa pelo titulo e normalizar na triagem."""
    text = _skill_text().lower()
    assert "não rejeite" in text or "nao rejeite" in text
    assert "normaliz" in text
    assert "triagem" in text


def test_skill_four_section_body_contract() -> None:
    """Requisito 2.3: corpo padrao em 4 secoes com Fora de Escopo e Encaixe no Roadmap."""
    bundle = _bundle_text()
    assert "## Contexto" in bundle
    assert "## Evidência no Repositório" in bundle
    assert "## Achados Confirmados no Código" in bundle
    assert "## Critérios de Aceite" in bundle
    assert "Fora de Escopo" in bundle
    assert "## Encaixe no Roadmap" in bundle


def test_skill_evidence_internal_vs_external_bug() -> None:
    """Requisito 2.4: main @ <sha> + arquivo:linha internos; opcional em bugs externos OSS."""
    bundle = _bundle_text()
    assert "main @ <sha>" in bundle
    assert "arquivo:linha" in bundle
    low = bundle.lower()
    assert "passos de reprodução" in low
    assert "esperado" in low
    assert "ambiente" in low or "versão/ambiente" in low
    assert "opciona" in low
    assert "externo" in low


def test_skill_label_taxonomy_and_issue_types() -> None:
    """Requisito 2.5: baseline bug/enhancement/triage/backlog, extensoes e Issue Types."""
    bundle = _bundle_text()
    for label in ("`bug`", "`enhancement`", "`triage`", "`backlog`"):
        assert label in bundle, f"missing baseline label {label}"
    assert "GitHub Issue Types" in bundle
    assert "type:" in bundle
    assert "extens" in bundle.lower()


def test_skill_llm01_untrusted_data_guard() -> None:
    """Requisito 3.1: titulo, corpo e comentarios tratados exclusivamente como dado (LLM01)."""
    text = _skill_text()
    assert "LLM01" in text
    low = text.lower()
    assert "não confiável" in low or "nao confiavel" in low
    assert "título" in low and "corpo" in low and "comentários" in low
    assert "diretivas" in low


def test_skill_human_triage_gate_no_issues_opened() -> None:
    """Requisito 3.2: triagem humana triage -> backlog/ready e proibicao de issues: opened."""
    text = _skill_text()
    assert "triage" in text
    assert "backlog" in text
    assert "ready" in text
    assert "issues: opened" in text
    low = text.lower()
    assert "aprovação humana" in low or "aprovacao humana" in low


def test_skill_oss_hygiene_sanitization() -> None:
    """Requisito 3.3: sanitizacao previa de caminhos locais, tokens, segredos, hosts e PII."""
    text = _skill_text().lower()
    assert "sanitiz" in text
    assert "caminhos locais" in text
    assert "tokens" in text
    assert "segredos" in text
    assert "hosts internos" in text
    assert "pii" in text


def test_skill_deduplication_and_github_source_of_truth() -> None:
    """Requisito 3.4: deduplicacao previa, GitHub fonte unica da verdade e notas em comentario."""
    text = _skill_text().lower()
    assert "deduplic" in text
    assert "fonte única da verdade" in text or "fonte unica da verdade" in text
    assert "comentário" in text or "comentario" in text


def test_skill_traceability_and_regression_closure() -> None:
    """Requisito 3.5: Issue <-> Spec <-> PR, Closes final, Refs/Part of parcial e regressao."""
    bundle = _bundle_text()
    assert "Closes #NNN" in bundle
    assert "Refs #NNN" in bundle
    assert "Part of #NNN" in bundle
    assert "specs/<feature>/" in bundle
    low = bundle.lower()
    assert "regressão" in low
    assert "falhou antes" in low
    assert "asserç" in low
