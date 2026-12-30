"""Tests for the deterministic SHA-256 tamper baseline sensor (scripts/harness/check_tamper.py)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import cast

import check_controls
import check_tamper
import config
import hook
import pytest
from config_fixtures import write_core
from payload import Event


def _seed_harness(root: Path, core_text: str | None = None) -> None:
    (root / ".agents").mkdir(parents=True, exist_ok=True)
    (root / ".agents" / "hooks.json").write_text('{"PreToolUse": []}\n', encoding="utf-8")
    write_core(
        root,
        core_text if core_text is not None else "[controls]\nrequired_gates = []\n",
    )
    (root / "scripts" / "harness").mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "harness" / "guards.py").write_text("ALL = ()\n", encoding="utf-8")


def test_digest_bytes_normalizes_crlf_and_lf() -> None:
    assert check_tamper.digest_bytes(b"line1\r\nline2\r") == check_tamper.digest_bytes(
        b"line1\nline2\n"
    )


def test_write_and_verify_roundtrip(tmp_path: Path) -> None:
    _seed_harness(tmp_path)

    target, count = check_tamper.write_baseline(tmp_path)

    assert target == tmp_path / "harness" / "baseline.json"
    assert count == 3
    assert check_tamper.verify(tmp_path) == []
    assert check_tamper.notice(tmp_path) is None


def test_verify_detects_missing_baseline(tmp_path: Path) -> None:
    _seed_harness(tmp_path)

    findings = check_tamper.verify(tmp_path)

    assert len(findings) == 1
    assert "missing tamper baseline" in findings[0]


@pytest.mark.parametrize(
    "relative",
    [".agents/hooks.json", "harness/core.toml", "scripts/harness/guards.py"],
)
def test_verify_detects_modified_protected_files(tmp_path: Path, relative: str) -> None:
    _seed_harness(tmp_path)
    check_tamper.write_baseline(tmp_path)

    (tmp_path / relative).write_text("# tampered\n", encoding="utf-8")

    findings = check_tamper.verify(tmp_path)
    assert findings == [f"modified protected harness file: {relative}"]


def test_verify_detects_deleted_and_added_files(tmp_path: Path) -> None:
    _seed_harness(tmp_path)
    check_tamper.write_baseline(tmp_path)

    (tmp_path / "harness" / "core.toml").unlink()
    (tmp_path / "scripts" / "harness" / "rogue.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "scripts" / "harness" / "hook").mkdir()
    (tmp_path / "scripts" / "harness" / "hook" / "__init__.py").write_text(
        "x = 1\n", encoding="utf-8"
    )

    findings = check_tamper.verify(tmp_path)
    assert "missing protected harness file: harness/core.toml" in findings
    assert "unexpected harness file added: scripts/harness/rogue.py" in findings
    assert "unexpected harness file added: scripts/harness/hook/__init__.py" in findings


@pytest.mark.parametrize(
    "raw_baseline",
    [
        "{broken",
        json.dumps({"version": 99, "files": {"harness/core.toml": "a" * 64}}),
        json.dumps({"version": 2, "files": {"../escape.py": "a" * 64}}),
        json.dumps({"version": 2, "files": {"scripts/harness/../escape.py": "a" * 64}}),
        json.dumps({"version": 2, "files": {"harness/core.toml": "not-a-sha"}}),
    ],
)
def test_verify_rejects_corrupt_baseline(tmp_path: Path, raw_baseline: str) -> None:
    _seed_harness(tmp_path)
    (tmp_path / "harness" / "baseline.json").write_text(raw_baseline, encoding="utf-8")

    findings = check_tamper.verify(tmp_path)
    assert len(findings) == 1
    assert "invalid tamper baseline" in findings[0]


def test_cli_update_and_check_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_harness(tmp_path)

    assert check_tamper.main(["--update"], root=tmp_path) == 0
    assert "TAMPER BASELINE UPDATED" in capsys.readouterr().out

    assert check_tamper.main([], root=tmp_path) == 0
    assert "TAMPER CHECK PASSED (3 file(s) verified)" in capsys.readouterr().out

    (tmp_path / "scripts" / "harness" / "guards.py").write_text(
        "ALL = ('tampered',)\n", encoding="utf-8"
    )
    assert check_tamper.main([], root=tmp_path) == 1
    assert "TAMPER CHECK FAILED:" in capsys.readouterr().out


def test_session_start_stop_and_controls_react_to_tampering(tmp_path: Path) -> None:
    core_text = (
        '[controls]\nrequired_gates = ["secrets"]\nrequired_guards = ["secret_in_write"]\n\n'
        '[[gates]]\nname = "secrets"\ncommand = ["python", "-V"]\n'
        'hint = "Fix secret."\ngroup = "core"\nfast = true\n'
    )
    _seed_harness(tmp_path, core_text=core_text)
    project_cfg = tmp_path / "harness.toml"
    project_cfg.write_text('[project]\nname = "demo"\n', encoding="utf-8")
    check_tamper.write_baseline(tmp_path)

    # Clean repository passes tamper checks; tampering surfaces in SessionStart, Stop & controls.
    assert hook.default_config_notice(config_path=project_cfg) is None
    assert hook.default_tamper_notice(tmp_path) is None

    # Invalid JSON is tampering in every dialect (req. 2.7); third-party edits are not (req. 2.4).
    (tmp_path / ".agents" / "hooks.json").write_text("# tampered\n", encoding="utf-8")

    start_notice = hook.default_config_notice(config_path=project_cfg)
    assert start_notice is not None and ".agents/hooks.json" in start_notice

    stop_event = Event(agent="antigravity", event="stop", kind="other", session_id="tamper-1")
    stop_resp = hook.handle_stop(
        stop_event,
        lambda: (True, "ALL GATES PASSED"),
        tmp_path,
        tamper_fn=lambda: check_tamper.notice(tmp_path),
    )
    decision = json.loads(stop_resp.stdout)
    assert decision["decision"] == "stop"
    assert "tamper baseline" in decision["reason"]
    assert "tamper baseline" in stop_resp.stderr

    assert check_controls.main([], root=tmp_path, config_path=project_cfg) == 1

    # Deleting harness/baseline.json inside a repo with .agents/hooks.json must fail too.
    (tmp_path / "harness" / "baseline.json").unlink()
    assert check_controls.main([], root=tmp_path, config_path=project_cfg) == 1
    assert hook.default_tamper_notice(tmp_path) is not None


def _seed_dotdir_harness(root: Path, core_text: str | None = None) -> None:
    (root / ".agents").mkdir(parents=True, exist_ok=True)
    (root / ".agents" / "hooks.json").write_text('{"PreToolUse": []}\n', encoding="utf-8")
    dotdir = root / ".harness"
    dotdir.mkdir(parents=True, exist_ok=True)
    (dotdir / "core.toml").write_text(
        core_text if core_text is not None else "[controls]\nrequired_gates = []\n",
        encoding="utf-8",
    )
    (dotdir / "runtime").mkdir(parents=True, exist_ok=True)
    (dotdir / "runtime" / "guards.py").write_text("ALL = ()\n", encoding="utf-8")


def test_layout_paths_and_should_enforce_in_repo_for_both_layouts(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    source = tmp_path / "source"
    _seed_harness(source)
    dotdir = tmp_path / "dotdir"
    _seed_dotdir_harness(dotdir)
    baseline_only = tmp_path / "baseline_only"
    (baseline_only / ".harness").mkdir(parents=True)
    (baseline_only / ".harness" / "baseline.json").write_text("{}", encoding="utf-8")

    assert check_tamper.layout_paths(empty) == (
        "harness/baseline.json",
        "harness/core.toml",
        "scripts/harness",
    )
    assert check_tamper.should_enforce_in_repo(empty) is False
    assert check_tamper.layout_paths(source) == (
        "harness/baseline.json",
        "harness/core.toml",
        "scripts/harness",
    )
    assert check_tamper.should_enforce_in_repo(source) is True
    assert check_tamper.layout_paths(dotdir) == (
        ".harness/baseline.json",
        ".harness/core.toml",
        ".harness/runtime",
    )
    assert check_tamper.should_enforce_in_repo(dotdir) is True
    assert check_tamper.should_enforce_in_repo(baseline_only) is True


def test_check_tamper_dotdir_baseline_roundtrip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_dotdir_harness(tmp_path)

    target, count = check_tamper.write_baseline(tmp_path)

    assert target == tmp_path / ".harness" / "baseline.json"
    assert count == 3
    assert not (tmp_path / "harness" / "baseline.json").exists()
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["version"] == 2
    assert set(written["files"]) == {
        ".agents/hooks.json",
        ".harness/core.toml",
        ".harness/runtime/guards.py",
    }
    blobs = check_tamper.collect_blobs(tmp_path)
    assert json.loads(check_tamper.render_baseline(blobs)) == written
    assert check_tamper.verify(tmp_path) == []
    assert check_tamper.notice(tmp_path) is None
    assert check_tamper.main([], root=tmp_path) == 0
    assert "TAMPER CHECK PASSED (3 file(s) verified)" in capsys.readouterr().out


def test_dotdir_verify_detects_modifications_deletions_additions_and_crlf(tmp_path: Path) -> None:
    _seed_dotdir_harness(tmp_path)
    check_tamper.write_baseline(tmp_path)

    # CRLF checkout normalization keeps tamper green.
    (tmp_path / ".harness" / "core.toml").write_bytes(b"[controls]\r\nrequired_gates = []\r\n")
    (tmp_path / ".harness" / "runtime" / "guards.py").write_bytes(b"ALL = ()\r\n")
    assert check_tamper.verify(tmp_path) == []

    # Modification under .harness/runtime/ is detected and notice cites dotdir paths.
    (tmp_path / ".harness" / "runtime" / "guards.py").write_text("# tampered\n", encoding="utf-8")
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .harness/runtime/guards.py"
    ]
    msg = check_tamper.notice(tmp_path)
    assert msg is not None
    assert ".harness/baseline.json" in msg
    assert ".harness/runtime/check_tamper.py" in msg

    # Deletion and unexpected additions under .harness/runtime/ are detected.
    (tmp_path / ".harness" / "core.toml").unlink()
    (tmp_path / ".harness" / "runtime" / "rogue.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".harness" / "runtime" / "sub").mkdir()
    (tmp_path / ".harness" / "runtime" / "sub" / "__init__.py").write_text(
        "x = 1\n", encoding="utf-8"
    )
    findings = check_tamper.verify(tmp_path)
    assert "missing protected harness file: .harness/core.toml" in findings
    assert "unexpected harness file added: .harness/runtime/rogue.py" in findings
    assert "unexpected harness file added: .harness/runtime/sub/__init__.py" in findings


def test_dotdir_baseline_rejects_legacy_entries_and_preserves_source_baseline(
    tmp_path: Path,
) -> None:
    _seed_dotdir_harness(tmp_path)
    (tmp_path / ".harness" / "baseline.json").write_text(
        json.dumps({"version": 2, "files": {"scripts/harness/guards.py": "a" * 64}}),
        encoding="utf-8",
    )

    findings = check_tamper.verify(tmp_path)
    assert len(findings) == 1
    assert "invalid tamper baseline" in findings[0]

    source_root = Path(__file__).resolve().parents[2]
    assert check_tamper.layout_paths(source_root) == (
        "harness/baseline.json",
        "harness/core.toml",
        "scripts/harness",
    )
    assert (source_root / "harness" / "baseline.json").is_file()
    assert not (source_root / ".harness").exists()


REPO_ROOT = Path(__file__).resolve().parents[2]
HOOKS_TEMPLATE = REPO_ROOT / "harness" / "templates" / "hooks.antigravity.json"
HOOKS_TAMPER = "modified protected harness file: .agents/hooks.json"
OTHER_KIT_COMMAND = "python ../scripts/harness/cli.py hook post --agent antigravity"
THIRD_PARTY_GROUP: dict[str, object] = {
    "Stop": [{"type": "command", "command": "python ../x.py", "timeout": 5}]
}
PACK_GROUP: dict[str, object] = {
    "PreToolUse": [
        {
            "matcher": "",
            "hooks": [{"type": "command", "command": "python ../pack.py", "timeout": 30}],
        }
    ]
}
VERSION_1_MESSAGE = (
    "invalid tamper baseline (`harness/baseline.json`: version 1 predates kit-entry digests; "
    "ask the human to run `python scripts/harness/cli.py init --force` or "
    "`check_tamper.py --update`)"
)

Doc = dict[str, object]


def _canonical(value: object) -> bytes:
    """Serialização canônica (glossary of specs/kit-adoption-compat/requirements.md)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def _template_doc() -> Doc:
    return cast(Doc, json.loads(HOOKS_TEMPLATE.read_text(encoding="utf-8")))


