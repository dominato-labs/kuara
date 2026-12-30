"""Secret scanning, sensitive-file access, and write-side EchoLeak URL checks (stdlib only)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlparse

import check_secrets
import check_untrusted
import config
from _guards_paths import (
    _DRIVE_LETTER_RE,
    _PYTHON_INLINE_FLAG_RE,
    REPO_ROOT,
    _facade_attr,
    _is_python_verb,
    _normalize_input_path,
    _Segment,
    repo_relative,
)
from payload import Event

_SecretSettings = tuple[
    tuple[str, ...],
    tuple[check_secrets.PatternRule, ...],
    tuple[str, ...],
    tuple[re.Pattern[str], ...],
]
_EMPTY_SECRET_SETTINGS: _SecretSettings = ((), (), (), ())
_SecretConfigSignature = tuple[tuple[Path, int, int], ...]
_SECRET_SETTINGS_WATCHED: dict[Path, tuple[Path, ...]] = {}
_SECRET_SETTINGS_CACHE: dict[tuple[Path, _SecretConfigSignature], _SecretSettings] = {}

_INTERNAL_CONVERSATION_TOOLS = frozenset({"send_message", "post_message", "exit_plan_mode"})
_SEARCH_CMDS = frozenset({"rg", "grep", "ag", "ack", "egrep", "fgrep"})
_PROSE_CMDS = frozenset({"echo", "printf", "write-output", "write-host"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

_MD_IMAGE_RE = re.compile(
    r"!\[[^\]]*\]\(\s*(?:<(https?://[^><\r\n]+)>|(https?://[^\s)\"']+))"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)",
    re.IGNORECASE,
)
_HTML_AUTO_URL_RE = re.compile(
    r"<(?:img|iframe|script|link|source|audio|video|object|embed)\b[^>]*?\b"
    r"(?:src|href|data)\s*=\s*(?:"
    r"\"\s*(https?://[^\"\s>]+)\s*\""
    r"|'\s*(https?://[^'\s>]+)\s*'"
    r"|(https?://[^\s\"'>]+)"
    r")",
    re.IGNORECASE,
)


def _stat_signature(paths: Sequence[Path]) -> _SecretConfigSignature:
    entries: list[tuple[Path, int, int]] = []
    for path in paths:
        try:
            st = path.stat()
        except OSError:
            entries.append((path, -1, -1))
        else:
            entries.append((path, st.st_mtime_ns, st.st_size))
    return tuple(entries)


def _secret_watched_paths(
    target: Path, resolved_target: Path, packs: Sequence[str]
) -> tuple[Path, ...]:
    cfg_mod = _facade_attr("config", config)
    is_dotdir_cfg = target.parent.name == ".harness" and target.name == "config.toml"
    config_root = target.parent.parent if is_dotdir_cfg else target.parent
    local_layout = cfg_mod.DOTDIR_LAYOUT if is_dotdir_cfg else cfg_mod.detect_layout(config_root)
    core_path = config_root / local_layout.core_rel
    try:
        resolved_core = core_path.resolve()
    except OSError:
        resolved_core = core_path
    pack_paths: list[Path] = []
    for name in packs:
        canonical = cfg_mod.PACK_ALIASES.get(name, name)
        if canonical in cfg_mod.CONTRIB_PACKS:
            pack_path = config_root / local_layout.packs_contrib_rel / canonical / cfg_mod.PACK_FILE
            if not pack_path.is_file():
                pack_path = config_root / local_layout.packs_rel / canonical / cfg_mod.PACK_FILE
        elif canonical.startswith("policy:"):
            pol = canonical.split(":", 1)[1]
            pack_path = config_root / local_layout.policies_rel / pol / cfg_mod.POLICY_FILE
        else:
            pack_path = config_root / local_layout.packs_rel / canonical / cfg_mod.PACK_FILE
        try:
            pack_paths.append(pack_path.resolve())
        except OSError:
            pack_paths.append(pack_path)
    return (resolved_core, resolved_target, *pack_paths)


def _evict_secret_cache(resolved_target: Path) -> None:
    _SECRET_SETTINGS_WATCHED.pop(resolved_target, None)
    for key in [k for k in _SECRET_SETTINGS_CACHE if k[0] == resolved_target]:
        del _SECRET_SETTINGS_CACHE[key]


def _safe_secret_settings(config_path: Path | None, root: Path = REPO_ROOT) -> _SecretSettings:
    """Project secret settings; an invalid harness.toml falls back to the builtin patterns."""
    cfg_mod = _facade_attr("config", config)
    target = cfg_mod.resolve_config_path(root, config_path)
    if not target.is_file():
        return _EMPTY_SECRET_SETTINGS
    try:
        resolved_target = target.resolve()
    except OSError:
        return _EMPTY_SECRET_SETTINGS

    watched = _SECRET_SETTINGS_WATCHED.get(resolved_target)
    if watched is not None:
        cached = _SECRET_SETTINGS_CACHE.get((resolved_target, _stat_signature(watched)))
        if cached is not None:
            return cached

    try:
        cfg = cfg_mod.load(target)
    except (config.ConfigError, OSError):
        _evict_secret_cache(resolved_target)
        return _EMPTY_SECRET_SETTINGS

    settings: _SecretSettings = (
        cfg.exempt_paths,
        cfg.extra_patterns,
        cfg.safe_values,
        cfg.safe_value_patterns,
    )
    new_watched = _secret_watched_paths(target, resolved_target, cfg.packs)
    sig = _stat_signature(new_watched)
    _evict_secret_cache(resolved_target)
    _SECRET_SETTINGS_WATCHED[resolved_target] = new_watched
    _SECRET_SETTINGS_CACHE[(resolved_target, sig)] = settings
    return settings


def secret_in_write(
    event: Event, config_path: Path | None = None, root: Path = REPO_ROOT
) -> str | None:
    """Guard 1: block literal secrets on writes, subagents, and in unknown/MCP tool arguments.

    Writes also refuse unignored credential files. For `subagent` tools (invoke_subagent,
    swarm, Agent, Task) and `other` tools (MCP servers, messaging), `payload.parse` puts
    every argument string in `content`, so a secret cannot leave the session or be passed to
    a subagent.
    """
    if event.kind not in ("write", "other", "subagent"):
        return None
    settings_fn = _facade_attr("_safe_secret_settings", _safe_secret_settings)
    exempt, extra, safe_values, safe_patterns = settings_fn(config_path, root)
    target_rel = "write" if event.kind == "write" else event.tool or "tool-call"
    for path in event.paths if event.kind == "write" else ():
        name = Path(_normalize_input_path(path)).name
        rel = repo_relative(path, event.cwd, root) or name
        if check_secrets.is_excluded(rel, name, exempt):
            continue
        target_rel = rel
        if check_secrets.is_sensitive_file(name):
            return f"refusing to write credential file `{name}` via agent tools."
    if not event.content:
        return None
    if (
        event.kind == "write"
        and event.paths
        and all(
            check_secrets.is_excluded(
                repo_relative(p, event.cwd, root) or Path(_normalize_input_path(p)).name,
                Path(_normalize_input_path(p)).name,
                exempt,
            )
            for p in event.paths
        )
    ):
        return None
    # Project safe-value patterns release only file writes: a tool or subagent argument leaves the
    # session, so a vault-key name there is never assumed harmless.
    applied = safe_patterns if event.kind == "write" else ()
    findings = check_secrets.scan_text(event.content, target_rel, extra, safe_values, applied)
    if event.tool in _INTERNAL_CONVERSATION_TOOLS:
        findings = [
            f
            for f in findings
            if f.rule not in check_secrets._SAFE_PATTERN_RULES  # pyright: ignore[reportPrivateUsage]
        ]
    if not findings:
        return None
    summary = ", ".join(f"{f.rule}@L{f.line}" for f in findings[:4])
    return (
        f"content contains potential secret ({summary}); load it from env/ADC or mark a "
        f"proven false positive with `{check_secrets.ALLOW_MARKER}`."
    )


def _is_sensitive_name(token: str) -> bool:
    """Check whether `token` names a sensitive credential file or glob like `.env*`."""
    cleaned = token.strip().strip("\"'").replace("\\", "/")
    if not cleaned:
        return False
    name = cleaned.rsplit("/", 1)[-1]
    # `.ENV`, `.env.` and `.env::$DATA` all open the same NTFS file as `.env`.
    lowered = check_secrets.canonical_name(name)
    if not name or lowered in check_secrets.SENSITIVE_FILE_EXCEPTIONS:
        return False
    if lowered == ".env*" or lowered.startswith(".env.") or lowered == ".env":
        return True
    if any(ch in name for ch in ("(", ")", "{", "}", " ")):
        return False
    if name.startswith("."):
        return False
    return check_secrets.is_sensitive_file(name)


def _is_readonly_sensitive_skip(seg: _Segment, verb: str, args: tuple[str, ...]) -> bool:
    if verb in _PROSE_CMDS:
        return True
    if seg.redirections:
        return False
    if verb == "test-path":
        return True
    if verb in ("git", "git.exe"):
        import _guards_shell

        return _guards_shell._git_subcommand(args)[0] in (
            "status",
            "check-ignore",
            "ls-files",
        )
    return False


def _sensitive_inline_python_hit(tok: str, next_tok: str) -> tuple[str | None, bool]:
    inline_match = _PYTHON_INLINE_FLAG_RE.fullmatch(tok)
    if inline_match is None:
        return None, False
    code = inline_match.group(1) or next_tok
    for part in re.findall(r"[\"']([^\"']+)[\"']", code):
        if _is_sensitive_name(part) and part.lower().startswith(".env"):
            return part, False
    return None, not inline_match.group(1)


def _sensitive_piece_hit(piece: str, verb: str, cwd: str, root: Path) -> str | None:
    if _is_sensitive_name(piece):
        return piece
    if verb in ("curl", "curl.exe") and "@" in piece and _is_sensitive_name(piece.split("@", 1)[1]):
        return piece
    if (
        verb in ("git", "git.exe")
        and ":" in piece
        and not _DRIVE_LETTER_RE.match(piece)
        and _is_sensitive_name(piece.rsplit(":", 1)[-1])
    ):
        return piece
    cleaned = piece.strip("\"'").replace("\\", "/")
    if cleaned and check_secrets.is_sensitive_file(cleaned.rsplit("/", 1)[-1]):
        base = Path(cwd or root)
        try:
            if (base / cleaned).is_file():
                return piece
        except OSError:
            pass
    return None


def _sensitive_token_hit(
    tok: str, next_tok: str, verb: str, cwd: str, root: Path
) -> tuple[str | None, bool]:
    if verb == "git" and tok in ("-m", "--message", "-F"):
        return None, True
    if verb == "git" and tok.startswith("--message="):
        return None, False
    if _is_python_verb(verb):
        py_hit, consumed_next = _sensitive_inline_python_hit(tok, next_tok)
        if py_hit:
            return py_hit, False
        if consumed_next or _PYTHON_INLINE_FLAG_RE.fullmatch(tok) is not None:
            return None, consumed_next
    if verb in ("curl", "curl.exe") and "@" in tok and _is_sensitive_name(tok.split("@", 1)[1]):
        return tok.split("@", 1)[1], False
    if tok.startswith("-") and "," not in tok:
        return None, False
    for piece in tok.split(","):
        hit = _sensitive_piece_hit(piece.strip(), verb, cwd, root)
        if hit:
            return hit, False
    return None, False


def _shell_sensitive_target(seg: _Segment, cwd: str, root: Path = REPO_ROOT) -> str | None:
    import _guards_shell

    verb, args = _guards_shell._command_verb(seg.tokens)
    for redir in seg.redirections:
        if _is_sensitive_name(redir):
            return redir
    if not verb or _is_readonly_sensitive_skip(seg, verb, args):
        return None
    if verb in ("jq", "yq") or verb in _SEARCH_CMDS:
        # The first positional argument is a filter or pattern, not a file.
        candidates = [a for a in args if not a.startswith("-")][1:]
    else:
        candidates = list(args)

    skip_next = False
    for index, tok in enumerate(candidates):
        if skip_next:
            skip_next = False
            continue
        next_tok = candidates[index + 1] if index + 1 < len(candidates) else ""
        hit, skip_next = _sensitive_token_hit(tok, next_tok, verb, cwd, root)
        if hit:
            return hit
    return None


def sensitive_file(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 2: block reads/searches on credential files or ignored files."""
    if event.include_ignored:
        return "search requested ignored files (`include_ignored=true`); ask the human first."
    if event.kind in ("read", "search"):
        for path in event.paths:
            for piece in path.split(","):
                if _is_sensitive_name(piece):
                    return (
                        f"access to sensitive file `{piece}` is blocked; inspect non-secret "
                        "config or `.env.example`."
                    )
    if event.kind == "shell" and event.command:
        import _guards_shell

        parse_fn = _facade_attr("_parse_commands", _guards_shell._parse_commands)
        for seg in parse_fn(event.command):
            hit = _shell_sensitive_target(seg, event.cwd, root)
            if hit:
                return f"shell access to sensitive file `{hit}` is blocked."
    return None


