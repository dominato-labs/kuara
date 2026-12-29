"""Deterministic offline tests for stdlib-only packaging (PEP 517/660) and `kuara` CLI."""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path
from typing import cast

import config
import pytest

REPO_ROOT = config.REPO_ROOT
EXPECTED_VERSION = "0.2.0"
EXPECTED_DIST_INFO = f"kuara-{EXPECTED_VERSION}.dist-info"
EXPECTED_WHEEL = f"kuara-{EXPECTED_VERSION}-py3-none-any.whl"
EXPECTED_SDIST = f"kuara-{EXPECTED_VERSION}.tar.gz"
EXPECTED_ZIP_DATE = (2026, 1, 1, 0, 0, 0)
EXPECTED_TAR_MTIME = 1767225600


def _b64_sha256_no_pad(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _verify_wheel_metadata_and_record(wheel_path: Path) -> set[str]:
    with zipfile.ZipFile(wheel_path, "r") as zf:
        names = zf.namelist()
        assert names == sorted(names)
        assert all("\\" not in name for name in names)
        for info in zf.infolist():
            assert info.date_time == EXPECTED_ZIP_DATE

        assert f"{EXPECTED_DIST_INFO}/METADATA" in names
        assert f"{EXPECTED_DIST_INFO}/WHEEL" in names
        assert f"{EXPECTED_DIST_INFO}/entry_points.txt" in names
        assert f"{EXPECTED_DIST_INFO}/licenses/LICENSE" in names
        assert f"{EXPECTED_DIST_INFO}/RECORD" in names

        metadata = zf.read(f"{EXPECTED_DIST_INFO}/METADATA").decode("utf-8")
        assert "Metadata-Version: 2.4" in metadata
        assert "Name: kuara" in metadata
        assert f"Version: {EXPECTED_VERSION}" in metadata
        assert "License-Expression: MIT" in metadata
        assert "License-File: LICENSE" in metadata
        assert "Requires-Python: >=3.11" in metadata

        wheel_meta = zf.read(f"{EXPECTED_DIST_INFO}/WHEEL").decode("utf-8")
        assert "Wheel-Version: 1.0" in wheel_meta
        assert "Generator: kuara-build-backend" in wheel_meta
        assert "Root-Is-Purelib: true" in wheel_meta
        assert "Tag: py3-none-any" in wheel_meta

        entry_points = zf.read(f"{EXPECTED_DIST_INFO}/entry_points.txt").decode("utf-8")
        assert "[console_scripts]" in entry_points
        assert "kuara = kuara.cli:main" in entry_points

        record_text = zf.read(f"{EXPECTED_DIST_INFO}/RECORD").decode("utf-8")
        record_lines = record_text.splitlines()
        assert record_lines[-1] == f"{EXPECTED_DIST_INFO}/RECORD,,"

        recorded_names: set[str] = set()
        for line in record_lines[:-1]:
            rel, digest_field, size_field = line.split(",")
            recorded_names.add(rel)
            assert "\\" not in rel
            assert digest_field.startswith("sha256=")
            digest_b64 = digest_field.removeprefix("sha256=")
            assert "=" not in digest_b64
            payload = zf.read(rel)
            assert digest_b64 == _b64_sha256_no_pad(payload)
            assert size_field == str(len(payload))

        recorded_names.add(f"{EXPECTED_DIST_INFO}/RECORD")
        assert recorded_names == set(names)
        return set(names)


def test_pyproject_and_harness_toml_declare_packaging_and_scanners() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    build_system = cast(dict[str, object], pyproject["build-system"])
    assert build_system["requires"] == []
    assert build_system["build-backend"] == "kuara._build_backend"
    assert build_system["backend-path"] == ["src"]

    project = cast(dict[str, object], pyproject["project"])
    assert project["dependencies"] == []
    scripts = cast(dict[str, str], project["scripts"])
    assert scripts["kuara"] == "kuara.cli:main"

    tool = cast(dict[str, dict[str, object]], pyproject["tool"])
    assert tool.get("uv", {}).get("package") is not False
    pyright = tool["pyright"]
    assert "src" in cast(list[str], pyright["include"])
    assert "src" in cast(list[str], pyright["extraPaths"])
    pytest_cfg = tool["pytest"]["ini_options"]
    assert "src" in cast(list[str], cast(dict[str, object], pytest_cfg)["pythonpath"])

    harness_toml = tomllib.loads((REPO_ROOT / "harness.toml").read_text(encoding="utf-8"))
    code_risks = cast(dict[str, list[str]], harness_toml["code_risks"])
    comments = cast(dict[str, list[str]], harness_toml["comments"])
    assert "src/**" in code_risks["include"]
    assert "src/**" in comments["include"]


def test_build_backend_hooks_and_wheel_allowlist_and_determinism(tmp_path: Path) -> None:
    from kuara import __version__, _build_backend

    assert __version__ == EXPECTED_VERSION
    assert _build_backend.get_requires_for_build_wheel() == []
    assert _build_backend.get_requires_for_build_editable() == []
    assert _build_backend.get_requires_for_build_sdist() == []

    meta_wheel_dir = tmp_path / "meta_wheel"
    meta_wheel_dir.mkdir()
    assert _build_backend.prepare_metadata_for_build_wheel(str(meta_wheel_dir)) == (
        EXPECTED_DIST_INFO
    )
    assert (meta_wheel_dir / EXPECTED_DIST_INFO / "METADATA").is_file()
    assert (meta_wheel_dir / EXPECTED_DIST_INFO / "WHEEL").is_file()
    assert (meta_wheel_dir / EXPECTED_DIST_INFO / "entry_points.txt").is_file()

    meta_edit_dir = tmp_path / "meta_edit"
    meta_edit_dir.mkdir()
    assert _build_backend.prepare_metadata_for_build_editable(str(meta_edit_dir)) == (
        EXPECTED_DIST_INFO
    )
    assert (meta_edit_dir / EXPECTED_DIST_INFO / "METADATA").is_file()

    dist_a = tmp_path / "dist_a"
    dist_b = tmp_path / "dist_b"
    dist_a.mkdir()
    dist_b.mkdir()
    wheel_name_a = _build_backend.build_wheel(str(dist_a))
    wheel_name_b = _build_backend.build_wheel(str(dist_b))
    assert wheel_name_a == EXPECTED_WHEEL
    assert wheel_name_b == EXPECTED_WHEEL

    wheel_a = dist_a / wheel_name_a
    wheel_b = dist_b / wheel_name_b
    assert wheel_a.read_bytes() == wheel_b.read_bytes()

    members = _verify_wheel_metadata_and_record(wheel_a)
    for required in (
        "kuara/__init__.py",
        "kuara/_build_backend.py",
        "kuara/cli.py",
        "kuara/_kit/scripts/harness/init.py",
        "kuara/_kit/scripts/harness/verify.py",
        "kuara/_kit/scripts/harness/doctor.py",
        "kuara/_kit/harness/core.toml",
        "kuara/_kit/harness/catalog.toml",
        "kuara/_kit/harness/mcp-catalog.toml",
        "kuara/_kit/harness/baseline.json",
        "kuara/_kit/harness/templates/AGENTS.md",
        "kuara/_kit/harness/packs/python/pack.toml",
        "kuara/_kit/plugin/plugin.json",
        "kuara/_kit/docs/adr/0000-template.md",
    ):
        assert required in members, f"missing {required} in wheel"

    assert not any("__pycache__" in name or name.endswith(".pyc") for name in members)
    assert not any(Path(name).name.startswith(".env") for name in members)


def test_build_editable_creates_pth_and_valid_record(tmp_path: Path) -> None:
    from kuara import _build_backend

    out_dir = tmp_path / "editable"
    out_dir.mkdir()
    wheel_name = _build_backend.build_editable(str(out_dir))
    assert wheel_name == EXPECTED_WHEEL

    wheel_path = out_dir / wheel_name
    members = _verify_wheel_metadata_and_record(wheel_path)
    assert "kuara.pth" in members
    with zipfile.ZipFile(wheel_path, "r") as zf:
        pth_text = zf.read("kuara.pth").decode("utf-8")
    assert pth_text == f"{(REPO_ROOT / 'src').resolve().as_posix()}\n"


def test_build_sdist_creates_deterministic_tarball(tmp_path: Path) -> None:
    from kuara import _build_backend

    out_a = tmp_path / "sdist_a"
    out_b = tmp_path / "sdist_b"
    out_a.mkdir()
    out_b.mkdir()
    name_a = _build_backend.build_sdist(str(out_a))
    name_b = _build_backend.build_sdist(str(out_b))
    assert name_a == EXPECTED_SDIST
    assert name_b == EXPECTED_SDIST
    assert (out_a / name_a).read_bytes() == (out_b / name_b).read_bytes()

    prefix = f"kuara-{EXPECTED_VERSION}/"
    with tarfile.open(out_a / name_a, "r:gz") as tf:
        members = tf.getmembers()
        names = [m.name for m in members]
        assert names == sorted(names)
        for member in members:
            assert member.name.startswith(prefix)
            assert member.mtime == EXPECTED_TAR_MTIME
            assert member.uid == 0 and member.gid == 0
            assert not member.issym() and not member.islnk()

    name_set = set(names)
    for required in (
        f"{prefix}PKG-INFO",
        f"{prefix}pyproject.toml",
        f"{prefix}src/kuara/__init__.py",
        f"{prefix}src/kuara/_build_backend.py",
        f"{prefix}src/kuara/cli.py",
        f"{prefix}scripts/harness/init.py",
        f"{prefix}harness/core.toml",
        f"{prefix}plugin/plugin.json",
        f"{prefix}docs/adr/0000-template.md",
    ):
        assert required in name_set, f"missing {required} in sdist"
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)