def _adopter_doc() -> Doc:
    """Every kit group of the template plus one third-party group."""
    doc = _template_doc()
    doc["meu-grupo"] = json.loads(json.dumps(THIRD_PARTY_GROUP))
    return doc


def _dump(doc: Doc) -> bytes:
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _seed_adopter(root: Path) -> Path:
    _seed_harness(root)
    hooks = root / check_tamper.HOOKS_REL
    hooks.write_bytes(_dump(_adopter_doc()))
    return hooks


def _guards_matcher_group(doc: Doc) -> dict[str, object]:
    return cast(dict[str, list[dict[str, object]]], doc["harness-guards"])["PreToolUse"][0]


def _guards_handler(doc: Doc) -> dict[str, object]:
    return cast(list[dict[str, object]], _guards_matcher_group(doc)["hooks"])[0]


def _reversed_keys(value: object) -> object:
    """Same JSON value with every object's key order reversed (list order is kept)."""
    if isinstance(value, dict):
        items = list(cast(dict[str, object], value).items())
        return {key: _reversed_keys(item) for key, item in reversed(items)}
    if isinstance(value, list):
        return [_reversed_keys(item) for item in cast(list[object], value)]
    return value


def _add_third_party_group(doc: Doc) -> bytes:
    doc["outro-grupo"] = {"Stop": [{"type": "command", "command": "python ../y.py"}]}
    return _dump(doc)


