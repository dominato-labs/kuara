"""Deterministic unit and integration tests for shared shell tokenizing (`_shell_tokens.py`)."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

import config
import pytest

import kuara.cli

REPO_ROOT = config.REPO_ROOT
SHELL_TOKENS_PATH = REPO_ROOT / "scripts" / "harness" / "_shell_tokens.py"
GUARDS_PATH = REPO_ROOT / "scripts" / "harness" / "guards.py"
TF_GUARD_PATH = REPO_ROOT / "harness" / "packs" / "terraform" / "scripts" / "terraform_guard.py"
GH_LINT_PATH = REPO_ROOT / "harness" / "packs" / "github" / "scripts" / "check_github_workflows.py"


class _TerraformGuardModule(Protocol):
    def main(self, argv: list[str] | None = None, *, stdin: str | None = None) -> int: ...


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_split_tokenize_extract_and_unwrap() -> None:
    import _shell_tokens

    seg_plain = _shell_tokens.Segment("echo hi", False)
    seg_cond = _shell_tokens.Segment("wc -l", True, conditional=True)
    assert seg_plain.text == "echo hi"
    assert seg_plain.piped_in is False
    assert seg_plain.conditional is False
    assert seg_cond.piped_in is True
    assert seg_cond.conditional is True

    segments = _shell_tokens.split_top_level(
        "echo 'a; b' && ls -la | wc -l; sleep 1 &\nrm -rf /tmp/x"
    )
    assert [(s.text, s.piped_in, s.conditional) for s in segments] == [
        ("echo 'a; b'", False, False),
        ("ls -la", False, True),
        ("wc -l", True, False),
        ("sleep 1", False, False),
        ("rm -rf /tmp/x", False, False),
    ]

    assert _shell_tokens.tokenize("echo 'hello world' x>out.txt") == [
        "echo",
        "hello world",
        "x",
        ">out.txt",
    ]
    assert _shell_tokens.tokenize_words("echo \"hello world\" 'foo' bare") == [
        ("echo", False),
        ("hello world", True),
        ("foo", True),
        ("bare", False),
    ]

    args, redirs = _shell_tokens.extract_redirections(
        ["cat", "a.txt", ">out.txt", "2>", "err.txt", "2>&1"]
    )
    assert args == ["cat", "a.txt"]
    assert redirs == ["out.txt", "err.txt"]

    assert _shell_tokens.extract_subshells("echo $(cat .env) `id` '$(rm -rf /)'") == [
        "cat .env",
        "id",
    ]
    assert _shell_tokens.strip_outer_quotes("'abc'") == "abc"
    assert _shell_tokens.strip_outer_quotes('"xyz"') == "xyz"
    assert _shell_tokens.strip_outer_quotes("plain") == "plain"

    assert _shell_tokens.unwrap_wrapper(["sudo", "-u", "root", "rm", "-rf", "/"]) == [
        "rm",
        "-rf",
        "/",
    ]
    assert _shell_tokens.unwrap_wrapper(["env", "FOO=1", "git", "status"]) == [
        "git",
        "status",
    ]
    assert _shell_tokens.unwrap_wrapper(["bash", "-lc", "terraform apply"]) == [
        "terraform",
        "apply",
    ]
    assert _shell_tokens.unwrap_wrapper(["git", "status"]) == ["git", "status"]

    assert _shell_tokens.keyword_body(["then", "git", "push"]) == ["git", "push"]
    assert _shell_tokens.keyword_body(["!", "git", "commit"]) == ["git", "commit"]
    assert _shell_tokens.keyword_body(["git", "status"]) == []

    assert _shell_tokens.command_verb(["FOO=1", "/usr/bin/git", "status"]) == "git"
    assert _shell_tokens.command_verb(["FOO=1"]) == ""

    assert _shell_tokens.split_shell_lines("echo a \\\n  b\npwd\n") == [
        "echo a    b",
        "pwd",
    ]


@pytest.mark.parametrize(
    "sample",
    [
        'echo "unterminated',
        "cat 'a' 'unclosed",
        "echo $(echo $(date))",
        "echo $(unclosed subshell",
        "echo `unclosed backtick",
        "if true; then echo 'broken && $(cat",
    ],
)
def test_unbalanced_quotes_and_nested_subshells_never_raise(sample: str) -> None:
    import _shell_tokens

    assert isinstance(_shell_tokens.split_top_level(sample), list)
    assert isinstance(_shell_tokens.tokenize(sample), list)
    assert isinstance(_shell_tokens.tokenize_words(sample), list)
    assert isinstance(_shell_tokens.extract_subshells(sample), list)
    assert isinstance(_shell_tokens.split_shell_lines(sample), list)


def test_consumers_reuse_shared_module_without_duplicates() -> None:
    guards_src = GUARDS_PATH.read_text(encoding="utf-8")
    tf_src = TF_GUARD_PATH.read_text(encoding="utf-8")
    gh_src = GH_LINT_PATH.read_text(encoding="utf-8")

    assert "_shell_tokens" in guards_src
    assert "_shell_tokens" in tf_src
    assert "_shell_tokens" in gh_src

    guards_tree = ast.parse(guards_src)
    guards_funcs = {
        node.name: node for node in ast.walk(guards_tree) if isinstance(node, ast.FunctionDef)
    }
    for fn_name in (
        "_split_top_level",
        "_tokenize",
        "_extract_redirections",
        "_inline_subshells",
        "_strip_outer_quotes",
        "_unwrap_wrapper",
        "_keyword_body",
        "_command_verb",
    ):
        fn_node = guards_funcs.get(fn_name)
        if fn_node is not None:
            loop_nodes = [
                n for n in ast.walk(fn_node) if isinstance(n, (ast.While, ast.For, ast.AsyncFor))
            ]
            assert loop_nodes == [], f"guards.py::{fn_name} should delegate without local loops"
            assert "_shell_tokens" in ast.unparse(fn_node)

    forbidden_local_defs = {
        "_split_top_level",
        "_tokenize_shell_words",
        "_inline_subshells",
        "_split_shell_segments",
        "_extract_command_substitutions",
        "_tokenize_shell",
        "_split_pipelines",
        "_extract_subshells",
    }
    for path, src in ((TF_GUARD_PATH, tf_src), (GH_LINT_PATH, gh_src)):
        tree = ast.parse(src)
        defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        overlap = defined & forbidden_local_defs
        assert not overlap, f"{path} redefines duplicated shell parser helpers: {sorted(overlap)}"
        assert "_load_shell_tokens" in defined, f"{path} must define _load_shell_tokens"


@pytest.mark.parametrize(
    ("script_name", "script_path", "rel_parts"),
    [
        (
            "terraform_guard",
            TF_GUARD_PATH,
            ("packs", "terraform", "scripts", "terraform_guard.py"),
        ),
        (
            "check_github_workflows",
            GH_LINT_PATH,
            ("packs", "github", "scripts", "check_github_workflows.py"),
        ),
    ],
)
def test_pack_scripts_resolve_shell_tokens_in_all_four_contexts(
    script_name: str,
    script_path: Path,
    rel_parts: tuple[str, ...],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tmp_path = tmp_path.resolve()
    mod = _load_module(script_name, script_path)
    load_shell_tokens = cast(Callable[[Path | None], ModuleType], vars(mod)["_load_shell_tokens"])
    shell_tokens_text = SHELL_TOKENS_PATH.read_text(encoding="utf-8")

    def _raise_no_kit(pkg_dir: Path | None = None) -> Path:
        del pkg_dir
        raise FileNotFoundError("no kit")

    # (a) Source checkout context
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)
    resolved_source = load_shell_tokens(script_path)
    assert Path(str(resolved_source.__file__)).resolve() == SHELL_TOKENS_PATH.resolve()

    # (b) Vendored consumer context (.harness/runtime/_shell_tokens.py)
    vendored_root = tmp_path / "vendored"
    vendored_script = vendored_root / ".harness" / Path(*rel_parts)
    vendored_script.parent.mkdir(parents=True)
    vendored_script.write_text("# stub", encoding="utf-8")
    vendored_runtime = vendored_root / ".harness" / "runtime"
    vendored_runtime.mkdir(parents=True)
    vendored_tokens = vendored_runtime / "_shell_tokens.py"
    vendored_tokens.write_text(shell_tokens_text, encoding="utf-8")

    clean_sys_path = [
        p for p in sys.path if Path(p).resolve() != (REPO_ROOT / "scripts" / "harness").resolve()
    ]
    monkeypatch.setattr(sys, "path", clean_sys_path)
    monkeypatch.setattr(kuara.cli, "resolve_source_root", _raise_no_kit)
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)
    resolved_vendored = load_shell_tokens(vendored_script)
    assert Path(str(resolved_vendored.__file__)).resolve() == vendored_tokens.resolve()

    # (c) Thin-Repo consumer context (no .harness/runtime/, uses resolve_source_root)
    thin_root = tmp_path / "thin"
    thin_script = thin_root / ".harness" / Path(*rel_parts)
    thin_script.parent.mkdir(parents=True)
    thin_script.write_text("# stub", encoding="utf-8")
    fake_kit = tmp_path / "fake_kit"
    kit_tokens = fake_kit / "scripts" / "harness" / "_shell_tokens.py"
    kit_tokens.parent.mkdir(parents=True)
    kit_tokens.write_text(shell_tokens_text, encoding="utf-8")

    def _fake_kit_root(pkg_dir: Path | None = None) -> Path:
        del pkg_dir
        return fake_kit

    monkeypatch.setattr(kuara.cli, "resolve_source_root", _fake_kit_root)
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)
    resolved_thin = load_shell_tokens(thin_script)
    assert Path(str(resolved_thin.__file__)).resolve() == kit_tokens.resolve()

    # (d) Standalone / spec_from_file_location context (sys.path fallback + failure when absent)
    standalone_script = tmp_path / "standalone" / script_path.name
    standalone_script.parent.mkdir(parents=True)
    standalone_script.write_text("# stub", encoding="utf-8")
    monkeypatch.setattr(kuara.cli, "resolve_source_root", _raise_no_kit)
    monkeypatch.setattr(sys, "path", [str(REPO_ROOT / "scripts" / "harness"), *clean_sys_path])
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)
    resolved_standalone = load_shell_tokens(standalone_script)
    assert Path(str(resolved_standalone.__file__)).resolve() == SHELL_TOKENS_PATH.resolve()

    # Reject symlink escaping authorized root
    escape_root = tmp_path / "escape_repo"
    escape_script = escape_root / ".harness" / Path(*rel_parts)
    escape_script.parent.mkdir(parents=True)
    escape_script.write_text("# stub", encoding="utf-8")
    escape_runtime = escape_root / ".harness" / "runtime"
    escape_runtime.mkdir(parents=True)
    outside_tokens = tmp_path / "outside" / "_shell_tokens.py"
    outside_tokens.parent.mkdir(parents=True)
    outside_tokens.write_text(shell_tokens_text, encoding="utf-8")
    symlink_candidate = escape_runtime / "_shell_tokens.py"
    try:
        symlink_candidate.symlink_to(outside_tokens)
    except (OSError, NotImplementedError):
        symlink_candidate.write_text(shell_tokens_text, encoding="utf-8")
        orig_is_symlink = Path.is_symlink

        def fake_is_symlink(self: Path) -> bool:
            if self == symlink_candidate:
                return True
            return orig_is_symlink(self)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    monkeypatch.setattr(sys, "path", clean_sys_path)
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)
    with pytest.raises(RuntimeError):
        load_shell_tokens(escape_script)


def test_terraform_guard_fails_closed_when_shell_tokens_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    guard = cast(_TerraformGuardModule, _load_module("terraform_guard", TF_GUARD_PATH))
    monkeypatch.delitem(sys.modules, "_shell_tokens", raising=False)

    def _boom(script_path: Path | None = None) -> ModuleType:
        del script_path
        raise RuntimeError("Could not locate authorized _shell_tokens module")

    monkeypatch.setattr(guard, "_load_shell_tokens", _boom)
    payload = json.dumps(
        {
            "toolCall": {"name": "run_command", "args": {"CommandLine": "terraform plan"}},
            "conversationId": "conv-fail-closed",
        }
    )
    rc = guard.main([], stdin=payload)
    assert rc == 0
    out = capsys.readouterr().out.strip()
    data = cast(dict[str, object], json.loads(out))
    assert data["decision"] == "deny"
