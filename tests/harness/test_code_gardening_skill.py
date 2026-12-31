"""Testes de contrato, catálogo, FinOps e estrutura da skill code-gardening."""

from __future__ import annotations

import re

import check_structure
import config

REPO_ROOT = config.REPO_ROOT
SKILL_DIR = REPO_ROOT / "plugin" / "skills" / "code-gardening"
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_MD = SKILL_DIR / "references" / "ci-finops-and-ratchet.md"
PHASE2_REF_MD = SKILL_DIR / "references" / "phase2-structural-blueprint.md"
HOST_ABS_PATH_RE = re.compile(r"(?:^|[\s`'\"(])/(?:home|Users|root|data|opt|var|tmp)/|[A-Za-z]:\\")


def _combined_docs() -> str:
    return "\n".join(
        (
            SKILL_MD.read_text(encoding="utf-8"),
            REF_MD.read_text(encoding="utf-8"),
        )
    )


def test_skill_front_matter_line_limit_and_zero_python_files() -> None:
    assert SKILL_MD.is_file(), "missing plugin/skills/code-gardening/SKILL.md"
    assert REF_MD.is_file(), (
        "missing plugin/skills/code-gardening/references/ci-finops-and-ratchet.md"
    )
    assert list(SKILL_DIR.rglob("*.py")) == []

    skill_text = SKILL_MD.read_text(encoding="utf-8")
    assert len(skill_text.splitlines()) <= 200
    meta = check_structure.parse_front_matter(skill_text)
    assert meta is not None
    assert meta.get("name") == "code-gardening"
    description = meta.get("description", "")
    assert 30 <= len(description) <= 1024
    assert check_structure.check_skill_folder(SKILL_DIR, REPO_ROOT) == []
    assert "references/ci-finops-and-ratchet.md" in skill_text

    for path in sorted(p for p in SKILL_DIR.rglob("*") if p.is_file()):
        content = path.read_text(encoding="utf-8")
        assert check_structure.LEAK_TERMS.findall(content) == [], f"{path.name} contains LEAK_TERMS"
        for line_no, line in enumerate(content.splitlines(), start=1):
            leaks = check_structure.find_line_leaks(line)
            assert leaks == [], f"{path.name}:{line_no} leaked {leaks}"


def test_skill_documents_five_zones_four_phases_reproduce_first_and_ratchet() -> None:
    combined = _combined_docs()
    lowered = combined.lower()

    assert "safe outputs" in lowered
    for zone in ("Zona 0", "Zona 1", "Zona 2", "Zona 3", "Zona 4"):
        assert zone in combined, f"code-gardening docs missing `{zone}`"

    for phase in ("Fase 0", "Fase 1", "Fase 2", "Fase 3"):
        assert phase in combined, f"code-gardening docs missing `{phase}`"

    assert "reproduce-first" in lowered
    assert re.search(
        r"reprodu[cç][aã]o.*antes\s+de\s+qualquer\s+edi[cç][aã]o",
        lowered,
    ), "Reproduce-First must require verifiable reproduction before edits"

    assert "ciclo ratchet" in lowered
    assert re.search(r">=\s*2`?\s*revis[õo]es", combined)
    assert "stdlib-only" in lowered
    assert re.search(
        r"removid[ao].*prosa|remover.*prosa|remo[cç][aã]o\s+da\s+prosa",
        lowered,
    ), "Ciclo Ratchet must document removing redundant prose after promotion"


