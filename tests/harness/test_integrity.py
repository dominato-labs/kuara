"""Tests for transactional recovery of hook-critical harness modules (cli.py + guards.py)."""

import importlib.util
import json
import os
import re
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import cli
import config
import guards
import hook
import pytest
from payload import Event


def critical_file(root: Path, name: str = "guards.py") -> Path:
    target = root / "scripts" / "harness" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    return target


def import_failure(path: Path) -> BaseException:
    """Import `path` as a throwaway module and return the import-time exception it raises."""
    spec = importlib.util.spec_from_file_location(f"broken_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # the import failure is the test input
        return exc
    raise AssertionError(f"{path} imported without error")


def no_import() -> None:
    return None


def test_recover_restores_preimage_after_name_error(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert recovered
    assert "guards.py" in message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not list(state.glob("integrity-*.json"))


def test_recover_restores_preimage_after_regex_error(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("import re\nBROKEN = re.compile('[')\n", encoding="utf-8")
    error = import_failure(target)

    recovered, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert recovered
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_recover_restores_within_the_30_second_window(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")

    recovered, _ = cli.recover_integrity_snapshot(
        import_failure(target), root, state, now=100.0 + cli.SNAPSHOT_TTL, import_fn=no_import
    )

    assert cli.SNAPSHOT_TTL == 30.0
    assert recovered
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_recover_rejects_expired_snapshot(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = cli.recover_integrity_snapshot(
        error, root, state, now=100.0 + cli.SNAPSHOT_TTL + 1, import_fn=no_import
    )

    assert not recovered
    assert "recent" in message
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"


def test_recover_rejects_tampered_snapshot(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    journal = next(state.glob("integrity-*.json"))
    data = json.loads(journal.read_text(encoding="utf-8"))
    data["files"][0]["data"] = "dGFtcGVyZWQ="
    journal.write_text(json.dumps(data), encoding="utf-8")
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert not recovered
    assert "valid" in message
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"


def test_recover_ignores_failure_from_another_file(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    other = critical_file(root, "config.py")
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    other.write_text("OTHER_MISSING_NAME\n", encoding="utf-8")
    error = import_failure(other)

    recovered, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert not recovered
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"


def test_recover_rejects_path_traversal_in_journal(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    journal = next(state.glob("integrity-*.json"))
    data = json.loads(journal.read_text(encoding="utf-8"))
    data["files"][0]["path"] = "../guards.py"
    journal.write_text(json.dumps(data), encoding="utf-8")
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert not recovered
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"
    assert not (root / "scripts" / "guards.py").exists()


def test_recover_rejects_ambiguous_session_journals(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session-a", root, state, now=100.0)
    cli.prepare_integrity_snapshot((str(target),), "session-b", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert not recovered
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"


def test_recover_rejects_valid_and_corrupt_concurrent_journals(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session-a", root, state, now=100.0)
    cli.prepare_integrity_snapshot((str(target),), "session-b", root, state, now=100.0)
    corrupt = [path for path in state.glob("integrity-*.json") if "session-b" in path.name][0]
    corrupt.write_text("{broken", encoding="utf-8")
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert not recovered
    assert target.read_text(encoding="utf-8") == "MISSING_NAME\n"


def test_recover_ignores_corrupt_or_expired_journal_from_other_repo(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    other_repo = tmp_path / "other-repo"
    target = critical_file(root)
    other_target = critical_file(other_repo)
    cli.prepare_integrity_snapshot(
        (str(other_target),), "other-corrupt", other_repo, state, now=100.0
    )
    cli.prepare_integrity_snapshot(
        (str(other_target),), "other-expired", other_repo, state, now=10.0
    )
    corrupt = [path for path in state.glob("integrity-*.json") if "other-corrupt" in path.name][0]
    corrupt.write_text("{broken", encoding="utf-8")
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert recovered, message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_recover_ignores_and_prunes_expired_journal_from_other_session(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session-old", root, state, now=10.0)
    cli.prepare_integrity_snapshot((str(target),), "session-new", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert recovered, message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not list(state.glob("integrity-*.json"))


def test_recover_disambiguates_when_session_id_matches_uniquely(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session-a", root, state, now=100.0)
    cli.prepare_integrity_snapshot((str(target),), "session-b", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    ambiguous_ok, _ = cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )
    assert not ambiguous_ok

    recover_with_session = cast(Callable[..., tuple[bool, str]], cli.recover_integrity_snapshot)
    recovered, message = recover_with_session(
        error, root, state, now=101.0, import_fn=no_import, session_id="session-a"
    )

    assert recovered, message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_recover_reports_a_restore_that_still_cannot_import(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")

    def still_broken() -> None:
        raise ImportError("hook still broken")

    recovered, message = cli.recover_integrity_snapshot(
        import_failure(target), root, state, now=101.0, import_fn=still_broken
    )

    assert not recovered
    assert "still cannot import" in message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_integrity_guard_blocks_invalid_full_write(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    event = Event(
        "antigravity",
        "pre",
        "write_to_file",
        "write",
        (str(target),),
        "def broken(:\n",
        session_id="s",
    )

    reason = guards.harness_integrity(event, root=root, state_dir=state, now=100.0)

    assert reason is not None
    assert "syntax" in reason.lower()
    assert not list(state.glob("integrity-*.json"))


def test_integrity_guard_snapshots_incremental_edit(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root)
    event = Event(
        "antigravity",
        "pre",
        "replace_file_content",
        "write",
        (str(target),),
        "VALUE = 2",
        session_id="s",
    )

    reason = guards.harness_integrity(event, root=root, state_dir=state, now=100.0)

    assert reason is None
    assert len(list(state.glob("integrity-*.json"))) == 1


def test_integrity_guard_snapshots_valid_full_write(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root, "hook.py")
    event = Event(
        "antigravity",
        "pre",
        "write_to_file",
        "write",
        (str(target),),
        "VALUE = 2\n",
        session_id="s",
    )

    reason = guards.harness_integrity(event, root=root, state_dir=state, now=100.0)

    assert reason is None
    assert len(list(state.glob("integrity-*.json"))) == 1


def test_integrity_guard_ignores_unprotected_files(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    other = root / "src" / "app.py"
    other.parent.mkdir(parents=True)
    other.write_text("VALUE = 1\n", encoding="utf-8")
    event = Event("antigravity", "pre", "write_to_file", "write", (str(other),), "def broken(:\n")

    assert guards.harness_integrity(event, root=root, state_dir=state, now=100.0) is None
    assert not state.exists()


def test_integrity_guard_blocks_every_incremental_cli_write(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root, "cli.py")
    event = Event(
        "antigravity",
        "pre",
        "multi_replace_file_content",
        "write",
        (str(target),),
        "VALUE = 2",
        session_id="s",
    )

    reason = guards.harness_integrity(event, root=root, state_dir=state, now=100.0)

    assert reason is not None
    assert "human" in reason


def test_integrity_guard_blocks_full_cli_write(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    target = critical_file(root, "cli.py")
    event = Event(
        "antigravity",
        "pre",
        "write_to_file",
        "write",
        (str(target),),
        "VALUE = 2\n",
        session_id="s",
    )

    reason = guards.harness_integrity(event, root=root, state_dir=state, now=100.0)

    assert reason is not None
    assert "human" in reason
    assert not list(state.glob("integrity-*.json"))


def test_integrity_guard_blocks_dot_relative_shell_write_from_harness_cwd(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    critical_file(root, "cli.py")
    event = Event(
        "antigravity",
        "pre",
        "run_command",
        "shell",
        command=r"mv .\cli.py cli.py.bak",
        cwd=str(root / "scripts" / "harness"),
    )

    reason = guards.harness_integrity(event, root=root)

    assert reason is not None
    assert "human" in reason


def test_protected_modules_cover_the_dispatcher_without_sync_adapters() -> None:
    required = {
        "scripts/harness/cli.py",
        "scripts/harness/hook.py",
        "scripts/harness/guards.py",
        "scripts/harness/payload.py",
        "scripts/harness/config.py",
        "scripts/harness/check_secrets.py",
        "scripts/harness/check_untrusted.py",
        "scripts/harness/check_structure.py",
        "scripts/harness/check_controls.py",
        "scripts/harness/verify.py",
    }

    assert required <= set(cli.PROTECTED_MODULES)
    assert "scripts/harness/sync_adapters.py" not in cli.PROTECTED_MODULES


def test_import_failure_helper_exercises_regex_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken_regex.py"
    broken.write_text("import re\nre.compile('[')\n", encoding="utf-8")

    assert isinstance(import_failure(broken), re.error)


def test_dotdir_cli_recovers_preimage_after_name_error(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    runtime_dir = root / ".harness" / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    cli_copy = runtime_dir / "cli.py"
    cli_copy.write_bytes(Path(cli.__file__).resolve().read_bytes())
    target = runtime_dir / "guards.py"
    target.write_text("VALUE = 1\n", encoding="utf-8")

    spec = importlib.util.spec_from_file_location("dotdir_cli_integrity_test", cli_copy)
    assert spec is not None and spec.loader is not None
    dotdir_cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dotdir_cli)

    dotdir_cli.prepare_integrity_snapshot((str(target),), "session", root, state, now=100.0)
    target.write_text("MISSING_NAME\n", encoding="utf-8")
    error = import_failure(target)

    recovered, message = dotdir_cli.recover_integrity_snapshot(
        error, root, state, now=101.0, import_fn=no_import
    )

    assert recovered, message
    assert dotdir_cli.RUNTIME_REL == ".harness/runtime"
    assert "guards.py" in message
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not list(state.glob("integrity-*.json"))


def _fake_stat(mode: int, uid: int) -> os.stat_result:
    return os.stat_result((mode, 0, 0, 1, uid, uid, 0, 0, 0, 0))


def test_sec07_cli_and_hook_state_dir_converge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.STATE_DIR == hook.STATE_DIR

    with monkeypatch.context() as m:
        m.setattr(os, "name", "posix")
        m.setattr(os, "getuid", lambda: 1000, raising=False)
        posix_cli = cli.default_state_dir()
        posix_hook = hook.default_state_dir()
        assert posix_cli == posix_hook
        assert posix_cli.name == "kuara-1000"

    with monkeypatch.context() as m:
        m.setattr(os, "name", "nt")
        m.delattr(os, "getuid", raising=False)
        win_cli = cli.default_state_dir()
        win_hook = hook.default_state_dir()
        assert win_cli == win_hook
        assert win_cli.name == "kuara"

    root = tmp_path / "repo"
    target = critical_file(root)
    error = RuntimeError("boom")
    default_state_str = str(cli.STATE_DIR)
    real_lstat = os.lstat
    real_lexists = os.path.lexists

    tampered_cases = (
        ("symlink", stat.S_IFLNK | 0o700, 1000, "symlink"),
        ("wrong-uid", stat.S_IFDIR | 0o700, 2000, "UID mismatch"),
        ("mode-0755", stat.S_IFDIR | 0o755, 1000, "insecure permissions"),
    )
    for label, st_mode, st_uid, expected_fragment in tampered_cases:
        bad_dir = tmp_path / f"bad-{label}"
        bad_dir.mkdir(mode=0o700)
        bad_dir_str = str(bad_dir)

        def fake_lstat(
            path: str | os.PathLike[str],
            *_args: object,
            _bad: str = bad_dir_str,
            _default: str = default_state_str,
            _mode: int = st_mode,
            _uid: int = st_uid,
            **_kwargs: object,
        ) -> os.stat_result:
            if os.fspath(path) in (_bad, _default):
                return _fake_stat(_mode, _uid)
            return real_lstat(path)

        def fake_lexists(
            path: str | os.PathLike[str],
            _default: str = default_state_str,
        ) -> bool:
            if os.fspath(path) == _default:
                return True
            return real_lexists(path)

        with monkeypatch.context() as m:
            m.setattr(os, "name", "posix")
            m.setattr(os, "getuid", lambda: 1000, raising=False)
            m.setattr(os, "lstat", fake_lstat)
            m.setattr(os.path, "lexists", fake_lexists)
            m.setitem(sys.modules, "hook", None)

            with pytest.raises(PermissionError, match=expected_fragment):
                cli.prepare_integrity_snapshot((str(target),), "session", root, bad_dir, now=100.0)
            with pytest.raises(PermissionError, match=expected_fragment):
                cli.clear_integrity_snapshot("session", root, bad_dir)
            with pytest.raises(PermissionError, match=expected_fragment):
                cli.recover_integrity_snapshot(error, root, bad_dir, now=101.0, import_fn=no_import)
            assert not list(bad_dir.iterdir())

            ag_code = cli.main(["hook", "pre", "--agent", "antigravity"])
            ag_out = capsys.readouterr()
            assert ag_code == 0
            ag_body = json.loads(ag_out.out)
            assert ag_body["decision"] == "deny"
            assert "PermissionError" in ag_body["reason"]
            assert expected_fragment in ag_body["reason"]

            cl_code = cli.main(["hook", "pre", "--agent", "claude"])
            cl_out = capsys.readouterr()
            assert cl_code == 2
            assert "PermissionError" in cl_out.err
            assert expected_fragment in cl_out.err
            assert not list(bad_dir.iterdir())


def test_cli_protected_modules_include_src_kuara_cli(tmp_path: Path) -> None:
    assert cli.RUNTIME_REL == "scripts/harness"
    assert "src/kuara/cli.py" in cli.PROTECTED_MODULES
    assert "src/kuara/cli.py" in cli.PROTECTED_SET
    assert "src/kuara/cli.py" in cli.NORMALIZED_PROTECTED

    kuara_cli = tmp_path / "src" / "kuara" / "cli.py"
    kuara_cli.parent.mkdir(parents=True)
    kuara_cli.write_text("def main() -> int:\n    return 0\n", encoding="utf-8")
    assert cli.protected_paths(["src/kuara/cli.py"], str(tmp_path), root=tmp_path) == (
        kuara_cli.resolve(),
    )


def test_cli_resolve_repo_root_converges_with_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    explicit_dir = tmp_path / "explicit"
    env_dir = tmp_path / "env_proj"
    repo_with_agents = tmp_path / "agents_repo"
    agents_subdir = repo_with_agents / ".agents"
    plain_cwd = tmp_path / "plain"
    for directory in (explicit_dir, env_dir, agents_subdir, plain_cwd):
        directory.mkdir(parents=True)

    # 1. Explicit --repo-root > $CLAUDE_PROJECT_DIR > .agents/ parent > cwd
    cli_explicit = cli.resolve_repo_root(
        explicit_dir, cwd=agents_subdir, env={"CLAUDE_PROJECT_DIR": str(env_dir)}
    )
    cfg_explicit = config.resolve_repo_root(
        explicit_dir, cwd=agents_subdir, env={"CLAUDE_PROJECT_DIR": str(env_dir)}
    )
    assert cli_explicit == cfg_explicit == explicit_dir.resolve()

    cli_env = cli.resolve_repo_root(
        None, cwd=agents_subdir, env={"CLAUDE_PROJECT_DIR": str(env_dir)}
    )
    cfg_env = config.resolve_repo_root(
        None, cwd=agents_subdir, env={"CLAUDE_PROJECT_DIR": str(env_dir)}
    )
    assert cli_env == cfg_env == env_dir.resolve()

    cli_agents = cli.resolve_repo_root(None, cwd=agents_subdir, env={})
    cfg_agents = config.resolve_repo_root(None, cwd=agents_subdir, env={})
    assert cli_agents == cfg_agents == repo_with_agents.resolve()

    cli_cwd = cli.resolve_repo_root(None, cwd=plain_cwd, env={})
    cfg_cwd = config.resolve_repo_root(None, cwd=plain_cwd, env={})
    assert cli_cwd == cfg_cwd == plain_cwd.resolve()

    # 2. Missing path or regular file raises ValueError in both resolvers.
    missing = tmp_path / "does-not-exist"
    regular_file = tmp_path / "regular.txt"
    regular_file.write_text("x", encoding="utf-8")

    for bad in (missing, regular_file):
        with pytest.raises(ValueError, match="--repo-root"):
            cli.resolve_repo_root(bad, cwd=plain_cwd, env={})
        with pytest.raises(ValueError, match="--repo-root"):
            config.resolve_repo_root(bad, cwd=plain_cwd, env={})
        with pytest.raises(ValueError, match="CLAUDE_PROJECT_DIR"):
            cli.resolve_repo_root(None, cwd=plain_cwd, env={"CLAUDE_PROJECT_DIR": str(bad)})
        with pytest.raises(ValueError, match="CLAUDE_PROJECT_DIR"):
            config.resolve_repo_root(None, cwd=plain_cwd, env={"CLAUDE_PROJECT_DIR": str(bad)})

    # 3. Symlink raises ValueError in both resolvers.
    sym_target = tmp_path / "sym_target"
    sym_target.mkdir()
    sym_dir = tmp_path / "sym_link"
    try:
        sym_dir.symlink_to(sym_target, target_is_directory=True)
    except OSError:
        sym_dir.mkdir()
        orig_is_symlink = Path.is_symlink
        orig_islink = os.path.islink

        def fake_is_symlink(self: Path) -> bool:
            return self == sym_dir or orig_is_symlink(self)

        def fake_islink(path: str | os.PathLike[str]) -> bool:
            return Path(path) == sym_dir or orig_islink(path)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
        monkeypatch.setattr(os.path, "islink", fake_islink)

    with pytest.raises(ValueError, match="symlink"):
        cli.resolve_repo_root(sym_dir, cwd=plain_cwd, env={})
    with pytest.raises(ValueError, match="symlink"):
        config.resolve_repo_root(sym_dir, cwd=plain_cwd, env={})
    with pytest.raises(ValueError, match="symlink"):
        cli.resolve_repo_root(None, cwd=plain_cwd, env={"CLAUDE_PROJECT_DIR": str(sym_dir)})
    with pytest.raises(ValueError, match="symlink"):
        config.resolve_repo_root(None, cwd=plain_cwd, env={"CLAUDE_PROJECT_DIR": str(sym_dir)})
