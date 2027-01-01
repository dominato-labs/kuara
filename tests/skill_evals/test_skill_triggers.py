"""Deterministic offline trigger precision/recall tests for all 55 Kuara skills."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from . import eval_runner

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO_ROOT / "plugin" / "skills"
SKILL_SLUGS = tuple(sorted(path.parent.name for path in SKILLS_DIR.glob("*/SKILL.md")))
CASES_PATH = Path(__file__).resolve().with_name("cases.json")


def test_catalog_covers_exact_55_skills() -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    assert catalog.version == "1.0"
    assert len(SKILL_SLUGS) == 55
    assert tuple(sorted(catalog.skills.keys())) == SKILL_SLUGS
    total_prompts = sum(
        len(case.positive_prompts) + len(case.negative_prompts) for case in catalog.skills.values()
    )
    assert total_prompts >= 110


@pytest.mark.parametrize("slug", SKILL_SLUGS)
def test_skill_case_aligns_with_ctx02_and_signals(slug: str) -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    case = catalog.skills[slug]
    doc = eval_runner.parse_skill_document(SKILLS_DIR / slug / "SKILL.md")

    assert len(case.positive_prompts) >= 1
    assert len(case.negative_prompts) >= 1
    assert len(case.expected_signals) >= 1
    assert len(case.negative_signals) >= 1
    assert doc.negative_description != ""
    assert doc.negative_body != ""

    positive_haystack = eval_runner.fold_text(
        f"{doc.slug} {doc.positive_description} {doc.positive_body}"
    )
    negative_haystack = eval_runner.fold_text(f"{doc.negative_description} {doc.negative_body}")
    assert any(eval_runner.fold_text(sig) in positive_haystack for sig in case.expected_signals)
    assert any(eval_runner.fold_text(nsig) in negative_haystack for nsig in case.negative_signals)


@pytest.mark.parametrize("slug", SKILL_SLUGS)
def test_skill_positive_prompts_trigger_target(slug: str) -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    case = catalog.skills[slug]
    doc = eval_runner.parse_skill_document(SKILLS_DIR / slug / "SKILL.md")

    for prompt in case.positive_prompts:
        result = eval_runner.evaluate_skill_trigger(
            prompt,
            doc,
            expected_signals=case.expected_signals,
            negative_signals=case.negative_signals,
        )
        assert result.triggered is True, (
            f"{slug}: positive prompt failed to trigger "
            f"(score={result.score}, pos={result.positive_score}, neg={result.negative_penalty})"
        )


@pytest.mark.parametrize("slug", SKILL_SLUGS)
def test_skill_negative_prompts_respect_ctx02_boundary(slug: str) -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    case = catalog.skills[slug]
    doc = eval_runner.parse_skill_document(SKILLS_DIR / slug / "SKILL.md")

    for prompt in case.negative_prompts:
        result = eval_runner.evaluate_skill_trigger(
            prompt,
            doc,
            expected_signals=case.expected_signals,
            negative_signals=case.negative_signals,
        )
        assert result.triggered is False, (
            f"{slug}: negative prompt triggered falsely "
            f"(score={result.score}, pos={result.positive_score}, neg={result.negative_penalty})"
        )


def test_evaluate_all_skills_achieves_perfect_precision_and_recall() -> None:
    summary = eval_runner.evaluate_all_skills(CASES_PATH, SKILLS_DIR)

    assert summary.total_skills == 55
    assert summary.total_cases >= 110
    assert summary.false_positives == 0
    assert summary.false_negatives == 0
    assert summary.precision == 1.0
    assert summary.recall == 1.0
    assert summary.failures == ()


def test_export_promptfoo_config_structure() -> None:
    exported = eval_runner.export_promptfoo_config(CASES_PATH)

    assert isinstance(exported.get("description"), str)
    prompts_obj = exported.get("prompts")
    assert isinstance(prompts_obj, list)
    prompts = cast(list[object], prompts_obj)
    assert len(prompts) >= 1

    tests_obj = exported.get("tests")
    assert isinstance(tests_obj, list)
    tests = cast(list[object], tests_obj)
    assert len(tests) >= 108

    for entry in tests:
        assert isinstance(entry, dict)
        item = cast(dict[str, object], entry)
        assert isinstance(item.get("description"), str)
        vars_obj = item.get("vars")
        assert isinstance(vars_obj, dict)
        vars_dict = cast(dict[str, object], vars_obj)
        assert isinstance(vars_dict.get("skill"), str)
        assert isinstance(vars_dict.get("prompt"), str)
        assert isinstance(vars_dict.get("expected_trigger"), bool)
        assertions_obj = item.get("assert")
        assert isinstance(assertions_obj, list)
        assertions = cast(list[object], assertions_obj)
        assert len(assertions) >= 1


def test_synthetic_trigger_evaluator_distinguishes_positive_and_negative(tmp_path: Path) -> None:
    skill_md = tmp_path / "demo-contracts" / "SKILL.md"
    skill_md.parent.mkdir(parents=True)
    skill_md.write_text(
        "---\n"
        "name: demo-contracts\n"
        'description: "Valida contratos OpenAPI e gera clientes tipados. '
        'Não use para pipelines Spark ou Delta Lake."\n'
        "license: MIT\n"
        "---\n\n"
        "# Demo Contracts\n\n"
        "## Fluxo\n\n"
        "- Exporte o esquema OpenAPI determinístico.\n\n"
        "## Quando NÃO usar\n\n"
        "- Para otimização física de pipelines Spark ou Delta Lake.\n",
        encoding="utf-8",
    )

    doc = eval_runner.parse_skill_document(skill_md)
    pos = eval_runner.evaluate_skill_trigger(
        "Preciso validar um contrato OpenAPI e gerar cliente tipado.",
        doc,
    )
    neg = eval_runner.evaluate_skill_trigger(
        "Quero tunar um pipeline Spark com Delta Lake.",
        doc,
    )

    assert pos.triggered is True
    assert neg.triggered is False


def test_openai_responses_skill_contract() -> None:
    import tomllib

    slug = "openai-responses-api"
    skill = SKILLS_DIR / slug / "SKILL.md"
    assert skill.is_file()
    assert len(skill.read_bytes().replace(b"\r\n", b"\n")) <= 5000
    doc = eval_runner.parse_skill_document(skill)
    assert "anthropic" in doc.negative_description.lower()
    assert "codex" in doc.negative_description.lower()
    reference = (skill.parent / "references" / "responses-and-agents-sdk.md").read_text()
    for term in (
        "/v1/responses/compact",
        "strict",
        "prompt_cache_options",
        "developer",
        "MCPServerStreamableHttp",
        "HostedMCPTool",
        "trace_include_sensitive_data=False",
    ):
        assert term in reference
    pack = REPO_ROOT / "harness" / "packs" / "ai-agents" / "pack.toml"
    assert slug in tomllib.loads(pack.read_text())["pack"]["skills"]