def _change_third_party_group(doc: Doc) -> bytes:
    cast(dict[str, list[dict[str, object]]], doc["meu-grupo"])["Stop"][0]["timeout"] = 99
    return _dump(doc)


def _remove_third_party_group(doc: Doc) -> bytes:
    del doc["meu-grupo"]
    return _dump(doc)


def _add_unknown_top_level_key(doc: Doc) -> bytes:
    doc["x-meta"] = {"owner": "time-dados", "notes": ["a", "b"]}
    return _dump(doc)


def _reorder_keys(doc: Doc) -> bytes:
    return _dump(cast(Doc, _reversed_keys(doc)))


def _reformat_whitespace(doc: Doc) -> bytes:
    return (
        json.dumps(doc, indent="\t", separators=(", ", " : ")).replace("\n", "\r\n").encode("utf-8")
    )


def _change_kit_command(doc: Doc) -> bytes:
    _guards_handler(doc)["command"] = OTHER_KIT_COMMAND
    return _dump(doc)


def _change_kit_timeout(doc: Doc) -> bytes:
    _guards_handler(doc)["timeout"] = 1
    return _dump(doc)


def _change_kit_matcher(doc: Doc) -> bytes:
    _guards_matcher_group(doc)["matcher"] = "Bash"
    return _dump(doc)