def test_build_backend_materializes_shared_scripts_deterministically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kuara import _build_backend

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    build_system = cast(dict[str, object], pyproject["build-system"])
    assert build_system["requires"] == []

    shared_names = ("check_secrets.py", "validate_spec.py")

    # 1) Real checkout: deterministic across 2 builds and byte-identical to scripts/harness/
    dist_a = tmp_path / "dist_a"
    dist_b = tmp_path / "dist_b"
    sdist_a = tmp_path / "sdist_a"
    sdist_b = tmp_path / "sdist_b"
    for folder in (dist_a, dist_b, sdist_a, sdist_b):
        folder.mkdir()

    wheel_a = dist_a / _build_backend.build_wheel(str(dist_a))
    wheel_b = dist_b / _build_backend.build_wheel(str(dist_b))
    tar_a = sdist_a / _build_backend.build_sdist(str(sdist_a))
    tar_b = sdist_b / _build_backend.build_sdist(str(sdist_b))
    assert wheel_a.read_bytes() == wheel_b.read_bytes()
    assert tar_a.read_bytes() == tar_b.read_bytes()

    prefix = f"kuara-{EXPECTED_VERSION}/"
    with zipfile.ZipFile(wheel_a, "r") as zf, tarfile.open(tar_a, "r:gz") as tf:
        for name in shared_names:
            expected_bytes = (REPO_ROOT / "scripts" / "harness" / name).read_bytes()
            assert zf.read(f"kuara/_kit/plugin/scripts/{name}") == expected_bytes
            member = tf.extractfile(f"{prefix}plugin/scripts/{name}")
            assert member is not None
            assert member.read() == expected_bytes

    # 2) Synthetic source without plugin/scripts/ copies on disk: backend must materialize them
    fake_src = _create_fake_source(tmp_path / "fake_mat_src")
    for name in shared_names:
        (fake_src / "scripts" / "harness" / name).write_text(
            f"# canonical {name}\n", encoding="utf-8"
        )
    monkeypatch.setattr(_build_backend, "REPO_ROOT", fake_src)

    syn_dist = tmp_path / "syn_dist"
    syn_sdist = tmp_path / "syn_sdist"
    syn_dist.mkdir()
    syn_sdist.mkdir()
    syn_wheel = syn_dist / _build_backend.build_wheel(str(syn_dist))
    syn_tar = syn_sdist / _build_backend.build_sdist(str(syn_sdist))

    with zipfile.ZipFile(syn_wheel, "r") as zf, tarfile.open(syn_tar, "r:gz") as tf:
        for name in shared_names:
            expected_bytes = (fake_src / "scripts" / "harness" / name).read_bytes()
            assert zf.read(f"kuara/_kit/plugin/scripts/{name}") == expected_bytes
            member = tf.extractfile(f"{prefix}plugin/scripts/{name}")
            assert member is not None
            assert member.read() == expected_bytes


