"""Deterministic OSS hygiene gate (public layer + optional out-of-git private denylist).

Layers:
  1. Public layer (versionable rules):
     - `oss-host-path`: machine-specific absolute paths (Windows user dirs, macOS `/Users/...`,
       Linux `/home/...` and `/data/...`, and UNC `\\\\host\\share`), exempting neutral
       placeholders and configured prefixes/paths.
     - `oss-private-ip`: RFC 1918 IPv4 addresses (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`)
       with strict `(?<![0-9.])...(?![0-9.])` boundaries.
     - `oss-internal-domain`: hostnames ending in `.local`, `.internal`, `.corp`, or `.lan`,
       excluding local config filenames, globs, and common code attributes.
     - `oss-personal-email`: email addresses outside canonical/RFC 2606 domains and configured
       allowlists, ignoring decorators and scoped package names.
  2. Private layer (strictly out of git, zero echo in stdout/stderr):
     - `oss-private-denylist`: literal case-insensitive match from `.harness/oss-denylist.local`,
       `KUARA_OSS_DENYLIST_FILE` / `--denylist-file`, or `KUARA_OSS_DENYLIST`.
     - `oss-denylist-tracked`: blocks tracked denylist files in Git (`git ls-files`).

Waivers:
  - `oss-hygiene: allow` or `oss-hygiene: allow <rule-id>` on the exact same line waives only
    public-layer findings. Private-layer findings never accept waivers.

Exit codes:
  0 when clean, 1 on violations, 2 on configuration/CLI errors.
"""

from __future__ import annotations

import argparse
import fnmatch
import ipaddress
import os
import re
import stat

# Bandit B404: executes git ls-files with explicit argv, shell=False, and bounded timeout.
import subprocess  # nosec B404
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

DEFAULT_DENYLIST_FILE = ".harness/oss-denylist.local"
DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024
_MAX_CONFIG_BYTES = 1_048_576
_HARD_MAX_FILE_BYTES = 10_485_760

DEFAULT_EXEMPT_PATHS: tuple[str, ...] = ("tests/fixtures/",)
DEFAULT_ALLOWED_EMAIL_DOMAINS: tuple[str, ...] = (
    "example.com",
    "example.org",
    "example.net",
    "example.invalid",
    "example.test",
    "users.noreply.github.com",
    "github.com",
)
DEFAULT_NEUTRAL_PATH_PREFIXES: tuple[str, ...] = (
    "/path/to/",
    "/workspace/",
    "/home/user/",
    "/home/dev/",
    "/home/example/",
    "/Users/user/",
    "/Users/dev/",
    "/Users/example/",
    "C:\\Users\\user\\",
    "C:\\Users\\dev\\",
    "C:/Users/user/",
    "C:/Users/dev/",
)

_VALID_CONFIG_KEYS = frozenset(
    {
        "exempt_paths",
        "allowed_emails",
        "allowed_email_domains",
        "allowed_path_prefixes",
        "denylist_file",
        "max_file_bytes",
    }
)
_PUBLIC_RULES = frozenset(
    {
        "oss-host-path",
        "oss-private-ip",
        "oss-internal-domain",
        "oss-personal-email",
    }
)
_IGNORE_DIRS = frozenset(
    {
        ".git",
        ".harness-work",
        ".mypy_cache",
        ".next",
        ".nuxt",
        ".pyright",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "venv",
    }
)
_IGNORED_LOCAL_HOSTS = frozenset(
    {
        "cls.local",
        "env.local",
        "oss-denylist.local",
        "self.local",
        "this.local",
        "threading.local",
    }
)
_NON_EMAIL_TLDS = frozenset(
    {
        "cfg",
        "css",
        "csv",
        "gif",
        "go",
        "gz",
        "html",
        "ini",
        "java",
        "jpeg",
        "jpg",
        "js",
        "json",
        "jsx",
        "lock",
        "md",
        "pdf",
        "php",
        "png",
        "ps1",
        "py",
        "rb",
        "rs",
        "sh",
        "sql",
        "svg",
        "tar",
        "toml",
        "ts",
        "tsx",
        "txt",
        "webp",
        "whl",
        "xml",
        "yaml",
        "yml",
        "zip",
    }
)

_PRIVATE_IPV4_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)