def test_hooks_digest_is_canonical_kit_entries() -> None:
    doc = _adopter_doc()
    doc["pack-python"] = PACK_GROUP
    data = _dump(doc)
    kit_items: list[object] = [{"group": name, "value": doc[name]} for name in _template_doc()]
    kit_items.append({"group": "pack-python", "value": PACK_GROUP})
    expected = hashlib.sha256(_canonical(sorted(kit_items, key=_canonical))).hexdigest()
    core = b"[controls]\r\nrequired_gates = []\r\n"

    assert check_tamper.hooks_digest(data) == expected
    assert check_tamper.digest_for(check_tamper.HOOKS_REL, data) == expected
    assert check_tamper.digest_for("harness/core.toml", core) == check_tamper.digest_bytes(core)


def test_update_writes_same_digest_as_init(tmp_path: Path) -> None:
    data = _seed_adopter(tmp_path).read_bytes()
    rendered = json.loads(check_tamper.render_baseline({check_tamper.HOOKS_REL: data}))

    target, _ = check_tamper.write_baseline(tmp_path)

    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["files"][check_tamper.HOOKS_REL] == rendered["files"][check_tamper.HOOKS_REL]
    assert written["files"][check_tamper.HOOKS_REL] == check_tamper.hooks_digest(data)