def _has_space_or_control(text: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _is_loopback_url(url: str) -> bool:
    if not url or "\\" in url or _has_space_or_control(url):
        return False
    try:
        parsed = urlparse(url)
        _ = parsed.port
    except ValueError:
        return False
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        return False
    return parsed.scheme.lower() in ("http", "https") and (
        (parsed.hostname or "").lower() in _LOOPBACK_HOSTS
    )


def _url_host(url: str) -> str:
    try:
        return urlparse(url).netloc or "remote host"
    except ValueError:
        return "remote host"


def _url_payload_finding(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        host = "remote host"
        tail = url
    else:
        host = parsed.netloc or "remote host"
        tail = f"{parsed.path}?{parsed.query}#{parsed.fragment}"
    if check_untrusted.has_encoded_payload(tail):
        return (
            f"auto-loading or network reference to `{host}` carries an encoded payload; "
            "save or inspect the content via a local file instead."
        )
    return None


def _exfil_url_write(content: str) -> str | None:
    for pattern in (_MD_IMAGE_RE, _HTML_AUTO_URL_RE):
        for match in pattern.finditer(content):
            url = next((group for group in match.groups() if group is not None), "")
            if not url:
                continue
            reason = _url_payload_finding(url)
            if reason:
                return reason
            if not _is_loopback_url(url) and ("?" in url or "#" in url):
                host = _url_host(url)
                return (
                    f"auto-loading reference to `{host}` includes query or fragment "
                    "parameters (EchoLeak risk); use a static or local asset instead."
                )
    return None


__all__ = [
    "_LOOPBACK_HOSTS",
    "_evict_secret_cache",
    "_exfil_url_write",
    "_has_space_or_control",
    "_is_loopback_url",
    "_is_sensitive_name",
    "_safe_secret_settings",
    "_secret_watched_paths",
    "_shell_sensitive_target",
    "_stat_signature",
    "_url_host",
    "_url_payload_finding",
    "secret_in_write",
    "sensitive_file",
]