_WIN_USER_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)[^\s\"'`;,\)\]}]+",
    re.IGNORECASE,
)
_POSIX_HOST_PATH_RE = re.compile(r"(?<![A-Za-z0-9._~:/\\-])/(?:Users|home|data)/[^\s\"'`;,\)\]}]+")
_UNC_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_:\\])\\\\(?P<host>[A-Za-z0-9<][A-Za-z0-9._<>-]*)\\(?P<share>[A-Za-z0-9<][A-Za-z0-9._$<>-]*)"
)
_IPV4_RE = re.compile(r"(?<![0-9.])(\d{1,3}(?:\.\d{1,3}){3})(?![0-9.])")
_INTERNAL_DOMAIN_RE = re.compile(
    r"(?<![A-Za-z0-9_.*-])(?P<host>(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"(?:local|internal|corp|lan))(?![A-Za-z0-9_-]|\.[A-Za-z0-9])",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])(?P<email>[A-Za-z0-9][A-Za-z0-9._%+-]*@"
    r"(?P<domain>(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"(?P<tld>[A-Za-z]{2,24})))(?![A-Za-z0-9.-])"
)
_WAIVER_RE = re.compile(
    r"oss-hygiene:\s*allow(?:\s+([a-z][a-z0-9-]*))?(?=$|[\s*/#;,)\]\->\"'])",
    re.IGNORECASE,
)
_PLACEHOLDER_SEGMENT_RE = re.compile(r"<[A-Za-z0-9._-]+>")
_SIMPLE_TERM_RE = re.compile(r"[A-Za-z0-9_-]+")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class ConfigError(ValueError):
    """Raised when `[oss_hygiene]` configuration or denylist loading fails closed."""


@dataclass(frozen=True, slots=True)
class OssHygieneConfig:
    """Validated `[oss_hygiene]` configuration."""

    exempt_paths: tuple[str, ...] = DEFAULT_EXEMPT_PATHS
    allowed_emails: tuple[str, ...] = ()
    allowed_email_domains: tuple[str, ...] = DEFAULT_ALLOWED_EMAIL_DOMAINS
    allowed_path_prefixes: tuple[str, ...] = ()
    denylist_file: str = DEFAULT_DENYLIST_FILE
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES


@dataclass(frozen=True, slots=True)
class Violation:
    """Single OSS hygiene finding."""

    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def _read_fd_bytes_bounded(fd: int, max_bytes: int) -> bytes:
    """Read up to `max_bytes + 1` bytes from an open descriptor; reject non-regular files."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise OSError("path is not a regular file")
    limit = max_bytes + 1
    chunks: list[bytes] = []
    total = 0
    while total < limit:
        chunk = os.read(fd, min(65536, limit - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise ValueError(f"file exceeds maximum size of {max_bytes} bytes")
    return data


def _open_read_flags() -> int:
    return os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)


def _read_contained_bytes(
    file_path: Path, resolved_root: Path, max_bytes: int, label: str
) -> bytes:
    """Read a regular file strictly inside `resolved_root` without following symlinks."""
    try:
        rel = file_path.relative_to(resolved_root)
    except ValueError as exc:
        raise ConfigError(f"{label} escapes root") from exc

    cur = resolved_root
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise ConfigError(f"{label} directory component must not be a symlink: {part}")

    if file_path.is_symlink():
        raise ConfigError(f"{label} must not be a symlink: {rel.as_posix()}")

    try:
        resolved = file_path.resolve(strict=True)
    except OSError as exc:
        raise ConfigError(
            f"{label} does not exist or cannot be resolved: {rel.as_posix()}"
        ) from exc

    if not resolved.is_relative_to(resolved_root):
        raise ConfigError(f"{label} escapes root: {rel.as_posix()}")

    try:
        fd = os.open(resolved, _open_read_flags())
    except OSError as exc:
        raise ConfigError(f"cannot open {label}: {rel.as_posix()}") from exc

    try:
        return _read_fd_bytes_bounded(fd, max_bytes)
    except ValueError as exc:
        raise ConfigError(f"{label} exceeds {max_bytes} bytes: {rel.as_posix()}") from exc
    except OSError as exc:
        raise ConfigError(f"{label} is not a regular file: {rel.as_posix()}") from exc
    finally:
        os.close(fd)


def _read_source_bytes(file_path: Path, resolved_root: Path, max_bytes: int) -> bytes | None:
    """Read a source file bounded by `max_bytes`; return None for symlinks/non-regular/oversized."""
    if file_path.is_symlink():
        return None
    try:
        resolved = file_path.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(resolved_root):
        return None
    try:
        fd = os.open(resolved, _open_read_flags())
    except OSError:
        return None
    try:
        return _read_fd_bytes_bounded(fd, max_bytes)
    except (OSError, ValueError):
        return None
    finally:
        os.close(fd)


def _read_external_regular_bytes(file_path: Path, max_bytes: int, label: str) -> bytes:
    """Read an explicitly provided external regular file without following a leaf symlink."""
    if file_path.is_symlink():
        raise ConfigError(f"{label} must not be a symlink")
    if not file_path.exists():
        raise ConfigError(f"{label} does not exist")
    try:
        fd = os.open(file_path, _open_read_flags())
    except OSError as exc:
        raise ConfigError(f"cannot open {label}") from exc
    try:
        return _read_fd_bytes_bounded(fd, max_bytes)
    except ValueError as exc:
        raise ConfigError(f"{label} exceeds {max_bytes} bytes") from exc
    except OSError as exc:
        raise ConfigError(f"{label} is not a regular file") from exc
    finally:
        os.close(fd)


def _is_windows_abs(raw: str) -> bool:
    return raw.startswith(("/", "\\")) or _WIN_DRIVE_RE.match(raw) is not None


def _validate_relative_path(raw: object, key: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"[oss_hygiene].{key} must be a non-empty string")
    if _is_windows_abs(raw):
        raise ConfigError(f"[oss_hygiene].{key} must be a relative path inside root")
    segments = re.split(r"[\\/]", raw)
    if ".." in segments:
        raise ConfigError(f"[oss_hygiene].{key} must not contain '..'")
    normalized = raw.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _validate_string_list(
    raw: object,
    key: str,
    *,
    relative_paths: bool = False,
    lowercase: bool = False,
) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise ConfigError(f"[oss_hygiene].{key} must be a list of strings")
    items = cast(list[object], raw)
    out: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"[oss_hygiene].{key} entries must be non-empty strings")
        val = item.strip()
        if relative_paths:
            val = _validate_relative_path(val, key)
        if lowercase:
            val = val.lower()
        out.append(val)
    return tuple(out)


def _merge_unique(
    base: Sequence[str], extra: Sequence[str], *, lowercase: bool = False
) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for item in (*base, *extra):
        val = item.lower() if lowercase else item
        key = val.lower()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return tuple(out)


def load_config(root: Path, explicit_config: str | None = None) -> OssHygieneConfig:
    """Load and validate `[oss_hygiene]` (`.harness/oss-hygiene.toml` > `oss-hygiene.toml`)."""
    resolved_root = root.resolve()
    config_path: Path | None = None

    if explicit_config is not None:
        if not explicit_config.strip():
            raise ConfigError("--config must be a non-empty path")
        if _is_windows_abs(explicit_config):
            cand = Path(explicit_config)
        else:
            cand = resolved_root / _validate_relative_path(explicit_config, "config")
        if not (cand.exists() or cand.is_symlink()):
            raise ConfigError(f"config file does not exist: {explicit_config}")
        config_path = cand
    else:
        harness_dir = resolved_root / ".harness"
        if harness_dir.is_symlink():
            raise ConfigError("config directory component must not be a symlink: .harness")
        harness_cfg = harness_dir / "oss-hygiene.toml"
        root_cfg = resolved_root / "oss-hygiene.toml"
        if harness_cfg.exists() or harness_cfg.is_symlink():
            config_path = harness_cfg
        elif root_cfg.exists() or root_cfg.is_symlink():
            config_path = root_cfg

    if config_path is None:
        return OssHygieneConfig()

    raw_bytes = _read_contained_bytes(config_path, resolved_root, _MAX_CONFIG_BYTES, "config file")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ConfigError("config file is not valid UTF-8") from exc

    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in config file: {exc}") from exc

    unknown_tables = sorted(k for k in parsed if k != "oss_hygiene")
    if unknown_tables:
        raise ConfigError(f"unknown top-level TOML key(s): {', '.join(unknown_tables)}")

    raw_section = parsed.get("oss_hygiene")
    if raw_section is None:
        return OssHygieneConfig()
    if not isinstance(raw_section, dict):
        raise ConfigError("[oss_hygiene] must be a table")
    section = cast(dict[str, object], raw_section)

    unknown_keys = sorted(k for k in section if k not in _VALID_CONFIG_KEYS)
    if unknown_keys:
        raise ConfigError(f"unknown [oss_hygiene] key(s): {', '.join(unknown_keys)}")

    exempt_paths = DEFAULT_EXEMPT_PATHS
    if "exempt_paths" in section:
        user_exempt = _validate_string_list(
            section["exempt_paths"], "exempt_paths", relative_paths=True
        )
        exempt_paths = _merge_unique(DEFAULT_EXEMPT_PATHS, user_exempt)

    allowed_emails: tuple[str, ...] = ()
    if "allowed_emails" in section:
        allowed_emails = _merge_unique(
            (),
            _validate_string_list(section["allowed_emails"], "allowed_emails", lowercase=True),
            lowercase=True,
        )

    allowed_email_domains = DEFAULT_ALLOWED_EMAIL_DOMAINS
    if "allowed_email_domains" in section:
        user_domains = _validate_string_list(
            section["allowed_email_domains"], "allowed_email_domains", lowercase=True
        )
        allowed_email_domains = _merge_unique(
            DEFAULT_ALLOWED_EMAIL_DOMAINS, user_domains, lowercase=True
        )

    allowed_path_prefixes: tuple[str, ...] = ()
    if "allowed_path_prefixes" in section:
        allowed_path_prefixes = _merge_unique(
            (),
            _validate_string_list(section["allowed_path_prefixes"], "allowed_path_prefixes"),
        )

    denylist_file = DEFAULT_DENYLIST_FILE
    if "denylist_file" in section:
        denylist_file = _validate_relative_path(section["denylist_file"], "denylist_file")

    max_file_bytes = DEFAULT_MAX_FILE_BYTES
    if "max_file_bytes" in section:
        raw_max = section["max_file_bytes"]
        if isinstance(raw_max, bool) or not isinstance(raw_max, int):
            raise ConfigError("[oss_hygiene].max_file_bytes must be a positive integer")
        if raw_max < 1 or raw_max > _HARD_MAX_FILE_BYTES:
            raise ConfigError(
                f"[oss_hygiene].max_file_bytes must be between 1 and {_HARD_MAX_FILE_BYTES}"
            )
        max_file_bytes = raw_max

    return OssHygieneConfig(
        exempt_paths=exempt_paths,
        allowed_emails=allowed_emails,
        allowed_email_domains=allowed_email_domains,
        allowed_path_prefixes=allowed_path_prefixes,
        denylist_file=denylist_file,
        max_file_bytes=max_file_bytes,
    )


def parse_denylist_text(raw_text: str) -> tuple[str, ...]:
    """Parse newline/semicolon-separated denylist terms, ignoring blanks, comments, and <2 chars."""
    seen: set[str] = set()
    terms: list[str] = []
    for line in raw_text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        for chunk in line.split(";"):
            term = chunk.strip()
            if not term or term.startswith("#") or len(term) < 2:
                continue
            key = term.lower()
            if key not in seen:
                seen.add(key)
                terms.append(term)
    return tuple(terms)


def compile_denylist_patterns(terms: Sequence[str]) -> tuple[re.Pattern[str], ...]:
    """Compile literal case-insensitive patterns using `re.escape` (no ReDoS risk)."""
    patterns: list[re.Pattern[str]] = []
    for term in terms:
        escaped = re.escape(term)
        if _SIMPLE_TERM_RE.fullmatch(term):
            pattern = rf"(?<![A-Za-z0-9_-]){escaped}(?![A-Za-z0-9_-])"
        else:
            pattern = escaped
        patterns.append(re.compile(pattern, re.IGNORECASE))
    return tuple(patterns)


def _resolve_denylist_source(
    resolved_root: Path,
    cfg: OssHygieneConfig,
    cli_denylist_file: str | None,
) -> tuple[Path | None, bool]:
    """Return `(denylist_path, is_explicit)` applying CLI > env > config precedence."""
    env_file = os.environ.get("KUARA_OSS_DENYLIST_FILE")
    if cli_denylist_file is not None:
        raw = cli_denylist_file.strip()
        if not raw:
            raise ConfigError("--denylist-file must be a non-empty path")
        explicit = True
    elif env_file is not None and env_file.strip():
        raw = env_file.strip()
        explicit = True
    else:
        raw = cfg.denylist_file
        explicit = False

    if not explicit:
        rel_norm = _validate_relative_path(raw, "denylist_file")
        return resolved_root / rel_norm, False

    segments = re.split(r"[\\/]", raw)
    if ".." in segments:
        raise ConfigError("denylist file path must not contain '..'")

    if Path(raw).is_absolute():
        return Path(raw), True

    rel_norm = _validate_relative_path(raw, "denylist_file")
    return resolved_root / rel_norm, True


def load_denylist(
    resolved_root: Path,
    cfg: OssHygieneConfig,
    cli_denylist_file: str | None = None,
) -> tuple[tuple[str, ...], Path | None]:
    """Load private denylist terms from file and `KUARA_OSS_DENYLIST` without echoing values."""
    denylist_path, is_explicit = _resolve_denylist_source(resolved_root, cfg, cli_denylist_file)
    file_terms: tuple[str, ...] = ()
    effective_rel_path: Path | None = denylist_path

    if denylist_path is not None:
        if is_explicit and denylist_path.is_absolute():
            in_root = False
            try:
                resolved_candidate = denylist_path.resolve(strict=False)
                in_root = resolved_candidate.is_relative_to(resolved_root)
            except OSError:
                in_root = False
            if in_root:
                raw_bytes = _read_contained_bytes(
                    denylist_path, resolved_root, _MAX_CONFIG_BYTES, "denylist file"
                )
            else:
                raw_bytes = _read_external_regular_bytes(
                    denylist_path, _MAX_CONFIG_BYTES, "denylist file"
                )
            try:
                file_terms = parse_denylist_text(raw_bytes.decode("utf-8-sig"))
            except UnicodeDecodeError as exc:
                raise ConfigError("denylist file is not valid UTF-8") from exc
        else:
            # Relative path inside root (either explicit or default/config).
            try:
                rel = denylist_path.relative_to(resolved_root)
            except ValueError as exc:
                raise ConfigError("denylist file escapes root") from exc

            cur = resolved_root
            for part in rel.parts[:-1]:
                cur = cur / part
                if cur.is_symlink():
                    raise ConfigError(
                        f"denylist file directory component must not be a symlink: {part}"
                    )

            if denylist_path.is_symlink():
                raise ConfigError(f"denylist file must not be a symlink: {rel.as_posix()}")

            exists = denylist_path.exists()
            if not exists:
                if is_explicit:
                    raise ConfigError(f"denylist file does not exist: {rel.as_posix()}")
                effective_rel_path = denylist_path
            else:
                raw_bytes = _read_contained_bytes(
                    denylist_path, resolved_root, _MAX_CONFIG_BYTES, "denylist file"
                )
                try:
                    file_terms = parse_denylist_text(raw_bytes.decode("utf-8-sig"))
                except UnicodeDecodeError as exc:
                    raise ConfigError("denylist file is not valid UTF-8") from exc

    env_raw = os.environ.get("KUARA_OSS_DENYLIST", "")
    env_terms = parse_denylist_text(env_raw) if env_raw else ()
    merged = _merge_unique(file_terms, env_terms)
    return merged, effective_rel_path


def _normalize_for_prefix(raw: str) -> str:
    s = raw.replace("\\\\", "\\").replace("\\", "/")
    if _WIN_DRIVE_RE.match(s):
        return s.lower()
    return s


def _has_leading_placeholder(normalized_path: str) -> bool:
    if _WIN_DRIVE_RE.match(normalized_path):
        parts = normalized_path.split("/")
        # parts: ['c:', 'users', '<name>', ...]
        return len(parts) >= 3 and _PLACEHOLDER_SEGMENT_RE.search(parts[2]) is not None
    if normalized_path.startswith("/"):
        parts = normalized_path.split("/")
        # parts: ['', 'home'|'Users'|'data', '<name>', ...]
        return len(parts) >= 3 and _PLACEHOLDER_SEGMENT_RE.search(parts[2]) is not None
    return False


def _has_ellipsis_placeholder(normalized_path: str) -> bool:
    if _WIN_DRIVE_RE.match(normalized_path):
        parts = normalized_path.split("/")
        # parts: ['c:', 'users', '...', ...]
        return len(parts) >= 3 and parts[2] in ("...", "…")
    if normalized_path.startswith("/"):
        parts = normalized_path.split("/")
        # parts: ['', 'home'|'Users'|'data', '...', ...]
        return len(parts) >= 3 and parts[2] in ("...", "…")
    return False


def _is_neutral_or_allowed_path(candidate: str, allowed_prefixes: Sequence[str]) -> bool:
    raw_norm = _normalize_for_prefix(candidate)
    if _has_ellipsis_placeholder(raw_norm):
        return True
    norm = raw_norm.rstrip(".:")
    if _has_leading_placeholder(norm):
        return True
    for prefix in (*DEFAULT_NEUTRAL_PATH_PREFIXES, *allowed_prefixes):
        norm_p = _normalize_for_prefix(prefix).rstrip("/")
        if not norm_p:
            continue
        if norm == norm_p or norm.startswith(norm_p + "/"):
            return True
    return False


def _extract_line_waivers(line: str) -> tuple[bool, set[str]]:
    """Return `(allow_all_public, allowed_rule_ids)` for explicit waivers on `line`."""
    if "oss-hygiene:" not in line.lower():
        return False, set()
    allow_all = False
    rules: set[str] = set()
    for match in _WAIVER_RE.finditer(line):
        rule_id = match.group(1)
        if rule_id is None:
            allow_all = True
        else:
            rules.add(rule_id.lower())
    return allow_all, rules


def _is_public_waived(rule: str, allow_all: bool, waived_rules: set[str]) -> bool:
    return rule in _PUBLIC_RULES and (allow_all or rule in waived_rules)


def scan_text(
    text: str,
    rel_path: str,
    *,
    check_public: bool = True,
    allowed_emails: Sequence[str] = (),
    allowed_email_domains: Sequence[str] = (),
    allowed_path_prefixes: Sequence[str] = (),
    denylist_terms: Sequence[str] = (),
    denylist_patterns: Sequence[re.Pattern[str]] | None = None,
) -> list[Violation]:
    """Scan text content for public OSS hygiene rules and optional private denylist rules."""
    violations: list[Violation] = []
    allowed_email_set = {e.strip().lower() for e in allowed_emails if e.strip()}
    allowed_domain_tuple = tuple(
        _merge_unique(DEFAULT_ALLOWED_EMAIL_DOMAINS, allowed_email_domains, lowercase=True)
    )
    patterns = (
        compile_denylist_patterns(denylist_terms)
        if denylist_patterns is None
        else tuple(denylist_patterns)
    )

    for lineno, line in enumerate(text.splitlines(), start=1):
        allow_all, waived_rules = _extract_line_waivers(line)

        if check_public:
            if not _is_public_waived("oss-host-path", allow_all, waived_rules):
                host_found = False
                for match in _WIN_USER_PATH_RE.finditer(line):
                    candidate = match.group(0)
                    if not _is_neutral_or_allowed_path(candidate, allowed_path_prefixes):
                        violations.append(
                            Violation(
                                rel_path,
                                lineno,
                                "oss-host-path",
                                "avoid machine-specific absolute path",
                            )
                        )
                        host_found = True
                        break
                if not host_found:
                    for match in _POSIX_HOST_PATH_RE.finditer(line):
                        candidate = match.group(0)
                        if not _is_neutral_or_allowed_path(candidate, allowed_path_prefixes):
                            violations.append(
                                Violation(
                                    rel_path,
                                    lineno,
                                    "oss-host-path",
                                    "avoid machine-specific absolute path",
                                )
                            )
                            host_found = True
                            break
                if not host_found:
                    for match in _UNC_PATH_RE.finditer(line):
                        host = match.group("host")
                        share = match.group("share")
                        if (
                            _PLACEHOLDER_SEGMENT_RE.search(host) is not None
                            or _PLACEHOLDER_SEGMENT_RE.search(share) is not None
                        ):
                            continue
                        candidate = match.group(0)
                        if not _is_neutral_or_allowed_path(candidate, allowed_path_prefixes):
                            violations.append(
                                Violation(
                                    rel_path,
                                    lineno,
                                    "oss-host-path",
                                    "avoid machine-specific UNC path",
                                )
                            )
                            break

            if not _is_public_waived("oss-private-ip", allow_all, waived_rules):
                for match in _IPV4_RE.finditer(line):
                    try:
                        addr = ipaddress.IPv4Address(match.group(1))
                    except ValueError:
                        continue
                    if any(addr in network for network in _PRIVATE_IPV4_NETWORKS):
                        violations.append(
                            Violation(
                                rel_path,
                                lineno,
                                "oss-private-ip",
                                "avoid private RFC 1918 IPv4 address",
                            )
                        )
                        break

            if not _is_public_waived("oss-internal-domain", allow_all, waived_rules):
                for match in _INTERNAL_DOMAIN_RE.finditer(line):
                    host = match.group("host").lower()
                    if host in _IGNORED_LOCAL_HOSTS or host.endswith(".oss-denylist.local"):
                        continue
                    if (
                        host.endswith(".local")
                        and match.end() < len(line)
                        and line[match.end()] == "("
                    ):
                        continue
                    violations.append(
                        Violation(
                            rel_path,
                            lineno,
                            "oss-internal-domain",
                            "avoid internal hostname",
                        )
                    )
                    break

            if not _is_public_waived("oss-personal-email", allow_all, waived_rules):
                for match in _EMAIL_RE.finditer(line):
                    email = match.group("email").lower()
                    domain = match.group("domain").lower()
                    tld = match.group("tld").lower()
                    if (
                        match.start() >= 1
                        and line[match.start() - 1] == "\\"
                        and email.startswith(("n@", "r@", "t@"))
                    ):
                        continue
                    if tld in _NON_EMAIL_TLDS:
                        continue
                    if email in allowed_email_set:
                        continue
                    if any(
                        domain == allowed or domain.endswith("." + allowed)
                        for allowed in allowed_domain_tuple
                    ):
                        continue
                    violations.append(
                        Violation(
                            rel_path,
                            lineno,
                            "oss-personal-email",
                            "avoid non-canonical email address",
                        )
                    )
                    break

        # Private denylist rules NEVER accept waivers and NEVER echo matched terms.
        if patterns:
            for pattern in patterns:
                if pattern.search(line) is not None:
                    violations.append(
                        Violation(
                            rel_path,
                            lineno,
                            "oss-private-denylist",
                            "matched private denylist rule",
                        )
                    )
                    break

    return sorted(violations, key=lambda v: (v.line, v.rule))


def _is_exempt_path(rel_posix: str, exempt_paths: Sequence[str]) -> bool:
    norm = rel_posix.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    for entry in exempt_paths:
        pat = entry.replace("\\", "/")
        while pat.startswith("./"):
            pat = pat[2:]
        if not pat:
            continue
        if pat.endswith("/"):
            stripped = pat.rstrip("/")
            if norm.startswith(pat) or norm == stripped:
                return True
        elif any(ch in pat for ch in ("*", "?", "[")):
            if fnmatch.fnmatchcase(norm, pat):
                return True
        elif norm == pat or norm.startswith(pat + "/"):
            return True
    return False


def _denylist_rel_if_inside_root(denylist_path: Path | None, resolved_root: Path) -> str | None:
    if denylist_path is None:
        return None
    try:
        resolved = denylist_path.resolve(strict=False)
        rel = resolved.relative_to(resolved_root)
    except (OSError, ValueError):
        return None
    return rel.as_posix()


def _is_denylist_file_rel(rel_posix: str, effective_denylist_rel: str | None) -> bool:
    norm = rel_posix.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm == DEFAULT_DENYLIST_FILE:
        return True
    if Path(norm).name.endswith(".oss-denylist.local"):
        return True
    return effective_denylist_rel is not None and norm == effective_denylist_rel


def _git_ls_files(resolved_root: Path) -> list[str] | None:
    """Return tracked POSIX paths from `git ls-files -z --cached`, or None if unavailable."""
    try:
        # Bandit B603: fixed argv list with shell=False and explicit timeout.
        proc = subprocess.run(  # nosec B603
            ["git", "ls-files", "-z", "--cached"],
            cwd=resolved_root,
            capture_output=True,
            text=False,
            shell=False,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    paths: list[str] = []
    for raw_entry in proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        paths.append(raw_entry.decode("utf-8", errors="replace").replace("\\", "/"))
    return paths


def _collect_walk_files(resolved_root: Path) -> list[str]:
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(resolved_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORE_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            full = base / name
            if full.is_symlink():
                continue
            try:
                rel = full.relative_to(resolved_root).as_posix()
            except ValueError:
                continue
            files.append(rel)
    return files


def _filter_explicit_paths(
    candidates: Sequence[str],
    resolved_root: Path,
    explicit_paths: Sequence[str],
) -> list[str]:
    if not explicit_paths:
        return list(candidates)
    wanted_rels: set[str] = set()
    wanted_dirs: list[str] = []
    for raw in explicit_paths:
        cand = Path(raw)
        if not cand.is_absolute():
            cand = resolved_root / cand
        resolved = cand.resolve()
        if not resolved.is_relative_to(resolved_root):
            raise ConfigError(f"path escapes root: {raw}")
        rel = resolved.relative_to(resolved_root).as_posix()
        if resolved.is_dir():
            wanted_dirs.append(rel.rstrip("/") + "/" if rel != "." else "")
        else:
            wanted_rels.add(rel)

    selected: list[str] = []
    for rel in candidates:
        if rel in wanted_rels or any(d == "" or rel.startswith(d) for d in wanted_dirs):
            selected.append(rel)
    return selected


def run_checks(
    root: Path,
    explicit_paths: Sequence[str] = (),
    *,
    config_path: str | None = None,
    denylist_file: str | None = None,
) -> int:
    """Execute OSS hygiene checks on `root` and return exit code 0, 1, or 2."""
    try:
        resolved_root = root.resolve(strict=True)
    except OSError:
        print(f"[oss-hygiene] ERROR: root path does not exist: {root}", file=sys.stderr)
        return 2
    if not resolved_root.is_dir():
        print(f"[oss-hygiene] ERROR: root path is not a directory: {root}", file=sys.stderr)
        return 2

    try:
        cfg = load_config(resolved_root, explicit_config=config_path)
        denylist_terms, effective_denylist_path = load_denylist(
            resolved_root, cfg, cli_denylist_file=denylist_file
        )
    except ConfigError as exc:
        print(f"[oss-hygiene] ERROR: {exc}", file=sys.stderr)
        return 2

    effective_denylist_rel = _denylist_rel_if_inside_root(effective_denylist_path, resolved_root)
    denylist_patterns = compile_denylist_patterns(denylist_terms)

    violations: list[Violation] = []
    tracked = _git_ls_files(resolved_root)
    if tracked is not None:
        for rel in tracked:
            if _is_denylist_file_rel(rel, effective_denylist_rel):
                violations.append(
                    Violation(
                        rel,
                        1,
                        "oss-denylist-tracked",
                        "private denylist file must not be tracked by Git",
                    )
                )
        candidate_rels = tracked
    else:
        candidate_rels = _collect_walk_files(resolved_root)

    try:
        selected_rels = _filter_explicit_paths(candidate_rels, resolved_root, explicit_paths)
    except ConfigError as exc:
        print(f"[oss-hygiene] ERROR: {exc}", file=sys.stderr)
        return 2

    for rel in selected_rels:
        if _is_denylist_file_rel(rel, effective_denylist_rel):
            continue
        raw_bytes = _read_source_bytes(resolved_root / rel, resolved_root, cfg.max_file_bytes)
        if raw_bytes is None:
            continue
        if b"\x00" in raw_bytes[:8192]:
            continue
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            continue
        check_public = not _is_exempt_path(rel, cfg.exempt_paths)
        violations.extend(
            scan_text(
                text,
                rel,
                check_public=check_public,
                allowed_emails=cfg.allowed_emails,
                allowed_email_domains=cfg.allowed_email_domains,
                allowed_path_prefixes=cfg.allowed_path_prefixes,
                denylist_patterns=denylist_patterns,
            )
        )

    violations.sort(key=lambda v: (v.path, v.line, v.rule))
    for violation in violations:
        print(violation.format())

    return 1 if violations else 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deterministic OSS hygiene gate (public layer + out-of-git private denylist)."
    )
    parser.add_argument("--root", default=".", help="Repository root directory (default: .)")
    parser.add_argument("--config", default=None, help="Optional config TOML path")
    parser.add_argument(
        "--denylist-file",
        dest="denylist_file",
        default=None,
        help="Optional local private denylist file path",
    )
    parser.add_argument("paths", nargs="*", help="Optional files or directories to scan")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `oss-hygiene`."""
    args = parse_args(argv)
    return run_checks(
        Path(args.root),
        args.paths,
        config_path=args.config,
        denylist_file=args.denylist_file,
    )


if __name__ == "__main__":
    raise SystemExit(main())