@pytest.mark.parametrize(
    "mutate",
    [
        _add_third_party_group,
        _change_third_party_group,
        _remove_third_party_group,
        _add_unknown_top_level_key,
        _reorder_keys,
        _reformat_whitespace,
    ],
    ids=[
        "add-third-party-group",
        "change-third-party-group",
        "remove-third-party-group",
        "unknown-top-level-key",
        "reorder-keys",
        "indentation-and-line-breaks",
    ],
)
def test_third_party_changes_keep_tamper_green(
    tmp_path: Path, mutate: Callable[[Doc], bytes]
) -> None:
    hooks = _seed_adopter(tmp_path)
    check_tamper.write_baseline(tmp_path)

    hooks.write_bytes(mutate(_adopter_doc()))

    assert check_tamper.verify(tmp_path) == []


@pytest.mark.parametrize(
    "mutate",
    [_change_kit_command, _change_kit_timeout, _change_kit_matcher],
    ids=["command", "timeout", "matcher"],
)
def test_kit_entry_change_is_tamper(tmp_path: Path, mutate: Callable[[Doc], bytes]) -> None:
    hooks = _seed_adopter(tmp_path)
    check_tamper.write_baseline(tmp_path)

    hooks.write_bytes(mutate(_adopter_doc()))

    assert check_tamper.verify(tmp_path) == [HOOKS_TAMPER]


def test_kit_entry_removal_is_tamper(tmp_path: Path) -> None:
    hooks = _seed_adopter(tmp_path)
    check_tamper.write_baseline(tmp_path)
    doc = _adopter_doc()
    del doc["harness-stop"]

    hooks.write_bytes(_dump(doc))

    assert check_tamper.verify(tmp_path) == [HOOKS_TAMPER]


@pytest.mark.parametrize(
    "raw_hooks",
    [b'{"harness-guards": {\n', b"[]\n"],
    ids=["invalid-json", "top-level-list"],
)
def test_invalid_hooks_file_is_tamper(tmp_path: Path, raw_hooks: bytes) -> None:
    hooks = _seed_adopter(tmp_path)
    check_tamper.write_baseline(tmp_path)

    hooks.write_bytes(raw_hooks)

    assert check_tamper.verify(tmp_path) == [HOOKS_TAMPER]


def test_duplicate_top_level_key_in_hooks_file_is_tamper(tmp_path: Path) -> None:
    """`json.loads` keeps the last value: an emptied kit group before the kit copy is tamper."""
    hooks = _seed_adopter(tmp_path)
    check_tamper.write_baseline(tmp_path)

    hooks.write_bytes(b'{\n  "harness-guards": {},' + _dump(_adopter_doc())[1:])

    assert check_tamper.verify(tmp_path) == [HOOKS_TAMPER]


def test_version_1_baseline_reports_upgrade_message(tmp_path: Path) -> None:
    _seed_adopter(tmp_path)
    (tmp_path / "harness" / "baseline.json").write_text(
        json.dumps({"version": 1, "files": {"harness/core.toml": "a" * 64}}), encoding="utf-8"
    )

    findings = check_tamper.verify(tmp_path)

    assert findings == [VERSION_1_MESSAGE]


def test_update_fails_on_invalid_hooks_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hooks = _seed_adopter(tmp_path)
    hooks.write_bytes(b'{"harness-guards": {\n')

    exit_code = check_tamper.main(["--update"], root=tmp_path)

    assert exit_code == 1
    assert "TAMPER BASELINE UPDATE FAILED: .agents/hooks.json" in capsys.readouterr().out


def test_new_module_is_monitored() -> None:
    assert check_tamper.is_monitored_path("scripts/harness/dialect.py")
    assert "scripts/harness/dialect.py" in check_tamper.collect_blobs(REPO_ROOT)


CLAUDE_SETTINGS_TEMPLATE = REPO_ROOT / "harness" / "templates" / "settings.claude.json"


