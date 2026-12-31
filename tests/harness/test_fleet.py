"""Deterministic tests for multi-repo fleet auditing and upgrade (scripts/harness/fleet.py)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
from pathlib import Path

import check_tamper
import doctor
import fleet
import init
import pytest

SOURCE = init.SOURCE_ROOT


def _make_repo(tmp_path: Path, name: str) -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    (repo / ".git").mkdir(exist_ok=True)
    return repo


def _init_consumer(
    repo: Path,
    *,
    vendored: bool = False,
    agent: str = "antigravity",
    packs: tuple[str, ...] = (),
) -> None:
    args = ["--target", str(repo), "--agent", agent]
    if vendored:
        args.append("--vendored")
    if packs:
        args.extend(["--packs", ",".join(packs)])
    with contextlib.redirect_stdout(io.StringIO()):
        assert init.main(args, source=SOURCE, cwd=repo) == 0


def _snapshot_hashes(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if ".git" in path.relative_to(root).parts:
            continue
        if path.is_file() and not path.is_symlink():
            snapshot[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return snapshot


def _make_outdated_kit_file(repo: Path, *, vendored: bool) -> None:
    if vendored:
        doctor_py = repo / ".harness" / "runtime" / "doctor.py"
        text = doctor_py.read_text(encoding="utf-8")
        updated, count = re.subn(
            r"^KIT_VERSION(?:\s*:\s*[^=]+)?\s*=.*$",
            'KIT_VERSION = "0.1.0"',
            text,
            count=1,
            flags=re.MULTILINE,
        )
        assert count == 1 and updated != text
        doctor_py.write_text(updated, encoding="utf-8")
        check_tamper.write_baseline(repo)
    else:
        rule_file = repo / ".agents" / "rules" / "security.md"
        rule_file.write_text("# outdated security rule\n", encoding="utf-8")
        check_tamper.write_baseline(repo)


def test_fleet_status_sources_and_json_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    thin_repo = _make_repo(workspace, "repo-thin")
    _init_consumer(thin_repo, vendored=False, agent="antigravity")

    vendored_repo = _make_repo(workspace, "repo-vendored")
    _init_consumer(vendored_repo, vendored=True, agent="claude")
    _make_outdated_kit_file(vendored_repo, vendored=True)

    unmanaged_repo = _make_repo(workspace, "repo-unmanaged")
    (unmanaged_repo / "README.md").write_text("# Unmanaged\n", encoding="utf-8")

    # 1. --repos + --json
    rc_repos = fleet.main(
        [
            "status",
            "--repos",
            str(thin_repo),
            str(vendored_repo),
            str(unmanaged_repo),
            "--json",
        ],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc_repos == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["command"] == "status"
    assert payload["kit_version"] == doctor.KIT_VERSION
    by_path = {entry["path"]: entry for entry in payload["repos"]}
    assert by_path[str(thin_repo.resolve())]["mode"] == "thin-repo"
    assert by_path[str(thin_repo.resolve())]["installed_version"] == doctor.KIT_VERSION
    assert by_path[str(thin_repo.resolve())]["providers"] == ["antigravity"]
    assert by_path[str(thin_repo.resolve())]["tamper_ok"] is True
    assert by_path[str(thin_repo.resolve())]["upgrade_status"] == "up-to-date"

    assert by_path[str(vendored_repo.resolve())]["mode"] == "vendored"
    assert by_path[str(vendored_repo.resolve())]["installed_version"] == "0.1.0"
    assert by_path[str(vendored_repo.resolve())]["providers"] == ["claude"]
    assert by_path[str(vendored_repo.resolve())]["tamper_ok"] is True
    assert by_path[str(vendored_repo.resolve())]["upgrade_status"] == "outdated"

    assert by_path[str(unmanaged_repo.resolve())]["mode"] == "unmanaged"
    assert by_path[str(unmanaged_repo.resolve())]["installed_version"] is None
    assert by_path[str(unmanaged_repo.resolve())]["providers"] == []
    assert by_path[str(unmanaged_repo.resolve())]["tamper_ok"] is None
    assert by_path[str(unmanaged_repo.resolve())]["upgrade_status"] == "unmanaged"

    # 2. --manifest (TOML)
    toml_manifest = tmp_path / "fleet.toml"
    toml_manifest.write_text(
        f'repos = ["{thin_repo.as_posix()}", "workspace/repo-vendored"]\n',
        encoding="utf-8",
    )
    assert fleet.main(["status", "--manifest", str(toml_manifest), "--json"], source=SOURCE) == 0
    toml_payload = json.loads(capsys.readouterr().out)
    assert [r["mode"] for r in toml_payload["repos"]] == ["thin-repo", "vendored"]

    # 3. --manifest (JSON)
    json_manifest = tmp_path / "fleet.json"
    json_manifest.write_text(
        json.dumps({"repos": [str(vendored_repo), "workspace/repo-unmanaged"]}),
        encoding="utf-8",
    )
    assert fleet.main(["status", "--manifest", str(json_manifest), "--json"], source=SOURCE) == 0
    json_payload = json.loads(capsys.readouterr().out)
    assert [r["mode"] for r in json_payload["repos"]] == ["vendored", "unmanaged"]

    # 4. --root (1st-level discovery) + tabular output
    assert fleet.main(["status", "--root", str(workspace)], source=SOURCE) == 0
    table_out = capsys.readouterr().out
    assert "FLEET STATUS" in table_out
    assert "thin-repo" in table_out
    assert "vendored" in table_out
    assert "unmanaged" in table_out
    assert doctor.KIT_VERSION in table_out
    assert "0.1.0" in table_out


def test_fleet_upgrade_dry_run_is_default_and_readonly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    thin_repo = _make_repo(tmp_path, "thin-outdated")
    _init_consumer(thin_repo, vendored=False)
    _make_outdated_kit_file(thin_repo, vendored=False)

    vendored_repo = _make_repo(tmp_path, "vendored-outdated")
    _init_consumer(vendored_repo, vendored=True)
    _make_outdated_kit_file(vendored_repo, vendored=True)

    before_thin = _snapshot_hashes(thin_repo)
    before_vendored = _snapshot_hashes(vendored_repo)

    rc_default = fleet.main(
        ["upgrade", "--repos", str(thin_repo), str(vendored_repo), "--json"],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc_default == 0
    default_payload = json.loads(capsys.readouterr().out)
    assert default_payload["dry_run"] is True
    assert all(entry["applied"] is False for entry in default_payload["repos"])
    assert any(
        entry["planned_actions"].get("overwrite", 0) > 0 for entry in default_payload["repos"]
    )
    assert _snapshot_hashes(thin_repo) == before_thin
    assert _snapshot_hashes(vendored_repo) == before_vendored

    rc_explicit = fleet.main(
        ["upgrade", "--dry-run", "--repos", str(thin_repo), str(vendored_repo)],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc_explicit == 0
    out_explicit = capsys.readouterr().out
    assert "dry-run" in out_explicit.lower()
    assert _snapshot_hashes(thin_repo) == before_thin
    assert _snapshot_hashes(vendored_repo) == before_vendored


def test_fleet_upgrade_apply_preserves_project_owned_and_blocks_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _forbid_git(*args: object, **kwargs: object) -> object:
        raise AssertionError(f"fleet must never execute subprocess/git: {args!r}")

    monkeypatch.setattr(subprocess, "run", _forbid_git)
    monkeypatch.setattr(subprocess, "Popen", _forbid_git)
    monkeypatch.setattr(os, "system", _forbid_git)

    thin_repo = _make_repo(tmp_path, "thin-apply")
    _init_consumer(thin_repo, vendored=False, agent="all")
    _make_outdated_kit_file(thin_repo, vendored=False)
    custom_agents_md = "# Custom Project AGENTS.md\nKeep this intact.\n"
    custom_product_md = "# Custom Product Context\nDo not overwrite.\n"
    (thin_repo / "AGENTS.md").write_text(custom_agents_md, encoding="utf-8")
    (thin_repo / ".harness" / "project" / "product.md").write_text(
        custom_product_md, encoding="utf-8"
    )

    vendored_repo = _make_repo(tmp_path, "vendored-apply")
    _init_consumer(vendored_repo, vendored=True, agent="claude")
    _make_outdated_kit_file(vendored_repo, vendored=True)
    (vendored_repo / "AGENTS.md").write_text(custom_agents_md, encoding="utf-8")
    (vendored_repo / ".harness" / "project" / "product.md").write_text(
        custom_product_md, encoding="utf-8"
    )

    unmanaged_repo = _make_repo(tmp_path, "unmanaged-apply")
    (unmanaged_repo / "notes.txt").write_text("unmanaged\n", encoding="utf-8")
    before_unmanaged = _snapshot_hashes(unmanaged_repo)

    # Simulated SOURCE_LAYOUT checkout
    fake_source = _make_repo(tmp_path, "kuara-source-checkout")
    (fake_source / "scripts" / "harness").mkdir(parents=True)
    (fake_source / "scripts" / "harness" / "init.py").write_text(
        "# source init\n", encoding="utf-8"
    )
    (fake_source / "harness").mkdir(parents=True)
    (fake_source / "harness" / "core.toml").write_text("[controls]\n", encoding="utf-8")
    before_fake_source = _snapshot_hashes(fake_source)

    rc = fleet.main(
        [
            "upgrade",
            "--apply",
            "--repos",
            str(thin_repo),
            str(vendored_repo),
            str(unmanaged_repo),
            str(fake_source),
            str(SOURCE),
            "--json",
        ],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc != 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is False
    by_path = {entry["path"]: entry for entry in payload["repos"]}

    # thin-repo upgraded, project-owned preserved, no .harness/runtime/, providers preserved
    thin_entry = by_path[str(thin_repo.resolve())]
    assert thin_entry["mode"] == "thin-repo"
    assert thin_entry["applied"] is True
    assert (thin_repo / "AGENTS.md").read_text(encoding="utf-8") == custom_agents_md
    assert (thin_repo / ".harness" / "project" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_product_md
    assert not (thin_repo / ".harness" / "runtime").exists()
    assert (thin_repo / ".agents" / "hooks.json").is_file()
    assert (thin_repo / ".claude" / "settings.json").is_file()
    assert check_tamper.verify(thin_repo) == []

    # vendored upgraded, project-owned preserved, .harness/runtime/ maintained, claude kept
    vendored_entry = by_path[str(vendored_repo.resolve())]
    assert vendored_entry["mode"] == "vendored"
    assert vendored_entry["applied"] is True
    assert (vendored_repo / "AGENTS.md").read_text(encoding="utf-8") == custom_agents_md
    assert (vendored_repo / ".harness" / "project" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_product_md
    assert (vendored_repo / ".harness" / "runtime" / "doctor.py").is_file()
    assert not (vendored_repo / ".harness" / "runtime" / "fleet.py").exists()
    assert not (vendored_repo / ".agents" / "hooks.json").exists()
    assert (vendored_repo / ".claude" / "settings.json").is_file()
    assert check_tamper.verify(vendored_repo) == []

    # unmanaged ignored without writes
    unmanaged_entry = by_path[str(unmanaged_repo.resolve())]
    assert unmanaged_entry["mode"] == "unmanaged"
    assert unmanaged_entry["applied"] is False
    assert unmanaged_entry["skipped_reason"] == "unmanaged"
    assert _snapshot_hashes(unmanaged_repo) == before_unmanaged

    # SOURCE_LAYOUT blocked both for simulated checkout and actual SOURCE
    assert by_path[str(fake_source.resolve())]["mode"] == "source"
    assert by_path[str(fake_source.resolve())]["applied"] is False
    assert by_path[str(fake_source.resolve())]["skipped_reason"] == "source-blocked"
    assert _snapshot_hashes(fake_source) == before_fake_source

    assert by_path[str(SOURCE.resolve())]["mode"] == "source"
    assert by_path[str(SOURCE.resolve())]["applied"] is False
    assert by_path[str(SOURCE.resolve())]["skipped_reason"] == "source-blocked"


def test_fleet_invalid_paths_continue_and_return_nonzero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    valid_repo = _make_repo(tmp_path, "valid-repo")
    _init_consumer(valid_repo, vendored=False)

    missing_path = tmp_path / "does-not-exist"
    not_a_dir = tmp_path / "plain-file.txt"
    not_a_dir.write_text("hello\n", encoding="utf-8")
    broken_symlink = tmp_path / "broken-link"
    try:
        broken_symlink.symlink_to(tmp_path / "missing-target")
    except OSError:
        orig_is_symlink = Path.is_symlink
        orig_islink = os.path.islink

        def _fake_is_symlink(self: Path) -> bool:
            return self == broken_symlink or orig_is_symlink(self)

        def _fake_islink(path: str | os.PathLike[str]) -> bool:
            return Path(path) == broken_symlink or orig_islink(path)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
        monkeypatch.setattr(os.path, "islink", _fake_islink)

    rc = fleet.main(
        [
            "status",
            "--repos",
            str(missing_path),
            str(not_a_dir),
            str(broken_symlink),
            str(valid_repo),
            "--json",
        ],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc != 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["repos"]) == 4

    errors = [entry for entry in payload["repos"] if entry["mode"] == "error"]
    assert len(errors) == 3
    for entry in errors:
        assert entry["upgrade_status"] == "error"
        assert entry["error"]

    valid_entries = [entry for entry in payload["repos"] if entry["mode"] == "thin-repo"]
    assert len(valid_entries) == 1
    assert valid_entries[0]["path"] == str(valid_repo.resolve())
    assert valid_entries[0]["upgrade_status"] == "up-to-date"


def test_fleet_state_dir_mode_0700(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    valid_repo = _make_repo(tmp_path, "state-repo")
    _init_consumer(valid_repo, vendored=False)

    state_dir = tmp_path / "fleet-state"
    rc = fleet.main(
        ["status", "--repos", str(valid_repo), "--state-dir", str(state_dir)],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc == 0
    assert state_dir.is_dir()
    if os.name == "posix":
        assert (state_dir.stat().st_mode & 0o777) == 0o700
    capsys.readouterr()

    # Pre-created state_dir with 0o700 also works
    precreated_state = tmp_path / "precreated-state"
    precreated_state.mkdir(mode=0o700)
    assert (
        fleet.main(
            ["status", "--repos", str(valid_repo), "--state-dir", str(precreated_state)],
            source=SOURCE,
            cwd=tmp_path,
        )
        == 0
    )
    capsys.readouterr()

    # Symlink as state_dir must be rejected
    real_target = tmp_path / "real-dir"
    real_target.mkdir(mode=0o700)
    symlink_state = tmp_path / "symlink-state"
    try:
        symlink_state.symlink_to(real_target, target_is_directory=True)
    except OSError:
        symlink_state.mkdir()
        orig_is_symlink = Path.is_symlink
        orig_islink = os.path.islink

        def _fake_is_symlink(self: Path) -> bool:
            return self == symlink_state or orig_is_symlink(self)

        def _fake_islink(path: str | os.PathLike[str]) -> bool:
            return Path(path) == symlink_state or orig_islink(path)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
        monkeypatch.setattr(os.path, "islink", _fake_islink)

    rc_sym = fleet.main(
        ["status", "--repos", str(valid_repo), "--state-dir", str(symlink_state)],
        source=SOURCE,
        cwd=tmp_path,
    )
    assert rc_sym != 0
    err_out = capsys.readouterr().out
    assert "symlink" in err_out.lower()


def test_init_vendored_omits_fleet_py(tmp_path: Path) -> None:
    assert "fleet.py" in init.OMITTED_CONSUMER_SCRIPTS

    target = _make_repo(tmp_path, "vendored-omits-fleet")
    assert init.main(["--target", str(target), "--vendored"], source=SOURCE, cwd=target) == 0

    runtime_dir = target / ".harness" / "runtime"
    assert runtime_dir.is_dir()
    assert not (runtime_dir / "fleet.py").exists()
    assert (runtime_dir / "doctor.py").is_file()
