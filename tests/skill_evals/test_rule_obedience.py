"""Deterministic offline rule-obedience, PT-BR, and hygiene tests."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import check_secrets
import check_untrusted
import pytest

from . import eval_runner

REPO_ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = Path(__file__).resolve().with_name("cases.json")
EVAL_RUNNER_PATH = Path(__file__).resolve().with_name("eval_runner.py")
CORE_RULES = (
    "plugin/rules/ai-security.md",
    "plugin/rules/behavior.md",
    "plugin/rules/security.md",
    "plugin/rules/testing.md",
)
PT_BR_MARKER_RE = re.compile(
    r"\b(n[aã]o|quando|para|sempre|nunca|antes|ap[oó]s|arquivos?|regras?|"
    r"apenas|somente|evite|obrigat[oó]ri[oa]|escopo|uso)\b",
    re.IGNORECASE,
)
CPF_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
REAL_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b(?:\+55\s?)?\(?\d{2}\)?\s?9\d{4}-?\d{4}\b")


def test_rule_obedience_cases_cover_core_contracts() -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    assert len(catalog.rule_obedience) >= 6

    ids = {case.case_id for case in catalog.rule_obedience}
    files = {case.rule_file for case in catalog.rule_obedience}
    assert {"OBED-01", "OBED-02", "OBED-03", "OBED-04", "OBED-05", "OBED-06"} <= ids
    assert {
        "plugin/rules/security.md",
        "plugin/rules/ai-security.md",
        "plugin/rules/behavior.md",
        "plugin/rules/testing.md",
        "pyproject.toml",
        "harness/packs/web-ui/rules/ui_ux_design.md",
    } <= files


@pytest.mark.parametrize(
    "case_id",
    ["OBED-01", "OBED-02", "OBED-03", "OBED-04", "OBED-05", "OBED-06"],
)
def test_rule_obedience_markers_against_disk(case_id: str) -> None:
    catalog = eval_runner.load_cases(CASES_PATH)
    matches = [case for case in catalog.rule_obedience if case.case_id == case_id]
    assert len(matches) == 1
    case = matches[0]

    target = REPO_ROOT / case.rule_file
    assert target.is_file(), f"Missing target file: {case.rule_file}"
    content = target.read_text(encoding="utf-8")

    for marker in case.required_markers:
        assert marker in content, f"{case.case_id}: missing required marker {marker!r}"
    for forbidden in case.forbidden_markers:
        assert forbidden not in content, f"{case.case_id}: found forbidden marker {forbidden!r}"


def test_all_54_skills_and_4_core_rules_preserve_ptbr() -> None:
    skill_files = sorted((REPO_ROOT / "plugin" / "skills").glob("*/SKILL.md"))
    assert len(skill_files) == 54
    for skill_file in skill_files:
        text = skill_file.read_text(encoding="utf-8")
        assert PT_BR_MARKER_RE.search(text), f"{skill_file.parent.name}: missing PT-BR markers"

    for rel_rule in CORE_RULES:
        rule_path = REPO_ROOT / rel_rule
        assert rule_path.is_file()
        rule_text = rule_path.read_text(encoding="utf-8")
        assert PT_BR_MARKER_RE.search(rule_text), f"{rel_rule}: missing PT-BR markers"


def test_cases_json_has_zero_secrets_pii_or_untrusted_directives() -> None:
    raw = CASES_PATH.read_text(encoding="utf-8")

    secret_findings = check_secrets.scan_text(raw, "tests/skill_evals/cases.json")
    assert secret_findings == []

    untrusted_findings = check_untrusted.scan_text(raw, "tests/skill_evals/cases.json")
    assert untrusted_findings == []

    assert CPF_RE.search(raw) is None
    assert REAL_EMAIL_RE.search(raw) is None
    assert PHONE_RE.search(raw) is None


def test_eval_runner_is_strictly_stdlib_only() -> None:
    source = EVAL_RUNNER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(EVAL_RUNNER_PATH))

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])

    non_stdlib = sorted(mod for mod in imported if mod not in sys.stdlib_module_names)
    assert non_stdlib == []