def _claude_template_doc() -> Doc:
    return cast(Doc, json.loads(CLAUDE_SETTINGS_TEMPLATE.read_text(encoding="utf-8")))


def _claude_dotdir_doc() -> Doc:
    import dialect

    adapter = dialect.get_dialect("claude")
    return adapter.rewrite_doc_for_layout(_claude_template_doc(), dialect.config.DOTDIR_LAYOUT)


def _seed_claude_dotdir(root: Path, *, with_antigravity: bool = False) -> None:
    import dialect

    dotdir = root / ".harness"
    dotdir.mkdir(parents=True, exist_ok=True)
    (dotdir / "core.toml").write_text("[controls]\nrequired_gates = []\n", encoding="utf-8")
    (dotdir / "runtime").mkdir(parents=True, exist_ok=True)
    (dotdir / "runtime" / "guards.py").write_text("ALL = ()\n", encoding="utf-8")

    claude_settings = root / ".claude" / "settings.json"
    claude_settings.parent.mkdir(parents=True, exist_ok=True)
    claude_doc = _claude_dotdir_doc()
    claude_doc["permissions"] = {"allow": ["Read"]}
    claude_doc["hooks"] = {
        **cast(dict[str, object], claude_doc["hooks"]),
        "Notification": [
            {"hooks": [{"type": "command", "command": "python tools/notify.py", "timeout": 5}]}
        ],
    }
    claude_settings.write_bytes(_dump(claude_doc))

    if with_antigravity:
        ag_adapter = dialect.get_dialect("antigravity")
        ag_doc = ag_adapter.rewrite_doc_for_layout(_template_doc(), dialect.config.DOTDIR_LAYOUT)
        ag_hooks = root / ".agents" / "hooks.json"
        ag_hooks.parent.mkdir(parents=True, exist_ok=True)
        ag_hooks.write_bytes(_dump(ag_doc))


def test_claude_hooks_digest_and_monitoring(tmp_path: Path) -> None:
    assert check_tamper.is_monitored_path(".claude/settings.json")
    assert check_tamper.is_monitored_path(".agents/hooks.json")

    _seed_claude_dotdir(tmp_path)
    assert check_tamper.should_enforce_in_repo(tmp_path) is True
    data = (tmp_path / ".claude" / "settings.json").read_bytes()
    digest = check_tamper.hooks_digest_for(".claude/settings.json", data)
    assert digest is not None and len(digest) == 64
    assert check_tamper.digest_for(".claude/settings.json", data) == digest

    target, count = check_tamper.write_baseline(tmp_path)
    assert target == tmp_path / ".harness" / "baseline.json"
    assert count == 3
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["version"] == 2
    assert set(written["files"]) == {
        ".claude/settings.json",
        ".harness/core.toml",
        ".harness/runtime/guards.py",
    }
    assert written["files"][".claude/settings.json"] == digest
    assert check_tamper.verify(tmp_path) == []

    # Third-party edits and formatting keep Claude baseline green
    mutated = _claude_dotdir_doc()
    mutated["permissions"] = {"allow": ["Read", "Bash"]}
    mutated["hooks"] = {
        **cast(dict[str, object], mutated["hooks"]),
        "Notification": [
            {"hooks": [{"type": "command", "command": "python tools/other.py", "timeout": 10}]}
        ],
    }
    (tmp_path / ".claude" / "settings.json").write_bytes(
        json.dumps(mutated, indent=4, sort_keys=True).encode("utf-8")
    )
    assert check_tamper.verify(tmp_path) == []

    # Kit entry tampering is detected
    tampered = _claude_dotdir_doc()
    pre_groups = cast(
        list[dict[str, object]], cast(dict[str, object], tampered["hooks"])["PreToolUse"]
    )
    cast(list[dict[str, object]], pre_groups[0]["hooks"])[0]["timeout"] = 1
    (tmp_path / ".claude" / "settings.json").write_bytes(_dump(tampered))
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .claude/settings.json"
    ]