def test_pyproject_pep639_metadata_and_zero_runtime_deps() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    build_system = cast(dict[str, object], pyproject["build-system"])
    assert build_system["requires"] == []

    project = cast(dict[str, object], pyproject["project"])
    assert project["dependencies"] == []
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]
    assert (REPO_ROOT / "LICENSE").is_file()

    authors = cast(list[dict[str, str]], project["authors"])
    assert len(authors) >= 1
    assert all(isinstance(a.get("name"), str) and a["name"].strip() for a in authors)

    classifiers = cast(list[str], project["classifiers"])
    assert not any(c.startswith("License ::") for c in classifiers)
    assert "Programming Language :: Python :: 3.11" in classifiers
    assert "Operating System :: OS Independent" in classifiers


def _create_fake_source(root: Path) -> Path:
    (root / "src" / "kuara").mkdir(parents=True)
    (root / "scripts" / "harness").mkdir(parents=True)
    (root / "harness").mkdir(parents=True)
    (root / "plugin").mkdir(parents=True)
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        f"[project]\n"
        f'name = "kuara"\n'
        f'version = "{EXPECTED_VERSION}"\n'
        'description = "demo"\n'
        'license = "MIT"\n'
        'license-files = ["LICENSE"]\n'
        'authors = [{ name = "Demo Author", email = "demo@example.test" }]\n'
        'classifiers = ["Programming Language :: Python :: 3.11"]\n'
        'requires-python = ">=3.11"\n'
        "\n"
        "[project.urls]\n"
        'Homepage = "https://example.test/kuara"\n'
        'Repository = "https://example.test/kuara.git"\n'
        'Issues = "https://example.test/kuara/issues"\n',
        encoding="utf-8",
    )
    (root / "LICENSE").write_text("MIT License\nDemo text.\n", encoding="utf-8")
    (root / "src" / "kuara" / "__init__.py").write_text(
        f'__version__ = "{EXPECTED_VERSION}"\n', encoding="utf-8"
    )
    (root / "scripts" / "harness" / "init.py").write_text("# stub\n", encoding="utf-8")
    (root / "scripts" / "harness" / "check_secrets.py").write_text("# secrets\n", encoding="utf-8")
    (root / "scripts" / "harness" / "validate_spec.py").write_text("# validate\n", encoding="utf-8")
    (root / "harness" / "core.toml").write_text("", encoding="utf-8")
    (root / "plugin" / "plugin.json").write_text("{}", encoding="utf-8")
    (root / "docs" / "adr" / "0000-template.md").write_text("# ADR\n", encoding="utf-8")
    return root