def test_finops_governance_limits_explicitly_enforced() -> None:
    combined = _combined_docs()
    lowered = combined.lower()

    assert "opt-in" in lowered
    assert "US$ 0,00" in combined
    assert "zero-audit skip" in lowered
    assert re.search(r"`?7`?\s*dias", combined)
    assert "git rev-list --count" in combined
    assert re.search(r"timeout-minutes\s*<=?\s*15", combined)
    assert "--max-turns" in combined
    assert "--max-budget-usd" in combined
    assert "maintenance-only mode" in lowered
    assert re.search(r"`?5`?\s*draft\s*prs", lowered)
    assert re.search(r"`?1`?\s*issue\s*semanal", lowered)
    assert re.search(r"`?<=?\s*4`?\s*arquivos", lowered)
    assert re.search(r"`?<\s*100`?\s*linhas", lowered)
    assert re.search(r"`?0`?\s*\*?auto-merge\*?", lowered)

    for protected in (".github/", "AGENTS.md", "harness/core.toml", ".harness/", "tests/**"):
        assert protected in combined, f"code-gardening docs missing protected surface `{protected}`"


def test_catalog_entry_and_check_structure_clean() -> None:
    cat = config.load_catalog(REPO_ROOT)
    assert "code-gardening" in cat.skills
    entry = cat.skills["code-gardening"]
    assert entry.regime == "standalone"
    assert entry.min_profile == 2
    assert {"write-tests", "fix-bug", "review", "pipeline-ci-cd"} <= set(entry.composes_with)
    assert entry.detect_hints == ()

    assert check_structure.check_catalog(REPO_ROOT) == []
    assert check_structure.check_plugin(REPO_ROOT) == []


def test_skill_documents_health_metrics_contract_and_orchestrator_neutrality() -> None:
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    combined = _combined_docs()
    lowered = combined.lower()

    assert len(skill_text.splitlines()) <= 200
    assert list(SKILL_DIR.rglob("*.py")) == []

    assert ".harness/runtime/health_metrics.py" in combined
    for flag in (
        "--format json",
        "--zero-audit-skip",
        "--check-baseline",
        "--fail-on-expired-waiver",
        "--sensor-report",
    ):
        assert flag in combined, f"code-gardening docs missing `{flag}`"

    assert "v1.0" in combined
    assert "llm01" in lowered
    assert "texto livre" in lowered
    assert "[gardening]" in combined
    assert "[gardening.baseline]" in combined
    for key in ("max_waivers", "max_suppressions", "max_boundary_exceptions"):
        assert key in combined, f"code-gardening docs missing `{key}`"

    for path in sorted(p for p in SKILL_DIR.rglob("*") if p.is_file()):
        content = path.read_text(encoding="utf-8")
        assert check_structure.LEAK_TERMS.findall(content) == [], f"{path.name} contains LEAK_TERMS"
        assert "openbot" not in content.lower(), f"{path.name} must remain orchestrator-neutral"


def test_skill_aaif_budget_preserved() -> None:
    raw_lf = SKILL_MD.read_bytes().replace(b"\r\n", b"\n")
    skill_text = raw_lf.decode("utf-8")
    assert len(raw_lf) <= 5_000, f"SKILL.md exceeds 5000 LF bytes ({len(raw_lf)})"
    assert len(skill_text.splitlines()) <= 200
    assert list(SKILL_DIR.rglob("*.py")) == []

    meta = check_structure.parse_front_matter(skill_text)
    assert meta is not None
    assert meta.get("name") == "code-gardening"
    assert meta.get("license") == "MIT"
    description = meta.get("description", "")
    assert 30 <= len(description) <= 1024
    assert "references/phase2-structural-blueprint.md" in skill_text
    assert check_structure.check_skill_folder(SKILL_DIR, REPO_ROOT) == []