def test_claude_invalid_and_duplicate_keys_are_tamper(tmp_path: Path) -> None:
    _seed_claude_dotdir(tmp_path)
    check_tamper.write_baseline(tmp_path)

    (tmp_path / ".claude" / "settings.json").write_bytes(b'{"hooks": {')
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .claude/settings.json"
    ]

    valid = json.dumps(_claude_dotdir_doc(), indent=2)
    dup = '{\n  "hooks": {},' + valid[1:]
    (tmp_path / ".claude" / "settings.json").write_text(dup, encoding="utf-8")
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .claude/settings.json"
    ]


def test_mixed_providers_baseline_verifies_both_hooks(tmp_path: Path) -> None:
    _seed_claude_dotdir(tmp_path, with_antigravity=True)

    target, count = check_tamper.write_baseline(tmp_path)
    assert target == tmp_path / ".harness" / "baseline.json"
    assert count == 4
    written = json.loads(target.read_text(encoding="utf-8"))
    assert set(written["files"]) == {
        ".agents/hooks.json",
        ".claude/settings.json",
        ".harness/core.toml",
        ".harness/runtime/guards.py",
    }
    assert check_tamper.verify(tmp_path) == []

    # Mutate only Claude settings
    (tmp_path / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .claude/settings.json"
    ]

    # Mutate Antigravity hooks too
    (tmp_path / ".agents" / "hooks.json").write_text("{}\n", encoding="utf-8")
    assert check_tamper.verify(tmp_path) == [
        "modified protected harness file: .agents/hooks.json",
        "modified protected harness file: .claude/settings.json",
    ]


@pytest.mark.parametrize("agent", ["claude", "all"])
def test_init_generated_consumer_passes_check_tamper(tmp_path: Path, agent: str) -> None:
    import init

    target = tmp_path / f"consumer-{agent}"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", agent, "--profile", "1"]) == 0
    assert check_tamper.verify(target) == []
    assert check_tamper.main([], root=target) == 0