def test_build_backend_pep639_wheel_metadata_and_sdist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kuara import _build_backend

    license_bytes = (REPO_ROOT / "LICENSE").read_bytes()

    meta_wheel_dir = tmp_path / "meta_wheel"
    meta_wheel_dir.mkdir()
    assert _build_backend.prepare_metadata_for_build_wheel(str(meta_wheel_dir)) == (
        EXPECTED_DIST_INFO
    )
    wheel_meta_license = meta_wheel_dir / EXPECTED_DIST_INFO / "licenses" / "LICENSE"
    assert wheel_meta_license.read_bytes() == license_bytes

    meta_edit_dir = tmp_path / "meta_edit"
    meta_edit_dir.mkdir()
    assert _build_backend.prepare_metadata_for_build_editable(str(meta_edit_dir)) == (
        EXPECTED_DIST_INFO
    )
    edit_meta_license = meta_edit_dir / EXPECTED_DIST_INFO / "licenses" / "LICENSE"
    assert edit_meta_license.read_bytes() == license_bytes

    dist_a = tmp_path / "dist_a"
    dist_b = tmp_path / "dist_b"
    edit_dir = tmp_path / "edit"
    sdist_a = tmp_path / "sdist_a"
    sdist_b = tmp_path / "sdist_b"
    for folder in (dist_a, dist_b, edit_dir, sdist_a, sdist_b):
        folder.mkdir()

    wheel_a = dist_a / _build_backend.build_wheel(str(dist_a))
    wheel_b = dist_b / _build_backend.build_wheel(str(dist_b))
    assert wheel_a.read_bytes() == wheel_b.read_bytes()
    _verify_wheel_metadata_and_record(wheel_a)

    with zipfile.ZipFile(wheel_a, "r") as zf:
        wheel_metadata = zf.read(f"{EXPECTED_DIST_INFO}/METADATA").decode("utf-8")
        assert zf.read(f"{EXPECTED_DIST_INFO}/licenses/LICENSE") == license_bytes

    for required_header in (
        "Metadata-Version: 2.4",
        "License-Expression: MIT",
        "License-File: LICENSE",
        "Author: Matheus Rodrigues",
        "Project-URL: Homepage, https://github.com/MatheusR0drigues/kuara",
        "Project-URL: Repository, https://github.com/MatheusR0drigues/kuara",
        "Project-URL: Issues, https://github.com/MatheusR0drigues/kuara/issues",
        "Classifier: Programming Language :: Python :: 3.11",
        "Requires-Python: >=3.11",
    ):
        assert required_header in wheel_metadata
    assert "Classifier: License ::" not in wheel_metadata

    editable_wheel = edit_dir / _build_backend.build_editable(str(edit_dir))
    _verify_wheel_metadata_and_record(editable_wheel)
    with zipfile.ZipFile(editable_wheel, "r") as zf:
        assert zf.read(f"{EXPECTED_DIST_INFO}/licenses/LICENSE") == license_bytes

    tar_a = sdist_a / _build_backend.build_sdist(str(sdist_a))
    tar_b = sdist_b / _build_backend.build_sdist(str(sdist_b))
    assert tar_a.read_bytes() == tar_b.read_bytes()

    prefix = f"kuara-{EXPECTED_VERSION}/"
    with tarfile.open(tar_a, "r:gz") as tf:
        pkg_info_member = tf.extractfile(f"{prefix}PKG-INFO")
        license_member = tf.extractfile(f"{prefix}LICENSE")
        assert pkg_info_member is not None
        assert license_member is not None
        assert pkg_info_member.read().decode("utf-8") == wheel_metadata
        assert license_member.read() == license_bytes

    # Synthetic source with Author email and symlink rejection on LICENSE.
    fake_src = _create_fake_source(tmp_path / "fake_email_src")
    monkeypatch.setattr(_build_backend, "REPO_ROOT", fake_src)
    fake_dist = tmp_path / "fake_dist"
    fake_dist.mkdir()
    fake_wheel = fake_dist / _build_backend.build_wheel(str(fake_dist))
    with zipfile.ZipFile(fake_wheel, "r") as zf:
        fake_metadata = zf.read(f"{EXPECTED_DIST_INFO}/METADATA").decode("utf-8")
    assert "Author-email: Demo Author <demo@example.test>" in fake_metadata

    license_path = fake_src / "LICENSE"
    outside = tmp_path / "outside_license.txt"
    outside.write_text("external", encoding="utf-8")
    try:
        license_path.unlink()
        license_path.symlink_to(outside)
    except OSError:
        license_path.write_text("MIT License\n", encoding="utf-8")
        orig_is_symlink = Path.is_symlink

        def fake_is_symlink(self: Path) -> bool:
            return self == license_path or orig_is_symlink(self)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    with pytest.raises(ValueError, match="symlink"):
        _build_backend.build_wheel(str(fake_dist))
    with pytest.raises(ValueError, match="symlink"):
        _build_backend.build_sdist(str(fake_dist))