def test_phase2_structural_blueprint_sections_and_7_criteria() -> None:
    assert PHASE2_REF_MD.is_file(), (
        "missing plugin/skills/code-gardening/references/phase2-structural-blueprint.md"
    )
    text = PHASE2_REF_MD.read_text(encoding="utf-8")
    lowered = text.lower()

    # Blueprint N0..N8
    for node in ("N0", "N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"):
        assert re.search(rf"\b{node}\b", text), f"blueprint missing node `{node}`"

    # Fórmulas e limites do Orçamento Dual
    assert re.search(r"L_move\s*<=\s*350", text)
    assert re.search(r"L_churn\s*<=\s*75", text)
    assert "L_eff" in text
    assert re.search(r"0\.10\s*\*\s*L_move", text)
    assert re.search(r"L_eff\s*=\s*L_churn\s*\+\s*0\.10\s*\*\s*L_move\s*<=\s*100", text)
    assert re.search(r"<=\s*6`?\s*arquivos", text)

    # 3 movimentos estruturais
    for movement in (
        "M1_EXTRACT_CLOSURE_ROUTER",
        "M2_BREAK_CYCLE_DIP",
        "M4_CONSOLIDATE_CLONES",
    ):
        assert movement in text, f"blueprint missing movement `{movement}`"

    # Códigos dedicados de aborto
    assert "EXIT_TEST_TAMPERING" in text
    assert re.search(r"EXIT_TEST_TAMPERING.*\b10\b|\b10\b.*EXIT_TEST_TAMPERING", text)
    assert "EXIT_CONTRACT_DRIFT" in text
    assert re.search(r"EXIT_CONTRACT_DRIFT.*\b11\b|\b11\b.*EXIT_CONTRACT_DRIFT", text)
    assert "allow_self_heal" in text

    # Schemas JSON LLM01-safe
    assert "llm01" in lowered
    assert "additionalproperties" in lowered
    for schema_name in ("entropy_report", "debt_ledger", "SurgicalTaskContract"):
        assert schema_name in text, f"blueprint missing schema `{schema_name}`"

    # 6 invariantes cross-repo
    for token in (
        "[gardening.cross_repo]",
        "frozen_paths",
        "BLOCKED_CROSS_REPO",
        "public_export_modules",
        "CROSS_REPO_CONTRACT_PARITY",
    ):
        assert token in text, f"blueprint missing cross-repo invariant token `{token}`"
    assert "openapi" in lowered
    assert re.search(r"paridade\s+ast\s+p[uú]blica|superf[ií]cie\s+p[uú]blica", lowered)

    # Integração determinística da Fase 2B
    for token in (
        "py-code-hygiene",
        "--ingest-sensor-report",
        "--emit-sensor-report",
        "cooling_off_hours",
        "health_metrics.py",
    ):
        assert token in text, f"blueprint missing Phase 2B integration token `{token}`"
    assert "draft pr" in lowered
    assert re.search(r"`?0`?\s*\*?auto-merge\*?|sem\s+auto-merge", lowered)

    # 7 critérios binários céticos do code-reviewer em N7
    assert "code-reviewer" in text
    for criterion in (
        "BEHAVIORAL_EQUIVALENCE",
        "MONOTONIC_ENTROPY_DROP",
        "DUAL_BUDGET_COMPLIANCE",
        "NO_NEW_SUPPRESSIONS",
        "MOCK_ANCHOR_PRESERVATION",
        "CLOSURE_AND_SCOPE_SAFETY",
        "CROSS_REPO_CONTRACT_PARITY",
    ):
        assert criterion in text, f"blueprint missing N7 criterion `{criterion}`"


def test_skill_zero_leak_terms_private_orchestrators_and_host_paths() -> None:
    files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
    assert files, "expected files inside plugin/skills/code-gardening/"
    assert list(SKILL_DIR.rglob("*.py")) == []

    for path in files:
        content = path.read_text(encoding="utf-8")
        assert check_structure.LEAK_TERMS.findall(content) == [], f"{path.name} contains LEAK_TERMS"
        assert "openbot" not in content.lower(), f"{path.name} references private orchestrator"
        for line_no, line in enumerate(content.splitlines(), start=1):
            leaks = check_structure.find_line_leaks(line)
            assert leaks == [], f"{path.name}:{line_no} leaked {leaks}"
            assert not HOST_ABS_PATH_RE.search(line), (
                f"{path.name}:{line_no} contains host absolute path"
            )
