"""In-tree stdlib-only PEP 517 / PEP 660 build backend for Kûara (`kuara`)."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import os
import tarfile
import tomllib
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import cast

REPO_ROOT = Path(__file__).resolve().parents[2]
ZIP_DATE_TIME = (2026, 1, 1, 0, 0, 0)
TAR_MTIME = 1767225600
EXCLUDED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})
EXCLUDED_NAMES = frozenset({".DS_Store"})
SINGLE_FILE_ALLOWLIST = ("docs/adr/0000-template.md",)
TREE_ALLOWLIST = ("harness", "plugin")
MATERIALIZED_PLUGIN_SCRIPTS: tuple[str, ...] = ("check_secrets.py", "validate_spec.py")


@dataclass(frozen=True, slots=True)
class ProjectMeta:
    name: str
    dist_name: str
    version: str
    description: str
    requires_python: str
    license_expression: str
    license_files: tuple[str, ...]
    authors: tuple[tuple[str, str], ...]
    urls: tuple[tuple[str, str], ...]
    classifiers: tuple[str, ...]
    scripts: tuple[tuple[str, str], ...]

    @property
    def dist_info(self) -> str:
        return f"{self.dist_name}-{self.version}.dist-info"

    @property
    def wheel_filename(self) -> str:
        return f"{self.dist_name}-{self.version}-py3-none-any.whl"

    @property
    def sdist_prefix(self) -> str:
        return f"{self.dist_name}-{self.version}"

    @property
    def sdist_filename(self) -> str:
        return f"{self.sdist_prefix}.tar.gz"


def _normalize_name(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(".", "_")


def _load_meta(root: Path) -> ProjectMeta:
    pyproject_path = _ensure_safe_file(root, Path("pyproject.toml"))
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = cast(dict[str, object], data["project"])
    name = str(project["name"])
    version = str(project["version"])
    description = str(project.get("description", ""))
    requires_python = str(project.get("requires-python", ">=3.11"))
    raw_license = project.get("license", "")
    license_expression = raw_license.strip() if isinstance(raw_license, str) else ""
    raw_license_files = project.get("license-files", [])
    license_files: list[str] = []
    if isinstance(raw_license_files, list):
        for raw_item in cast(list[object], raw_license_files):
            item_text = str(raw_item)
            rel = Path(item_text)
            win_rel = PureWindowsPath(item_text)
            if (
                rel.is_absolute()
                or bool(rel.drive)
                or bool(rel.anchor)
                or ".." in rel.parts
                or win_rel.is_absolute()
                or bool(win_rel.drive)
                or bool(win_rel.anchor)
                or ".." in win_rel.parts
            ):
                raise ValueError(
                    f"license file must be relative without `..` or drive: `{raw_item}`"
                )
            _ensure_safe_file(root, rel)
            license_files.append(rel.as_posix())
    raw_authors = project.get("authors", [])
    authors: list[tuple[str, str]] = []
    if isinstance(raw_authors, list):
        for raw_author in cast(list[object], raw_authors):
            if isinstance(raw_author, dict):
                author_map = cast(dict[str, object], raw_author)
                author_name = str(author_map.get("name", "")).strip()
                author_email = str(author_map.get("email", "")).strip()
                if author_name or author_email:
                    authors.append((author_name, author_email))
    raw_urls = project.get("urls", {})
    urls: list[tuple[str, str]] = []
    if isinstance(raw_urls, dict):
        for label, target_url in cast(dict[str, object], raw_urls).items():
            urls.append((str(label), str(target_url)))
    raw_classifiers = project.get("classifiers", [])
    classifiers: list[str] = []
    if isinstance(raw_classifiers, list):
        for item in cast(list[object], raw_classifiers):
            text = str(item).strip()
            if text:
                classifiers.append(text)
    raw_scripts = project.get("scripts", {})
    scripts: list[tuple[str, str]] = []
    if isinstance(raw_scripts, dict):
        for key, value in sorted(cast(dict[str, object], raw_scripts).items()):
            scripts.append((str(key), str(value)))
    return ProjectMeta(
        name=name,
        dist_name=_normalize_name(name),
        version=version,
        description=description,
        requires_python=requires_python,
        license_expression=license_expression,
        license_files=tuple(license_files),
        authors=tuple(authors),
        urls=tuple(urls),
        classifiers=tuple(classifiers),
        scripts=tuple(scripts),
    )


def _check_no_symlink_components(root: Path, rel: Path) -> Path:
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"refusing to package symlink `{rel.as_posix()}`")
    return current


def _ensure_safe_file(root: Path, rel: Path) -> Path:
    root_resolved = root.resolve()
    candidate = _check_no_symlink_components(root, rel)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f"refusing to package path outside source root: `{rel.as_posix()}`")
    if not resolved.is_file():
        raise ValueError(f"required package file is missing: `{rel.as_posix()}`")
    return resolved


def _is_skipped_file(name: str) -> bool:
    if name in EXCLUDED_NAMES:
        return True
    if any(name.endswith(suffix) for suffix in EXCLUDED_SUFFIXES):
        return True
    lower = name.lower()
    return lower.startswith(".env") and lower != ".env.example"


def _walk_safe_files(root: Path, rel_dir: Path, *, suffix: str | None = None) -> list[Path]:
    root_resolved = root.resolve()
    base = _check_no_symlink_components(root, rel_dir)
    if not base.is_dir():
        raise ValueError(f"required package directory is missing: `{rel_dir.as_posix()}`")
    collected: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            entry = current_dir / dirname
            entry_rel = entry.relative_to(root).as_posix()
            if entry.is_symlink():
                raise ValueError(f"refusing to package symlink `{entry_rel}`")
            if dirname in EXCLUDED_DIRS:
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            entry = current_dir / filename
            entry_rel = entry.relative_to(root)
            if entry.is_symlink():
                raise ValueError(f"refusing to package symlink `{entry_rel.as_posix()}`")
            if _is_skipped_file(filename):
                continue
            if suffix is not None and entry.suffix != suffix:
                continue
            resolved = entry.resolve()
            if not resolved.is_relative_to(root_resolved):
                raise ValueError(
                    f"refusing to package path outside source root: `{entry_rel.as_posix()}`"
                )
            collected.append(entry_rel)
    collected.sort(key=lambda item: item.as_posix())
    return collected


def _render_metadata(meta: ProjectMeta) -> bytes:
    lines = [
        "Metadata-Version: 2.4",
        f"Name: {meta.name}",
        f"Version: {meta.version}",
    ]
    if meta.description:
        lines.append(f"Summary: {meta.description}")
    for author_name, author_email in meta.authors:
        if author_name and author_email:
            lines.append(f"Author-email: {author_name} <{author_email}>")
        elif author_email:
            lines.append(f"Author-email: {author_email}")
        elif author_name:
            lines.append(f"Author: {author_name}")
    if meta.license_expression:
        lines.append(f"License-Expression: {meta.license_expression}")
    for license_file in meta.license_files:
        lines.append(f"License-File: {license_file}")
    for classifier in meta.classifiers:
        lines.append(f"Classifier: {classifier}")
    for label, target_url in meta.urls:
        lines.append(f"Project-URL: {label}, {target_url}")
    if meta.requires_python:
        lines.append(f"Requires-Python: {meta.requires_python}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_wheel_file() -> bytes:
    return (
        b"Wheel-Version: 1.0\n"
        b"Generator: kuara-build-backend\n"
        b"Root-Is-Purelib: true\n"
        b"Tag: py3-none-any\n"
    )


def _render_entry_points(meta: ProjectMeta) -> bytes:
    lines = ["[console_scripts]"]
    for script_name, target in meta.scripts:
        lines.append(f"{script_name} = {target}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _dist_info_files(root: Path, meta: ProjectMeta) -> dict[str, bytes]:
    dist_info = meta.dist_info
    files: dict[str, bytes] = {
        f"{dist_info}/METADATA": _render_metadata(meta),
        f"{dist_info}/WHEEL": _render_wheel_file(),
        f"{dist_info}/entry_points.txt": _render_entry_points(meta),
    }
    for rel_posix in meta.license_files:
        files[f"{dist_info}/licenses/{rel_posix}"] = _ensure_safe_file(
            root, Path(rel_posix)
        ).read_bytes()
    return files


def _sha256_record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    encoded = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"sha256={encoded}"


def _render_record(entries: list[tuple[str, bytes]], record_arcname: str) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for arcname, payload in entries:
        writer.writerow([arcname, _sha256_record_digest(payload), str(len(payload))])
    writer.writerow([record_arcname, "", ""])
    return buf.getvalue().encode("utf-8")


def _write_wheel_archive(wheel_path: Path, meta: ProjectMeta, files: dict[str, bytes]) -> str:
    dist_info = meta.dist_info
    record_arcname = f"{dist_info}/RECORD"
    ordered_entries = sorted(files.items(), key=lambda item: item[0])
    record_bytes = _render_record(ordered_entries, record_arcname)
    all_entries = sorted(
        [*ordered_entries, (record_arcname, record_bytes)], key=lambda item: item[0]
    )
    with zipfile.ZipFile(wheel_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in all_entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, payload)
    return meta.wheel_filename


def _collect_wheel_files(root: Path, meta: ProjectMeta) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for rel in _walk_safe_files(root, Path("src/kuara"), suffix=".py"):
        files[f"kuara/{rel.relative_to('src/kuara').as_posix()}"] = _ensure_safe_file(
            root, rel
        ).read_bytes()
    for rel in _walk_safe_files(root, Path("scripts/harness"), suffix=".py"):
        files[f"kuara/_kit/{rel.as_posix()}"] = _ensure_safe_file(root, rel).read_bytes()
    for tree in TREE_ALLOWLIST:
        for rel in _walk_safe_files(root, Path(tree)):
            files[f"kuara/_kit/{rel.as_posix()}"] = _ensure_safe_file(root, rel).read_bytes()
    for name in MATERIALIZED_PLUGIN_SCRIPTS:
        files[f"kuara/_kit/plugin/scripts/{name}"] = _ensure_safe_file(
            root, Path("scripts/harness") / name
        ).read_bytes()
    for single in SINGLE_FILE_ALLOWLIST:
        rel = Path(single)
        files[f"kuara/_kit/{rel.as_posix()}"] = _ensure_safe_file(root, rel).read_bytes()
    files.update(_dist_info_files(root, meta))
    return files


def _collect_sdist_files(root: Path, meta: ProjectMeta) -> dict[str, bytes]:
    files: dict[str, bytes] = {"PKG-INFO": _render_metadata(meta)}
    for top_file in ("pyproject.toml", "README.md"):
        candidate = root / top_file
        if candidate.is_symlink():
            raise ValueError(f"refusing to package symlink `{top_file}`")
        if candidate.is_file():
            files[top_file] = _ensure_safe_file(root, Path(top_file)).read_bytes()
    for rel_posix in meta.license_files:
        files[rel_posix] = _ensure_safe_file(root, Path(rel_posix)).read_bytes()
    for rel in _walk_safe_files(root, Path("src/kuara"), suffix=".py"):
        files[rel.as_posix()] = _ensure_safe_file(root, rel).read_bytes()
    for rel in _walk_safe_files(root, Path("scripts/harness"), suffix=".py"):
        files[rel.as_posix()] = _ensure_safe_file(root, rel).read_bytes()
    for tree in TREE_ALLOWLIST:
        for rel in _walk_safe_files(root, Path(tree)):
            files[rel.as_posix()] = _ensure_safe_file(root, rel).read_bytes()
    for name in MATERIALIZED_PLUGIN_SCRIPTS:
        files[f"plugin/scripts/{name}"] = _ensure_safe_file(
            root, Path("scripts/harness") / name
        ).read_bytes()
    for single in SINGLE_FILE_ALLOWLIST:
        rel = Path(single)
        files[rel.as_posix()] = _ensure_safe_file(root, rel).read_bytes()
    return files


def _write_metadata_dir(metadata_directory: str) -> str:
    root = REPO_ROOT
    meta = _load_meta(root)
    target_dir = Path(metadata_directory) / meta.dist_info
    target_dir.mkdir(parents=True, exist_ok=True)
    for arcname, payload in sorted(_dist_info_files(root, meta).items()):
        rel_inside = Path(arcname).relative_to(meta.dist_info)
        target = target_dir / rel_inside
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
    return meta.dist_info


def get_requires_for_build_wheel(config_settings: Mapping[str, object] | None = None) -> list[str]:
    del config_settings
    return []


def get_requires_for_build_editable(
    config_settings: Mapping[str, object] | None = None,
) -> list[str]:
    del config_settings
    return []


def get_requires_for_build_sdist(config_settings: Mapping[str, object] | None = None) -> list[str]:
    del config_settings
    return []


def prepare_metadata_for_build_wheel(
    metadata_directory: str,
    config_settings: Mapping[str, object] | None = None,
) -> str:
    del config_settings
    return _write_metadata_dir(metadata_directory)


def prepare_metadata_for_build_editable(
    metadata_directory: str,
    config_settings: Mapping[str, object] | None = None,
) -> str:
    del config_settings
    return _write_metadata_dir(metadata_directory)


def build_wheel(
    wheel_directory: str,
    config_settings: Mapping[str, object] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del config_settings, metadata_directory
    root = REPO_ROOT
    meta = _load_meta(root)
    files = _collect_wheel_files(root, meta)
    out_dir = Path(wheel_directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    return _write_wheel_archive(out_dir / meta.wheel_filename, meta, files)


def build_editable(
    wheel_directory: str,
    config_settings: Mapping[str, object] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del config_settings, metadata_directory
    root = REPO_ROOT
    meta = _load_meta(root)
    src_dir = (root / "src").resolve()
    files: dict[str, bytes] = {
        "kuara.pth": f"{src_dir.as_posix()}\n".encode(),
        **_dist_info_files(root, meta),
    }
    out_dir = Path(wheel_directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    return _write_wheel_archive(out_dir / meta.wheel_filename, meta, files)


def build_sdist(
    sdist_directory: str,
    config_settings: Mapping[str, object] | None = None,
) -> str:
    del config_settings
    root = REPO_ROOT
    meta = _load_meta(root)
    files = _collect_sdist_files(root, meta)
    out_dir = Path(sdist_directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    sdist_path = out_dir / meta.sdist_filename
    prefix = meta.sdist_prefix
    with (
        sdist_path.open("wb") as raw_file,
        gzip.GzipFile(fileobj=raw_file, mode="wb", filename="", mtime=TAR_MTIME) as gz_file,
        tarfile.open(fileobj=gz_file, mode="w", format=tarfile.PAX_FORMAT) as tf,
    ):
        for rel_path, payload in sorted(files.items(), key=lambda item: item[0]):
            info = tarfile.TarInfo(name=f"{prefix}/{rel_path}")
            info.size = len(payload)
            info.mode = 0o644
            info.mtime = TAR_MTIME
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            tf.addfile(info, io.BytesIO(payload))
    return meta.sdist_filename