def test_build_backend_rejects_symlinks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kuara import _build_backend

    fake_src = _create_fake_source(tmp_path / "fake_src")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = fake_src / "harness" / "leak.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        link.write_text("secret", encoding="utf-8")
        orig_is_symlink = Path.is_symlink

        def fake_is_symlink(self: Path) -> bool:
            return self == link or orig_is_symlink(self)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    monkeypatch.setattr(_build_backend, "REPO_ROOT", fake_src)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    with pytest.raises(ValueError, match="symlink"):
        _build_backend.build_wheel(str(dist_dir))
    with pytest.raises(ValueError, match="symlink"):
        _build_backend.build_sdist(str(dist_dir))


def test_extracted_wheel_runs_outside_checkout(tmp_path: Path) -> None:
    from kuara import _build_backend

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel_name = _build_backend.build_wheel(str(dist_dir))

    site_dir = tmp_path / "site"
    site_dir.mkdir()
    with zipfile.ZipFile(dist_dir / wheel_name, "r") as zf:
        zf.extractall(site_dir)

    outside = tmp_path / "outside"
    outside.mkdir()
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    env = {
        "PATH": "",
        "PYTHONPATH": str(site_dir),
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def _run(*args: str, cwd: Path = outside) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "kuara.cli", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    ver_proc = _run("--version")
    assert ver_proc.returncode == 0, ver_proc.stdout + ver_proc.stderr
    assert ver_proc.stdout.strip() == f"kuara {EXPECTED_VERSION}"

    cat_proc = _run("catalog", "--json")
    assert cat_proc.returncode == 0, cat_proc.stdout + cat_proc.stderr
    cat_data = json.loads(cat_proc.stdout)
    assert "profiles" in cat_data and "packs" in cat_data and "skills" in cat_data

    rec_proc = _run("recommend", "--target", str(consumer), "--json")
    assert rec_proc.returncode == 0, rec_proc.stdout + rec_proc.stderr
    rec_data = json.loads(rec_proc.stdout)
    assert "profile" in rec_data and "packs" in rec_data

    dry_proc = _run(
        "init", "--target", str(consumer), "--agent", "all", "--profile", "2", "--dry-run"
    )
    assert dry_proc.returncode == 0, dry_proc.stdout + dry_proc.stderr
    assert list(consumer.iterdir()) == []

    init_proc = _run("init", "--target", str(consumer), "--agent", "all", "--profile", "2")
    assert init_proc.returncode == 0, init_proc.stdout + init_proc.stderr
    assert (consumer / ".harness" / "config.toml").is_file()
    assert (consumer / ".harness" / "core.toml").is_file()
    assert (consumer / ".harness" / "baseline.json").is_file()
    assert (consumer / ".harness" / "runtime" / "cli.py").is_file()
    assert (consumer / ".agents" / "hooks.json").is_file()
    assert (consumer / ".claude" / "settings.json").is_file()
    assert (consumer / "AGENTS.md").is_file()
    assert (consumer / "CLAUDE.md").read_text(encoding="utf-8").strip() == "@AGENTS.md"
    assert (consumer / "docs" / "adr" / "0000-template.md").is_file()

    doc_proc = _run("doctor", cwd=consumer)
    assert doc_proc.returncode == 0, doc_proc.stdout + doc_proc.stderr
    assert "DOCTOR PASSED" in doc_proc.stdout

    verify_proc = _run("verify", "--group", "core", cwd=consumer)
    assert verify_proc.returncode == 0, verify_proc.stdout + verify_proc.stderr
    assert "ALL GATES PASSED" in verify_proc.stdout


def test_resolve_source_root_and_cli_dispatch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from kuara import cli

    kit_pkg = tmp_path / "site" / "kuara"
    (kit_pkg / "_kit" / "scripts" / "harness").mkdir(parents=True)
    (kit_pkg / "_kit" / "scripts" / "harness" / "init.py").write_text("# kit\n", encoding="utf-8")
    assert cli.resolve_source_root(kit_pkg) == (kit_pkg / "_kit").resolve()

    checkout = tmp_path / "repo"
    checkout_pkg = checkout / "src" / "kuara"
    checkout_pkg.mkdir(parents=True)
    (checkout / "scripts" / "harness").mkdir(parents=True)
    (checkout / "scripts" / "harness" / "init.py").write_text("# dev\n", encoding="utf-8")
    assert cli.resolve_source_root(checkout_pkg) == checkout.resolve()

    empty_pkg = tmp_path / "empty" / "kuara"
    empty_pkg.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        cli.resolve_source_root(empty_pkg)

    assert cli.main(["--help"]) == 0
    assert "usage:" in capsys.readouterr().out.lower()
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"kuara {EXPECTED_VERSION}"
    assert cli.main(["unknown-cmd"]) == 1
    assert "unknown" in capsys.readouterr().err.lower()


def test_build_backend_skips_case_insensitive_env_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kuara import _build_backend

    fake_src = _create_fake_source(tmp_path / "fake_env_src")
    (fake_src / "harness" / ".ENV").write_text("SECRET=1\n", encoding="utf-8")
    (fake_src / "harness" / ".Env.local").write_text("SECRET=2\n", encoding="utf-8")
    (fake_src / "harness" / ".env.example").write_text("API_KEY=\n", encoding="utf-8")

    monkeypatch.setattr(_build_backend, "REPO_ROOT", fake_src)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel_name = _build_backend.build_wheel(str(dist_dir))
    with zipfile.ZipFile(dist_dir / wheel_name, "r") as zf:
        names = set(zf.namelist())
    assert "kuara/_kit/harness/.ENV" not in names
    assert "kuara/_kit/harness/.Env.local" not in names
    assert "kuara/_kit/harness/.env.example" in names


@pytest.mark.parametrize(
    "bad_license_entry",
    [
        "sub/../LICENSE",
        "../LICENSE",
        "C:LICENSE",
        "C:/LICENSE",
        "/LICENSE",
    ],
)
def test_build_backend_rejects_traversal_and_drive_in_license_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_license_entry: str
) -> None:
    from kuara import _build_backend

    fake_src = _create_fake_source(tmp_path / "fake_lic_src")
    (fake_src / "sub").mkdir()
    (fake_src / "pyproject.toml").write_text(
        f"[project]\n"
        f'name = "kuara"\n'
        f'version = "{EXPECTED_VERSION}"\n'
        'description = "demo"\n'
        'license = "MIT"\n'
        f'license-files = ["{bad_license_entry}"]\n'
        'requires-python = ">=3.11"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(_build_backend, "REPO_ROOT", fake_src)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()

    with pytest.raises(ValueError):
        _build_backend.build_wheel(str(dist_dir))
    with pytest.raises(ValueError):
        _build_backend.build_sdist(str(dist_dir))