def test_tamper_thin_repo_verifies_hooks_without_runtime_scripts(tmp_path: Path) -> None:
    thin = tmp_path / "thin_repo"
    (thin / ".harness").mkdir(parents=True)
    (thin / ".harness" / "config.toml").write_text(
        '[project]\nname = "thin"\nproviders = ["antigravity", "claude"]\n',
        encoding="utf-8",
    )
    ag_doc: Doc = {
        "harness-guards": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "kuara hook pre --agent antigravity",
                            "timeout": 30,
                        }
                    ],
                }
            ]
        }
    }
    (thin / ".agents").mkdir(parents=True)
    (thin / ".agents" / "hooks.json").write_bytes(_dump(ag_doc))
    cl_doc: Doc = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "kuara hook pre --agent claude",
                            "timeout": 30,
                        }
                    ],
                }
            ]
        }
    }
    (thin / ".claude").mkdir(parents=True)
    (thin / ".claude" / "settings.json").write_bytes(_dump(cl_doc))

    target_baseline, count = check_tamper.write_baseline(thin)
    assert target_baseline == thin / ".harness" / "baseline.json"
    assert count == 2
    baseline_data = json.loads(target_baseline.read_text(encoding="utf-8"))
    assert set(baseline_data["files"]) == {".agents/hooks.json", ".claude/settings.json"}
    assert check_tamper.verify(thin) == []
    assert check_tamper.main([], root=thin) == 0

    # Tampering kit hook in either provider is detected
    ag_tampered = json.loads(json.dumps(ag_doc))
    ag_tampered["harness-guards"]["PreToolUse"][0]["hooks"][0]["timeout"] = 1
    (thin / ".agents" / "hooks.json").write_bytes(_dump(ag_tampered))
    assert check_tamper.verify(thin) == ["modified protected harness file: .agents/hooks.json"]
    (thin / ".agents" / "hooks.json").write_bytes(_dump(ag_doc))

    cl_tampered = json.loads(json.dumps(cl_doc))
    cl_tampered["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 1
    (thin / ".claude" / "settings.json").write_bytes(_dump(cl_tampered))
    assert check_tamper.verify(thin) == ["modified protected harness file: .claude/settings.json"]
    (thin / ".claude" / "settings.json").write_bytes(_dump(cl_doc))

    # Optional .harness/core.toml when present on disk is included in Thin-Repo baseline
    (thin / ".harness" / "core.toml").write_text(
        "[controls]\nrequired_gates = []\n", encoding="utf-8"
    )
    assert check_tamper.verify(thin) == ["unexpected harness file added: .harness/core.toml"]
    _, count_with_core = check_tamper.write_baseline(thin)
    assert count_with_core == 3
    assert check_tamper.verify(thin) == []
    (thin / ".harness" / "core.toml").unlink()
    check_tamper.write_baseline(thin)

    # Unexpected runtime script injection is detected
    (thin / ".harness" / "runtime").mkdir()
    (thin / ".harness" / "runtime" / "rogue.py").write_text("x = 1\n", encoding="utf-8")
    assert check_tamper.verify(thin) == ["unexpected harness file added: .harness/runtime/rogue.py"]

    # SOURCE_LAYOUT still requires *.py and core.toml
    src_incomplete = tmp_path / "src_incomplete"
    (src_incomplete / ".agents").mkdir(parents=True)
    (src_incomplete / ".agents" / "hooks.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"cannot generate baseline without"):
        check_tamper.write_baseline(src_incomplete)


def test_source_layout_monitors_src_kuara_cli(tmp_path: Path) -> None:
    assert check_tamper.is_monitored_path("src/kuara/cli.py", layout=config.SOURCE_LAYOUT) is True
    assert check_tamper.is_monitored_path("src/kuara/cli.py", layout=config.DOTDIR_LAYOUT) is False

    # Minimal SOURCE_LAYOUT fixture without src/kuara/cli.py does not break.
    minimal = tmp_path / "minimal"
    _seed_harness(minimal)
    blobs_minimal = check_tamper.collect_blobs(minimal, layout=config.SOURCE_LAYOUT)
    assert "src/kuara/cli.py" not in blobs_minimal
    _, count_minimal = check_tamper.write_baseline(minimal, layout=config.SOURCE_LAYOUT)
    assert count_minimal == 3
    assert check_tamper.verify(minimal) == []

    # SOURCE_LAYOUT with src/kuara/cli.py monitors it in collect_blobs, write_baseline, and verify.
    with_cli = tmp_path / "with_cli"
    _seed_harness(with_cli)
    (with_cli / "src" / "kuara").mkdir(parents=True)
    (with_cli / "src" / "kuara" / "cli.py").write_text(
        "def main() -> int:\n    return 0\n", encoding="utf-8"
    )
    blobs_with_cli = check_tamper.collect_blobs(with_cli, layout=config.SOURCE_LAYOUT)
    assert "src/kuara/cli.py" in blobs_with_cli
    target_cli, count_cli = check_tamper.write_baseline(with_cli, layout=config.SOURCE_LAYOUT)
    assert target_cli == with_cli / "harness" / "baseline.json"
    assert count_cli == 4
    assert check_tamper.verify(with_cli) == []

    (with_cli / "src" / "kuara" / "cli.py").write_text("# tampered\n", encoding="utf-8")
    assert check_tamper.verify(with_cli) == ["modified protected harness file: src/kuara/cli.py"]

    # DOTDIR_LAYOUT ignores src/kuara/cli.py even if present on disk.
    dotdir = tmp_path / "dotdir"
    _seed_dotdir_harness(dotdir)
    (dotdir / "src" / "kuara").mkdir(parents=True)
    (dotdir / "src" / "kuara" / "cli.py").write_text("x = 1\n", encoding="utf-8")
    blobs_dotdir = check_tamper.collect_blobs(dotdir, layout=config.DOTDIR_LAYOUT)
    assert "src/kuara/cli.py" not in blobs_dotdir


def test_canonical_baseline_monitors_kuara_cli_and_verifies_clean(
    capsys: pytest.CaptureFixture[str],
) -> None:
    baseline_path = REPO_ROOT / "harness" / "baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert baseline["version"] == 2
    files = baseline["files"]
    assert "src/kuara/cli.py" in files
    assert files["src/kuara/cli.py"] == check_tamper.digest_bytes(
        (REPO_ROOT / "src" / "kuara" / "cli.py").read_bytes()
    )
    assert check_tamper.verify(REPO_ROOT) == []
    assert check_tamper.main([], root=REPO_ROOT) == 0
    assert "TAMPER CHECK PASSED" in capsys.readouterr().out
