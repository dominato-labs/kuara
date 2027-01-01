"""Offline tests for the v1 public catalog JSON Schema and stdlib validator."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import shutil
import stat
import sys
import tomllib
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


EXPECTED_TRACK_ORDER = [
    "workflow-specs",
    "security-ai",
    "data-databricks",
    "web-apis",
    "cloud-iac",
    "quality-releases",
]
EXPECTED_CATEGORY_ORDER = {"stack": 0, "domain": 1, "ci": 2}
EXCLUDED_CONTRIB_PACKS = {"azure-cloud", "bi-pbip", "databricks"}
SIDECAR_LINE_RE = re.compile(r"^[0-9a-f]{64}  contracts/[A-Za-z0-9._-]+\n$")


def _copy_repo_inputs(dst: Path) -> None:
    """Copy minimal canonical inputs from REPO_ROOT into dst for fast offline tests."""
    for rel in ("pyproject.toml", "harness/core.toml", "harness/catalog.toml"):
        src_file = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, target)

    schema_dst = dst / "contracts" / "catalog.v1.schema.json"
    schema_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCHEMA_PATH, schema_dst)

    editorial_src = REPO_ROOT / "tools" / "public_catalog_editorial.pt-BR.toml"
    if editorial_src.is_file():
        editorial_dst = dst / "tools" / "public_catalog_editorial.pt-BR.toml"
        editorial_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(editorial_src, editorial_dst)

    for pack_toml in sorted((REPO_ROOT / "harness" / "packs").glob("*/pack.toml")):
        rel_pack = pack_toml.relative_to(REPO_ROOT)
        target = dst / rel_pack
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pack_toml, target)

    for rule_md in sorted((REPO_ROOT / "plugin" / "rules").glob("*.md")):
        target = dst / rule_md.relative_to(REPO_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# stub\n", encoding="utf-8")

    for agent_md in sorted((REPO_ROOT / "plugin" / "agents").glob("*.md")):
        target = dst / agent_md.relative_to(REPO_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# stub\n", encoding="utf-8")

    for skill_md in sorted((REPO_ROOT / "plugin" / "skills").glob("*/SKILL.md")):
        target = dst / skill_md.relative_to(REPO_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# stub\n", encoding="utf-8")


def _load_contract_hashes_module() -> Callable[[Path], list[str]]:
    script = (
        REPO_ROOT / "harness" / "packs" / "api-contracts" / "scripts" / "check_contract_hashes.py"
    )
    spec = importlib.util.spec_from_file_location("check_contract_hashes_public_catalog", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_contract_hashes_public_catalog"] = mod
    spec.loader.exec_module(mod)
    check_paths_fn = getattr(mod, "check_paths", None)
    assert callable(check_paths_fn)
    return cast(Callable[[Path], list[str]], check_paths_fn)


def test_generator_is_stdlib_deterministic_and_idempotent(tmp_path: Path) -> None:
    _copy_repo_inputs(tmp_path)

    written_first = public_catalog.write_catalog(tmp_path, locale="pt-BR")
    assert set(written_first) == {
        "contracts/catalog.pt-BR.json",
        "contracts/catalog.v1.schema.sha256",
        "contracts/catalog.pt-BR.sha256",
    }

    catalog_path = tmp_path / "contracts" / "catalog.pt-BR.json"
    schema_sc = tmp_path / "contracts" / "catalog.v1.schema.sha256"
    catalog_sc = tmp_path / "contracts" / "catalog.pt-BR.sha256"

    first_catalog_bytes = catalog_path.read_bytes()
    first_schema_sc_bytes = schema_sc.read_bytes()
    first_catalog_sc_bytes = catalog_sc.read_bytes()

    assert not first_catalog_bytes.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in first_catalog_bytes
    assert first_catalog_bytes.endswith(b"\n")
    assert stat.S_IMODE(catalog_path.stat().st_mode) == 0o644
    assert stat.S_IMODE(schema_sc.stat().st_mode) == 0o644
    assert stat.S_IMODE(catalog_sc.stat().st_mode) == 0o644

    decoded = first_catalog_bytes.decode("utf-8")
    for forbidden in ("generated_at", "timestamp", "updated_at", "/data/", "/Users/", "/home/"):
        assert forbidden not in decoded

    public_catalog.write_catalog(tmp_path, locale="pt-BR")

    assert catalog_path.read_bytes() == first_catalog_bytes
    assert schema_sc.read_bytes() == first_schema_sc_bytes
    assert catalog_sc.read_bytes() == first_catalog_sc_bytes


def test_derives_version_counts_and_excludes_contrib_packs(tmp_path: Path) -> None:
    payload = public_catalog.build_catalog(REPO_ROOT, locale="pt-BR")
    project = _as_dict(payload["project"])
    install = _as_dict(project["install"])
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pyproject_project = cast(dict[str, object], pyproject["project"])

    assert project["version"] == pyproject_project["version"]
    assert project["providers"] == ["Antigravity", "Claude Code", "OpenAI Codex"]
    assert install["runtime_dependencies"] == 0

    counts = _as_dict(payload["counts"])
    assert counts == {
        "gates": 6,
        "guards": 10,
        "rules": 5,
        "subagents": 5,
        "tiers": 3,
        "packs": 10,
        "tracks": 6,
        "skills": 55,
    }

    playbook = _as_dict(payload["playbook"])
    packs = [_as_dict(item) for item in _as_list(playbook["packs"])]
    pack_ids = {str(p["id"]) for p in packs}
    assert pack_ids.isdisjoint(EXCLUDED_CONTRIB_PACKS)

    skills = {_as_dict(item)["id"]: _as_dict(item) for item in _as_list(playbook["skills"])}
    assert _as_list(skills["explainer-video"]["tags"]) == [
        "video",
        "explainer",
        "editorial",
        "motion-graphics",
        "svg",
        "ffmpeg",
    ]
    assert _as_list(skills["ai-first-pipelines"]["tags"]) == [
        "ai-first",
        "databricks",
        "ai-query",
        "batch-inference",
        "finops",
        "data-pipelines",
    ]
    assert _as_list(skills["azure-terraform-waf"]["tags"]) == [
        "azure",
        "waf",
        "caf",
        "terraform",
        "avm",
        "key-vault",
    ]

    _copy_repo_inputs(tmp_path)
    cat_path = tmp_path / "harness" / "catalog.toml"
    cat_text = cat_path.read_text(encoding="utf-8")
    target_block = 'tags = ["workflow", "tier-1", "planning"]'
    assert target_block in cat_text
    cat_path.write_text(
        cat_text.replace(
            target_block,
            'tags = ["alpha", "beta", "alpha", "gamma", "delta", "epsilon", "zeta", "eta"]',
        ),
        encoding="utf-8",
    )
    pyproject_path = tmp_path / "pyproject.toml"
    pyproject_text = pyproject_path.read_text(encoding="utf-8")
    pyproject_path.write_text(
        pyproject_text.replace(
            f'version = "{pyproject_project["version"]}"',
            'version = "1.2.3"',
            1,
        ),
        encoding="utf-8",
    )

    mutated_payload = public_catalog.build_catalog(tmp_path, locale="pt-BR")
    assert _as_dict(mutated_payload["project"])["version"] == "1.2.3"
    mutated_skills = {
        _as_dict(item)["id"]: _as_dict(item)
        for item in _as_list(_as_dict(mutated_payload["playbook"])["skills"])
    }
    assert _as_list(mutated_skills["spec-fast-track"]["tags"]) == [
        "alpha",
        "beta",
        "gamma",
        "delta",
        "epsilon",
        "zeta",
    ]


def test_canonical_ordering_of_tiers_tracks_and_arrays() -> None:
    payload = public_catalog.build_catalog(REPO_ROOT, locale="pt-BR")
    core = _as_dict(payload["core"])
    playbook = _as_dict(payload["playbook"])
    core_toml = tomllib.loads((REPO_ROOT / "harness" / "core.toml").read_text(encoding="utf-8"))
    controls = cast(dict[str, object], core_toml["controls"])

    gate_ids = [_as_dict(item)["id"] for item in _as_list(core["gates"])]
    assert gate_ids == cast(list[object], controls["required_gates"])

    guard_ids = [_as_dict(item)["id"] for item in _as_list(core["guards"])]
    assert guard_ids == cast(list[object], controls["required_guards"])

    rule_ids = [str(_as_dict(item)["id"]) for item in _as_list(core["rules"])]
    assert rule_ids == sorted(rule_ids)

    subagent_ids = [str(_as_dict(item)["id"]) for item in _as_list(core["subagents"])]
    assert subagent_ids == sorted(subagent_ids)

    tier_levels = [_as_dict(item)["level"] for item in _as_list(core["tiers"])]
    assert tier_levels == [0, 1, 2]

    track_ids = [str(_as_dict(item)["id"]) for item in _as_list(playbook["tracks"])]
    assert track_ids == EXPECTED_TRACK_ORDER

    skill_ids = [str(_as_dict(item)["id"]) for item in _as_list(playbook["skills"])]
    assert skill_ids == sorted(skill_ids)

    packs = [_as_dict(item) for item in _as_list(playbook["packs"])]
    pack_sort_keys = [(EXPECTED_CATEGORY_ORDER[str(p["category"])], str(p["id"])) for p in packs]
    assert pack_sort_keys == sorted(pack_sort_keys)


def test_sidecars_lf_sha256_and_contract_hashes_compat() -> None:
    schema_sc = REPO_ROOT / "contracts" / "catalog.v1.schema.sha256"
    catalog_sc = REPO_ROOT / "contracts" / "catalog.pt-BR.sha256"
    catalog_json = REPO_ROOT / "contracts" / "catalog.pt-BR.json"

    for sc_path, target_path in ((schema_sc, SCHEMA_PATH), (catalog_sc, catalog_json)):
        raw = sc_path.read_bytes()
        assert b"\r" not in raw
        text = raw.decode("utf-8")
        assert SIDECAR_LINE_RE.fullmatch(text), f"unexpected sidecar format: {text!r}"
        expected_digest, expected_rel = text.rstrip("\n").split("  ", 1)
        assert expected_rel == f"contracts/{target_path.name}"
        normalized = target_path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        actual_digest = hashlib.sha256(normalized).hexdigest()
        assert actual_digest == expected_digest

    check_paths = _load_contract_hashes_module()
    assert check_paths(REPO_ROOT) == []


def test_check_catalog_detects_drift_and_tampered_sidecars(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert public_catalog.main(["--check", "--root", str(REPO_ROOT)]) == 0
    assert public_catalog.main(["--check", "--root", str(REPO_ROOT), "--json"]) == 0
    json_out = capsys.readouterr().out
    parsed_out = _as_dict(json.loads(json_out.strip().splitlines()[-1]))
    assert parsed_out.get("ok") is True

    assert public_catalog.main([]) == 2
    assert public_catalog.main(["--check", "--write", "--root", str(REPO_ROOT)]) == 2

    # (a) Drifted catalog.pt-BR.json
    repo_a = tmp_path / "drift"
    _copy_repo_inputs(repo_a)
    public_catalog.write_catalog(repo_a, locale="pt-BR")
    cat_a = repo_a / "contracts" / "catalog.pt-BR.json"
    cat_a.write_text(
        cat_a.read_text(encoding="utf-8").replace('"0.19.0"', '"0.9.9"', 1),
        encoding="utf-8",
    )
    assert public_catalog.main(["--check", "--root", str(repo_a)]) == 1

    # (b) Missing editorial entry for new canonical skill
    repo_b1 = tmp_path / "missing_editorial"
    _copy_repo_inputs(repo_b1)
    public_catalog.write_catalog(repo_b1, locale="pt-BR")
    new_skill = repo_b1 / "plugin" / "skills" / "brand-new-skill" / "SKILL.md"
    new_skill.parent.mkdir(parents=True, exist_ok=True)
    new_skill.write_text("# stub\n", encoding="utf-8")
    assert public_catalog.main(["--check", "--root", str(repo_b1)]) == 1

    # (b2) Orphan editorial entry
    repo_b2 = tmp_path / "orphan_editorial"
    _copy_repo_inputs(repo_b2)
    editorial_b2 = repo_b2 / "tools" / "public_catalog_editorial.pt-BR.toml"
    editorial_b2.write_text(
        editorial_b2.read_text(encoding="utf-8")
        + "\n[skills.orphan-skill]\n"
        + 'name = "Orphan"\n'
        + 'track_id = "workflow-specs"\n'
        + 'summary = "Orphan entry for validation test."\n'
        + 'problem_solved = "Ensures orphan editorial entries fail closed."\n'
        + 'when_to_use = "Never used."\n',
        encoding="utf-8",
    )
    assert public_catalog.main(["--check", "--root", str(repo_b2)]) == 1

    # (c) Missing and tampered sidecar
    repo_c = tmp_path / "sidecar"
    _copy_repo_inputs(repo_c)
    public_catalog.write_catalog(repo_c, locale="pt-BR")
    sc_c = repo_c / "contracts" / "catalog.pt-BR.sha256"
    orig_sc = sc_c.read_text(encoding="utf-8")
    sc_c.unlink()
    assert public_catalog.main(["--check", "--root", str(repo_c)]) == 1
    sc_c.write_text("0" * 64 + "  contracts/catalog.pt-BR.json\n", encoding="utf-8")
    assert public_catalog.main(["--check", "--root", str(repo_c)]) == 1
    sc_c.write_text(orig_sc, encoding="utf-8")
    assert public_catalog.main(["--check", "--root", str(repo_c)]) == 0

    # (d) Symlink inside contracts/ and symlinked contracts/ directory
    repo_d = tmp_path / "symlink"
    _copy_repo_inputs(repo_d)
    public_catalog.write_catalog(repo_d, locale="pt-BR")
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    cat_d = repo_d / "contracts" / "catalog.pt-BR.json"
    cat_d.unlink()
    cat_d.symlink_to(outside)
    assert public_catalog.main(["--check", "--root", str(repo_d)]) == 2

    repo_d2 = tmp_path / "symlink_dir"
    _copy_repo_inputs(repo_d2)
    outside_dir = tmp_path / "outside_contracts"
    outside_dir.mkdir()
    shutil.rmtree(repo_d2 / "contracts")
    (repo_d2 / "contracts").symlink_to(outside_dir)
    assert public_catalog.main(["--check", "--root", str(repo_d2)]) == 2

    # (e) Invalid --locale (including trailing newline)
    for bad_locale in ("pt-BR\n", "pt_BR", "../etc", "en-us"):
        exit_code = public_catalog.main(
            ["--check", "--root", str(REPO_ROOT), "--locale", bad_locale]
        )
        assert exit_code == 2


def test_check_catalog_rejects_inconsistent_counts_and_uri_userinfo(tmp_path: Path) -> None:
    repo = tmp_path / "inconsistent_counts"
    _copy_repo_inputs(repo)
    public_catalog.write_catalog(repo, locale="pt-BR")

    cat_path = repo / "contracts" / "catalog.pt-BR.json"
    parsed = cast(dict[str, object], json.loads(cat_path.read_text(encoding="utf-8")))
    counts = cast(dict[str, object], parsed["counts"])
    counts["gates"] = 99
    cat_path.write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    errors = public_catalog.check_catalog(repo, locale="pt-BR")
    assert any("$.counts.gates" in err for err in errors)
    assert public_catalog.main(["--check", "--root", str(repo)]) == 1

    # Also verify HTTPS URI rejects embedded userinfo
    schema = public_catalog.load_schema(SCHEMA_PATH)
    payload = public_catalog.build_catalog(repo, locale="pt-BR")
    cast(dict[str, object], payload["project"])["repository_url"] = (
        "https://user@github.com/dominato-labs/kuara"
    )
    uri_errors = public_catalog.validate_against_schema(payload, schema)
    assert any("$.project.repository_url" in err for err in uri_errors)
