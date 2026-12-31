"""Offline tests for the v1 public catalog JSON Schema and stdlib validator."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import cast

import public_catalog
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "contracts" / "catalog.v1.schema.json"

EXPECTED_SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"
EXPECTED_SCHEMA_ID = "https://github.com/dominato-labs/kuara/contracts/catalog.v1.schema.json"
EXPECTED_ITEM_DEFS = (
    "gateItem",
    "guardItem",
    "ruleItem",
    "subagentItem",
    "tierItem",
    "packItem",
    "trackItem",
    "skillItem",
)


def _load_contract_schema() -> dict[str, object]:
    return public_catalog.load_schema(SCHEMA_PATH)


def _make_base_item(item_id: str, name: str = "Item") -> dict[str, object]:
    return {
        "id": item_id,
        "name": name,
        "summary": "Short descriptive summary for synthetic catalog test coverage.",
        "problem_solved": "Prevents drift between repository sources and public metadata.",
        "when_to_use": "Use when validating the public catalog contract offline.",
    }


def _make_valid_payload() -> dict[str, object]:
    tier_item = _make_base_item("tier-1", "Tier 1")
    tier_item["level"] = 1

    pack_item = _make_base_item("python", "Python")
    pack_item["category"] = "stack"
    pack_item["init_flag"] = "--packs python"
    pack_item["activates"] = {
        "rules_count": 1,
        "gates_count": 2,
        "hooks_count": 0,
        "highlights": ["Strict typing", "Fast linting"],
    }

    skill_item = _make_base_item("spec-driven", "Spec Driven")
    skill_item["track_id"] = "workflow-specs"
    skill_item["regime"] = "core"
    skill_item["tags"] = ["specs", "workflow"]

    return {
        "schema_version": "1.0",
        "locale": "pt-BR",
        "project": {
            "name": "kuara",
            "display_name": "Kûara",
            "version": "0.9.0",
            "license": "MIT",
            "repository_url": "https://github.com/dominato-labs/kuara",
            "providers": ["Antigravity", "Claude Code"],
            "install": {
                "quick_command": "uvx kuara init",
                "python_min_version": "3.11",
                "runtime_dependencies": 0,
            },
        },
        "counts": {
            "gates": 1,
            "guards": 1,
            "rules": 1,
            "subagents": 1,
            "tiers": 1,
            "packs": 1,
            "tracks": 1,
            "skills": 1,
        },
        "core": {
            "gates": [_make_base_item("secret-scan", "Secret Scan")],
            "guards": [_make_base_item("shell-guard", "Shell Guard")],
            "rules": [_make_base_item("agents", "Agents")],
            "subagents": [_make_base_item("implementer", "Implementer")],
            "tiers": [tier_item],
        },
        "playbook": {
            "packs": [pack_item],
            "tracks": [_make_base_item("workflow-specs", "Workflow Specs")],
            "skills": [skill_item],
        },
    }


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def test_schema_2020_12_structure_and_constraints() -> None:
    schema = _load_contract_schema()

    assert schema.get("$schema") == EXPECTED_SCHEMA_URI
    assert schema.get("$id") == EXPECTED_SCHEMA_ID
    title = schema.get("title")
    assert isinstance(title, str) and len(title.strip()) > 0
    assert schema.get("additionalProperties") is False

    props = _as_dict(schema.get("properties"))
    assert _as_dict(props["schema_version"]).get("const") == "1.0"
    assert _as_dict(props["locale"]).get("pattern") == r"^[a-z]{2}(-[A-Z]{2})?$"

    project = _as_dict(props["project"])
    assert project.get("additionalProperties") is False
    install = _as_dict(_as_dict(project["properties"])["install"])
    assert install.get("additionalProperties") is False

    counts = _as_dict(props["counts"])
    assert counts.get("additionalProperties") is False

    core = _as_dict(props["core"])
    assert core.get("additionalProperties") is False

    playbook = _as_dict(props["playbook"])
    assert playbook.get("additionalProperties") is False

    defs = _as_dict(schema.get("$defs"))
    base_item = _as_dict(defs["baseItem"])
    assert "additionalProperties" not in base_item

    for def_name in EXPECTED_ITEM_DEFS:
        item_def = _as_dict(defs[def_name])
        assert item_def.get("allOf") == [{"$ref": "#/$defs/baseItem"}]
        assert item_def.get("unevaluatedProperties") is False

    pack_props = _as_dict(_as_dict(defs["packItem"])["properties"])
    activates = _as_dict(pack_props["activates"])
    assert activates.get("additionalProperties") is False
    assert _as_dict(pack_props["category"]).get("enum") == ["stack", "domain", "ci"]
    assert _as_dict(pack_props["init_flag"]).get("pattern") == r"^--packs [a-z0-9-]+$"

    skill_props = _as_dict(_as_dict(defs["skillItem"])["properties"])
    assert _as_dict(skill_props["track_id"]).get("enum") == [
        "workflow-specs",
        "security-ai",
        "data-databricks",
        "web-apis",
        "cloud-iac",
        "quality-releases",
    ]
    assert _as_dict(skill_props["regime"]).get("enum") == [
        "core",
        "profile",
        "constellation",
        "standalone",
        "meta",
    ]


def test_schema_validator_accepts_valid_minimal_payload() -> None:
    schema = _load_contract_schema()
    payload = _make_valid_payload()

    errors = public_catalog.validate_against_schema(payload, schema)

    assert errors == []


def test_schema_validator_unique_items_distinguishes_bool_from_int() -> None:
    schema: dict[str, object] = {"type": "array", "uniqueItems": True}

    assert public_catalog.validate_against_schema([True, 1, False, 0], schema) == []
    assert public_catalog.validate_against_schema([True, True], schema) != []
    assert public_catalog.validate_against_schema([1, 1], schema) != []
    assert public_catalog.validate_against_schema([1, 1.0], schema) != []


def _mutate_root_extra(p: dict[str, object]) -> None:
    p["unexpected"] = "nope"


def _mutate_project_extra(p: dict[str, object]) -> None:
    _as_dict(p["project"])["extra"] = "nope"


def _mutate_install_extra(p: dict[str, object]) -> None:
    _as_dict(_as_dict(p["project"])["install"])["extra"] = "nope"


def _mutate_pack_extra(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["packs"])[0])["extra"] = "nope"


def _mutate_skill_extra(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["extra"] = "nope"


def _mutate_schema_version(p: dict[str, object]) -> None:
    p["schema_version"] = "2.0"


def _make_locale_mutator(value: str) -> Callable[[dict[str, object]], None]:
    def _mutate(p: dict[str, object]) -> None:
        p["locale"] = value

    return _mutate


def _mutate_runtime_deps_bool_true(p: dict[str, object]) -> None:
    _as_dict(_as_dict(p["project"])["install"])["runtime_dependencies"] = True


def _mutate_counts_gates_bool_false(p: dict[str, object]) -> None:
    _as_dict(p["counts"])["gates"] = False


def _mutate_tier_level_bool_true(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["core"])["tiers"])[0])["level"] = True


def _mutate_duplicate_tags(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["tags"] = ["dup", "dup"]


def _mutate_duplicate_highlights(p: dict[str, object]) -> None:
    pack = _as_dict(_as_list(_as_dict(p["playbook"])["packs"])[0])
    _as_dict(pack["activates"])["highlights"] = ["Same", "Same"]


def _make_uri_mutator(value: str) -> Callable[[dict[str, object]], None]:
    def _mutate(p: dict[str, object]) -> None:
        _as_dict(p["project"])["repository_url"] = value

    return _mutate


def _make_base_field_length_mutator(field: str, length: int) -> Callable[[dict[str, object]], None]:
    def _mutate(p: dict[str, object]) -> None:
        _as_dict(_as_list(_as_dict(p["core"])["gates"])[0])[field] = "a" * length

    return _mutate


def _mutate_highlight_too_long(p: dict[str, object]) -> None:
    pack = _as_dict(_as_list(_as_dict(p["playbook"])["packs"])[0])
    _as_dict(pack["activates"])["highlights"] = ["h" * 61]


def _mutate_tag_too_long(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["tags"] = ["t" * 33]


def _mutate_track_id_enum(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["track_id"] = "invalid-track"


def _mutate_category_enum(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["packs"])[0])["category"] = "contrib"


def _mutate_regime_enum(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["regime"] = "experimental"


def _mutate_init_flag(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["packs"])[0])["init_flag"] = "--pack python"


def _mutate_tags_empty(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["tags"] = []


def _mutate_tags_overflow(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["tags"] = [f"t{i}" for i in range(7)]


def _mutate_bool_tag_mixed(p: dict[str, object]) -> None:
    _as_dict(_as_list(_as_dict(p["playbook"])["skills"])[0])["tags"] = [True, 1]


@pytest.mark.parametrize(
    ("case_id", "mutator", "expected_fragment"),
    [
        ("root-extra", _mutate_root_extra, "unexpected"),
        ("project-extra", _mutate_project_extra, "$.project"),
        ("install-extra", _mutate_install_extra, "$.project.install"),
        ("pack-extra", _mutate_pack_extra, "$.playbook.packs[0]"),
        ("skill-extra", _mutate_skill_extra, "$.playbook.skills[0]"),
        ("schema-version", _mutate_schema_version, "$.schema_version"),
        ("locale-trailing-newline", _make_locale_mutator("pt-BR\n"), "$.locale"),
        ("locale-lowercase-region", _make_locale_mutator("pt-br"), "$.locale"),
        ("locale-underscore", _make_locale_mutator("pt_BR"), "$.locale"),
        ("locale-short", _make_locale_mutator("p"), "$.locale"),
        ("runtime-deps-bool", _mutate_runtime_deps_bool_true, "runtime_dependencies"),
        ("counts-gates-bool", _mutate_counts_gates_bool_false, "$.counts.gates"),
        ("tier-level-bool", _mutate_tier_level_bool_true, "$.core.tiers[0].level"),
        ("tags-duplicate", _mutate_duplicate_tags, "unique"),
        ("highlights-duplicate", _mutate_duplicate_highlights, "unique"),
        ("uri-javascript", _make_uri_mutator("java" + "script:alert(1)"), "repository_url"),
        ("uri-data", _make_uri_mutator("data:text/plain,hi"), "repository_url"),
        ("uri-file", _make_uri_mutator("file:///etc/passwd"), "repository_url"),
        ("uri-http", _make_uri_mutator("http://example.com"), "repository_url"),
        ("name-too-long", _make_base_field_length_mutator("name", 81), "$.core.gates[0].name"),
        (
            "summary-too-long",
            _make_base_field_length_mutator("summary", 161),
            "$.core.gates[0].summary",
        ),
        (
            "problem-solved-too-long",
            _make_base_field_length_mutator("problem_solved", 221),
            "$.core.gates[0].problem_solved",
        ),
        (
            "when-to-use-too-long",
            _make_base_field_length_mutator("when_to_use", 221),
            "$.core.gates[0].when_to_use",
        ),
        ("highlight-too-long", _mutate_highlight_too_long, "highlights[0]"),
        ("tag-too-long", _mutate_tag_too_long, "tags[0]"),
        ("track-id-enum", _mutate_track_id_enum, "track_id"),
        ("category-enum", _mutate_category_enum, "category"),
        ("regime-enum", _mutate_regime_enum, "regime"),
        ("init-flag-pattern", _mutate_init_flag, "init_flag"),
        ("tags-empty", _mutate_tags_empty, "tags"),
        ("tags-overflow", _mutate_tags_overflow, "tags"),
        ("tags-non-string", _mutate_bool_tag_mixed, "tags"),
    ],
)
def test_schema_validator_rejects_invalid_payloads(
    case_id: str,
    mutator: Callable[[dict[str, object]], None],
    expected_fragment: str,
) -> None:
    schema = _load_contract_schema()
    payload = copy.deepcopy(_make_valid_payload())
    mutator(payload)

    errors = public_catalog.validate_against_schema(payload, schema)

    assert errors, f"expected validation error for {case_id}"
    assert any(expected_fragment in err for err in errors), (
        f"case {case_id}: expected {expected_fragment!r} in {errors!r}"
    )


@pytest.mark.parametrize(
    "external_ref",
    [
        "https://example.com/evil.json",
        "../evil.json",
        "#/definitions/other",
    ],
)
def test_schema_validator_rejects_external_refs(external_ref: str) -> None:
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"x": {"$ref": external_ref}},
    }

    errors = public_catalog.validate_against_schema({"x": 1}, schema)

    assert errors
    assert any("$ref" in err for err in errors)


def test_load_schema_rejects_symlink(tmp_path: Path) -> None:
    real_schema = tmp_path / "real.schema.json"
    real_schema.write_text(json.dumps({"type": "object"}), encoding="utf-8")
    link_schema = tmp_path / "link.schema.json"
    link_schema.symlink_to(real_schema)

    with pytest.raises(ValueError, match="symlink"):
        public_catalog.load_schema(link_schema)
