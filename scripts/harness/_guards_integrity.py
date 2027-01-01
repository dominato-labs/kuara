"""Privileged config protection and harness integrity guards (stdlib only)."""

from __future__ import annotations

import ast
import fnmatch
import os
import posixpath
import re
from collections.abc import Sequence
from os import environ as _ENV
from pathlib import Path

import cli
import config
from _guards_paths import (
    FULL_WRITE_TOOLS,
    REPO_ROOT,
    _facade_attr,
    _has_short_flag,
    _is_python_verb,
    _norm_case,
    _norm_win_segments,
    _normalize_input_path,
    _parse_inline_python,
    _resolve_under,
    _resolved_str,
    _Segment,
    _strip_win32_device_prefix,
    repo_relative,
)
from payload import Event

_QUOTED_TEXT_RE = re.compile(r"[\"']([^\"']+)[\"']")
_WIN_SWITCH_RE = re.compile(r"^/-?[A-Za-z]{1,16}(?::.*)?$")
_FIND_ACTIONS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir"})
_FIND_NAME_OPTS = frozenset({"-name", "-iname", "-path", "-ipath", "-wholename"})
_PRIVILEGED_BASENAMES = (
    "settings.json",
    "settings.local.json",
    "hooks.json",
    "core.toml",
    "baseline.json",
    ".mcp.json",
    "mcp.json",
    "mcp_config.json",
)
_WIN_CMD_FILE_VERBS = frozenset(
    {"copy", "move", "xcopy", "del", "erase", "rd", "rmdir", "ren", "rename", "robocopy"}
)
_REMOVE_OR_MOVE_VERBS = frozenset(
    {
        "rm",
        "mv",
        "del",
        "erase",
        "ren",
        "rename",
        "rd",
        "rmdir",
        "unlink",
        "remove-item",
        "ri",
        "move-item",
        "mi",
        "rename-item",
        "rni",
    }
)
_MOVE_OR_COPY_VERBS = frozenset(
    {"mv", "move-item", "mi", "cp", "copy", "copy-item", "cpi", "xcopy", "robocopy"}
)
_PWSH_ITEM_VERBS = frozenset(
    {"remove-item", "ri", "move-item", "mi", "copy-item", "cpi", "rename-item", "rni"}
)
_MUTATING_FILE_VERBS = frozenset(
    {
        "rm",
        "mv",
        "cp",
        "del",
        "erase",
        "ren",
        "rename",
        "remove-item",
        "ri",
        "move-item",
        "mi",
        "copy-item",
        "cpi",
        "set-content",
        "sc",
        "add-content",
        "ac",
        "clear-content",
        "clc",
        "out-file",
        "truncate",
        "unlink",
        "chmod",
        "chown",
        "tee",
        "perl",
    }
)
# Folders whose removal or replacement disables the harness: the repository root, the hook
# folder, the baseline folder and the runtime folders (see `_protected_parent`).
_PRIVILEGED_PARENTS = (
    ".",
    ".agents",
    ".claude",
    ".claude/rules",
    ".claude/rules/core",
    ".claude/rules/packs",
    ".claude/rules/policies",
    ".codex",
    ".codex/rules",
    ".codex/agents",
    ".codex/instructions",
    ".codex/instructions/core",
    ".codex/instructions/packs",
    ".codex/instructions/policies",
    ".harness",
    ".harness/packs",
    ".harness/policies",
    "harness",
)
_PROTECTED_PARENTS = (".harness", ".harness/runtime", "scripts", "scripts/harness")
_SOURCE_CLI_REL = "src/kuara/cli.py"
_SOURCE_PROTECTED_PARENTS = ("src/kuara",)
_RUNTIME_PREFIXES = ("scripts/harness/", ".harness/runtime/")

_INLINE_SHELL_MUTATION_RE = re.compile(
    r"\b(?:unlink|rmdir|rmtree|removedirs|write_text|write_bytes|replace|rename|renames|remove"
    r"|move|copy|copy2|copyfile|copytree|truncate|symlink|link|chmod|chown|touch|mkdir|makedirs"
    r"|write|writelines|system|popen|spawn\w*|run|call|check_call|check_output|Popen|exec|eval"
    r"|compile|FileIO|fdopen|mkstemp|NamedTemporaryFile|ctypes|importlib|shutil|subprocess"
    r"|__import__|getattr|setattr)\b"
    r"|\bos\.(?:system|popen|spawn\w*|exec\w*|open|write|remove|unlink|rename|replace|rmdir|chmod|chown)\b"
    r"|open\s*\([^)]*[\"'][rbt]*[wax+]"
    r"|\bopen\s*\([^)]*mode\s*="
    r"|\.open\s*\(",
    re.IGNORECASE,
)
_INLINE_PYTHON_READONLY_RE = re.compile(
    r"\.(?:read_text|read_bytes|exists|is_file|is_dir|stat)\s*\("
    r"|(?:^|[^.])\bopen\s*\([^,)]+\)\s*\.\s*read(?:line|lines)?\s*\("
)

_HOME_ENV_RE = re.compile(
    r"^(?:\$\{(?P<brace>env:(?:USERPROFILE|HOME)|USERPROFILE|HOME)\}"
    r"|\$(?P<dollar>env:(?:USERPROFILE|HOME)|USERPROFILE|HOME)"
    r"|%(?P<pct>USERPROFILE|HOME)%)(?=/|$)",
    re.IGNORECASE,
)
_HOME_CLAUDE_RE = re.compile(
    r"^(?:~|\$(?:\{?(?:env:)?(?:HOME|USERPROFILE)\}?)|%(?:USERPROFILE|HOME)%)"
    r"/\.claude(?:/|$)",
    re.IGNORECASE,
)
_CLAUDE_CONFIG_DIR_RE = re.compile(
    r"^(?:\$\{(?:env:)?CLAUDE_CONFIG_DIR\}|\$(?:env:)?CLAUDE_CONFIG_DIR|%CLAUDE_CONFIG_DIR%)"
    r"(?:/|$)",
    re.IGNORECASE,
)
_CODEX_HOME_RE = re.compile(
    r"^(?:\$\{(?:env:)?CODEX_HOME\}|\$(?:env:)?CODEX_HOME|%CODEX_HOME%)(?=/|$)",
    re.IGNORECASE,
)
_CLAUDE_OPERATIONAL_DIRS = frozenset({"projects", "plans", "worktrees", "todos", "tasks"})

_PRIVILEGED_CATEGORY_LABELS = {
    "hook": "hook configuration",
    "MCP": "MCP server configuration",
    "core": "harness baseline (`core.toml`)",
    "baseline": "harness tamper baseline (`baseline.json`)",
    "packs": "harness pack manifest/scripts (`.harness/packs/`)",
    "policies": "harness policy manifest/scripts (`.harness/policies/`)",
    "rules": "kit-owned rules (`.claude/rules/{core,packs,policies}/`)",
    "codex": "Codex project configuration",
    "global": ("global configuration (`~/.gemini/config/`, `~/.claude/`, `$CLAUDE_CONFIG_DIR`)"),
}


def _is_claude_operational_subpath(subpath: str) -> bool:
    if not subpath:
        return False
    normalized_raw = subpath.replace("\\", "/")
    parts = [part for part in normalized_raw.split("/") if part]
    if not parts or ".." in parts:
        return False
    normalized = posixpath.normpath(normalized_raw).lstrip("/")
    first = normalized.split("/", 1)[0].lower()
    return first in _CLAUDE_OPERATIONAL_DIRS


def _is_in_claude_worktree(lower_path: str) -> bool:
    return (
        "/.claude/worktrees/" in lower_path
        or lower_path.startswith(".claude/worktrees/")
        or lower_path.endswith("/.claude/worktrees")
        or lower_path == ".claude/worktrees"
    )


def _expand_home_vars(path_text: str) -> str:
    slashed = path_text.replace("\\", "/")
    cfg_dir = _ENV.get("CLAUDE_CONFIG_DIR", "").strip()
    if cfg_dir:
        cfg_match = _CLAUDE_CONFIG_DIR_RE.match(slashed)
        if cfg_match:
            tail = slashed[cfg_match.end() :]
            slashed = cfg_dir.replace("\\", "/").rstrip("/") + (
                ("/" + tail.lstrip("/")) if tail else ""
            )

    if (codex_match := _CODEX_HOME_RE.match(slashed)) and (
        codex_home := config.configured_codex_home(_ENV)
    ):
        slashed = codex_home.as_posix().rstrip("/") + slashed[codex_match.end() :]

    def _lookup_home(var_name: str) -> str:
        if var_name.upper().endswith("USERPROFILE"):
            raw_home = (
                _ENV.get("USERPROFILE") or _ENV.get("HOME") or Path.home().expanduser().as_posix()
            )
        else:
            raw_home = (
                _ENV.get("HOME") or _ENV.get("USERPROFILE") or Path.home().expanduser().as_posix()
            )
        return raw_home.replace("\\", "/").rstrip("/")

    expanded = _HOME_ENV_RE.sub(
        lambda match: _lookup_home(
            match.group("brace") or match.group("dollar") or match.group("pct") or "HOME"
        ),
        slashed,
    )
    if expanded.startswith("~/") or expanded == "~":
        home_tilde = (
            (_ENV.get("HOME") or _ENV.get("USERPROFILE") or os.path.expanduser("~"))
            .replace("\\", "/")
            .rstrip("/")
        )
        return home_tilde + expanded[1:]
    return expanded


def _claude_config_dirs() -> tuple[str, ...]:
    candidates: list[str] = []
    raw_dirs: list[str] = []
    for raw in (str(Path.home()), _ENV.get("HOME", ""), _ENV.get("USERPROFILE", "")):
        if raw:
            raw_dirs.append(raw.replace("\\", "/").rstrip("/") + "/.claude")
    cfg_dir = _ENV.get("CLAUDE_CONFIG_DIR", "").strip()
    if cfg_dir:
        raw_dirs.append(cfg_dir)
    for raw_dir in raw_dirs:
        try:
            resolved = Path(raw_dir).expanduser().resolve().as_posix()
        except OSError:
            resolved = raw_dir.replace("\\", "/").rstrip("/")
        normed = _norm_case(_norm_win_segments(resolved))
        if normed not in candidates:
            candidates.append(normed)
    return tuple(candidates)


def _check_claude_env_target(slashed: str) -> bool:
    for pattern in (_CLAUDE_CONFIG_DIR_RE, _HOME_CLAUDE_RE):
        match = pattern.match(slashed)
        if match:
            subpath = slashed[match.end() :].lstrip("/")
            if not _is_claude_operational_subpath(subpath):
                return True
    return False


def _check_home_global_target(resolved_key: str, posix: str, lexical_key: str) -> bool:
    home_config = _norm_case((Path.home() / ".gemini" / "config").resolve().as_posix())
    if resolved_key == home_config or resolved_key.startswith(home_config + "/"):
        return True
    if "/.gemini/config/" in posix or posix.endswith("/.gemini/config"):
        return True
    for claude_dir in _claude_config_dirs():
        if resolved_key == claude_dir or resolved_key.startswith(claude_dir + "/"):
            subpath = resolved_key[len(claude_dir) :].lstrip("/")
            if not _is_claude_operational_subpath(subpath):
                return True
    for directory in config.codex_home_paths(_ENV):
        codex_dir = _norm_case(_norm_win_segments(directory.as_posix()))
        if any(
            key == codex_dir or key.startswith(codex_dir + "/")
            for key in (resolved_key, lexical_key)
        ):
            return True
    return False


def _matches_dir_prefix(lower: str, names: tuple[str, ...]) -> bool:
    return any(
        lower == name
        or lower.startswith(name + "/")
        or f"/{name}/" in lower
        or lower.endswith(f"/{name}")
        for name in names
    )


def _check_repo_privileged_target(lower: str) -> str | None:
    if _matches_dir_prefix(lower, (".codex",)):
        return "hook" if lower.endswith("/hooks.json") else "codex"
    if lower == ".agents/hooks.json" or lower.endswith("/.agents/hooks.json"):
        return "hook"
    if (
        lower in (".claude/settings.json", ".claude/settings.local.json")
        or lower.endswith("/.claude/settings.json")
        or lower.endswith("/.claude/settings.local.json")
        or fnmatch.fnmatch(lower, ".kiro/hooks/*.json")
    ):
        return "hook"
    if lower in ("harness/core.toml", ".harness/core.toml") or lower.endswith(
        ("/harness/core.toml", "/.harness/core.toml")
    ):
        return "core"
    baseline_paths = ("harness/baseline.json", ".harness/baseline.json", ".harness/projection.json")
    if lower in baseline_paths or lower.endswith(tuple(f"/{path}" for path in baseline_paths)):
        return "baseline"
    if _matches_dir_prefix(lower, (".harness/packs",)):
        return "packs"
    if _matches_dir_prefix(lower, (".harness/policies",)):
        return "policies"
    if _matches_dir_prefix(
        lower, (".claude/rules/core", ".claude/rules/packs", ".claude/rules/policies")
    ):
        return "rules"
    name = lower.rsplit("/", 1)[-1]
    if name.endswith(".json") and "mcp" in name:  # .mcp.json, mcp_config.json, settings/mcp.json
        return "MCP"
    return None


def _check_external_claude_target(rel: str | None, lower: str) -> bool:
    if rel is not None or _is_in_claude_worktree(lower):
        return False
    if not (
        "/.claude/" in lower
        or lower.endswith("/.claude")
        or lower.startswith(".claude/")
        or lower == ".claude"
    ):
        return False
    after_claude = lower.split(".claude/", 1)[1] if ".claude/" in lower else ""
    return not _is_claude_operational_subpath(after_claude)


def _is_privileged_target(raw_path: str, cwd: str, root: Path) -> str | None:
    """Return 'hook' | 'MCP' | 'core' | 'baseline' | 'packs' | 'rules' | 'global', else None."""
    cleaned = raw_path.strip().strip("\"'")
    if not cleaned:
        return None
    slashed = _strip_win32_device_prefix(cleaned.replace("\\", "/"))
    if _check_claude_env_target(slashed):
        return "global"
    posix = _norm_win_segments(_expand_home_vars(slashed))
    candidate = Path(posix)
    if not candidate.is_absolute():
        base = _normalize_input_path(cwd) if cwd else ""
        candidate = Path(base or root) / candidate
    try:
        resolved_posix = candidate.resolve().as_posix()
    except OSError:
        resolved_posix = posix

    resolved_key = _norm_case(_norm_win_segments(resolved_posix))
    lexical_key = _norm_case(_norm_win_segments(Path(os.path.abspath(candidate)).as_posix()))
    if _check_home_global_target(resolved_key, posix, lexical_key):
        return "global"

    # Keep a .codex link protected as a project path even if its target has another name.
    if _matches_dir_prefix(posixpath.normpath(posix).lower(), (".codex",)):
        return "hook" if posix.lower().endswith("/hooks.json") else "codex"

    rel = repo_relative(posix, cwd, root)
    lower = _norm_win_segments(rel or resolved_posix).lower()
    repo_cat = _check_repo_privileged_target(lower)
    if repo_cat is not None:
        return repo_cat
    if _check_external_claude_target(rel, lower):
        return "global"
    return None


def _quoted_subtokens(text: str) -> tuple[str, ...]:
    """Return quoted strings from `text` plus punctuation-trimmed whitespace sub-tokens."""
    tokens: list[str] = []
    for quoted in _QUOTED_TEXT_RE.findall(text):
        tokens.append(quoted)
        for part in quoted.split():
            cleaned = part.strip("()'\"[];,<>")
            if cleaned and cleaned != quoted:
                tokens.append(cleaned)
    return tuple(tokens)


def privileged_config(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 3: keep hooks, core.toml, baseline.json, packs, kit rules, MCP & global human-owned."""
    target_fn = _facade_attr("_is_privileged_target", _is_privileged_target)
    if event.kind == "write":
        for path in event.paths:
            category = target_fn(path, event.cwd, root)
            if category:
                label = _PRIVILEGED_CATEGORY_LABELS[category]
                return (
                    f"modifying {label} (`{path}`) requires the human directly "
                    "(see `docs/adr/` security boundaries)."
                )
    if event.kind == "shell" and event.command:
        import _guards_shell

        protected = _privileged_folders(root)
        if "<<" in event.command:
            for tok in _quoted_subtokens(event.command):
                category = target_fn(tok, event.cwd, root)
                if category:
                    return (
                        f"shell modification targeting privileged {category} configuration "
                        f"(`{tok}`) requires the human directly (see `docs/adr/`)."
                    )
        parse_fn = _facade_attr("_parse_commands", _guards_shell._parse_commands)
        segments = parse_fn(event.command)
        seg_cwds = _guards_shell._segment_cwds(segments, event.cwd or str(root))
        for seg, tracked in zip(segments, seg_cwds, strict=True):
            for base in _guards_shell._guard_bases(event.cwd, tracked, root):
                reason = _privileged_shell_reason(seg, base, root, protected)
                if reason:
                    return reason
    return None


def _is_plugin_script(raw_path: str, cwd: str, root: Path) -> bool:
    """Return True if `raw_path` points to a `.py` file under `~/.gemini/config/plugins/`."""
    cleaned = raw_path.strip().strip("\"'")
    if not cleaned or not cleaned.lower().endswith(".py"):
        return False
    slashed = _strip_win32_device_prefix(cleaned.replace("\\", "/"))
    posix = posixpath.normpath(_norm_win_segments(slashed))
    if "/.gemini/config/plugins/" in _norm_case(posix):
        return True
    candidate = Path(posix)
    if not candidate.is_absolute():
        base = _normalize_input_path(cwd) if cwd else ""
        candidate = Path(base or root) / candidate
    try:
        resolved_posix = candidate.resolve().as_posix()
    except OSError:
        resolved_posix = posix
    plugins_dir = _norm_case((Path.home() / ".gemini" / "config" / "plugins").resolve().as_posix())
    resolved_key = _norm_case(_norm_win_segments(resolved_posix))
    return resolved_key.startswith(plugins_dir + "/")


def _python_privileged_candidates(
    seg: _Segment, args: tuple[str, ...], verb: str, cwd: str, root: Path
) -> tuple[str, ...]:
    parsed_inline = _parse_inline_python(verb, args)
    if parsed_inline is not None:
        has_inline_code, code_str, extra_args = parsed_inline
        inline_targets = _inline_code_targets(verb, args)
        if (
            has_inline_code
            and not seg.redirections
            and not extra_args
            and not inline_targets
            and not _INLINE_SHELL_MUTATION_RE.search(code_str)
            and bool(_INLINE_PYTHON_READONLY_RE.search(code_str))
        ):
            return seg.redirections
        return (
            *seg.redirections,
            *seg.tokens[1:],
            *inline_targets,
            *_quoted_subtokens(code_str),
        )
    pos_idx = next((i for i, a in enumerate(args) if a == "-" or not a.startswith("-")), None)
    if pos_idx is not None and args[pos_idx] == "-":
        return (*seg.redirections, *seg.tokens[1:], *_quoted_subtokens(" ".join(args)))
    if (
        pos_idx is not None
        and "-m" not in args[:pos_idx]
        and _is_plugin_script(args[pos_idx], cwd, root)
    ):
        return (*seg.redirections, *args[pos_idx + 1 :])
    return (*seg.redirections, *seg.tokens[1:])


def _git_privileged_setup(
    seg: _Segment, args: tuple[str, ...], cwd: str, root: Path
) -> tuple[tuple[str, ...] | None, bool, tuple[str, ...]]:
    import _guards_shell

    git_cmd_fn = _facade_attr("_git_command", _guards_shell._git_command)
    sub, git_rest, git_cwd = git_cmd_fn(args, cwd, root)
    if sub == "ls-tree":
        return seg.redirections, False, ()
    allow_git_baseline = (
        not seg.redirections
        and sub in ("add", "checkout", "restore")
        and not any(t == "--output" or t.startswith("--output=") for t in args)
    )
    extra_git: tuple[str, ...] = ()
    if git_cwd != (cwd or str(root)):
        extra_git = tuple(
            _resolve_under(t.strip("\"'"), git_cwd) for t in git_rest if not t.startswith("-")
        )
    return None, allow_git_baseline, extra_git


def _privileged_shell_reason(
    seg: _Segment, cwd: str, root: Path, protected: tuple[str, ...]
) -> str | None:
    import _guards_shell

    cmd_verb_fn = _facade_attr("_command_verb", _guards_shell._command_verb)
    verb, args = cmd_verb_fn(seg.tokens)
    mutating_find = verb == "find" and any(a in _FIND_ACTIONS for a in args)
    targets = None if mutating_find else _guards_shell._write_targets(seg, verb, args, cwd, root)
    if targets is None and verb == "for":
        targets = seg.redirections
    allow_git_baseline = False
    if targets is not None:
        candidates = targets
    else:
        extra_git: tuple[str, ...] = ()
        if verb in ("git", "git.exe"):
            targets, allow_git_baseline, extra_git = _git_privileged_setup(seg, args, cwd, root)
        if targets is not None:
            candidates = targets
        elif _is_python_verb(verb):
            candidates = _python_privileged_candidates(seg, args, verb, cwd, root)
        else:
            candidates = (
                *seg.redirections,
                *seg.tokens[1:],
                *extra_git,
                *_inline_code_targets(verb, args),
            )
    target_fn = _facade_attr("_is_privileged_target", _is_privileged_target)
    for tok in candidates:
        category = target_fn(tok, cwd, root)
        if category == "baseline" and allow_git_baseline:
            continue
        if category:
            return (
                f"shell access/modification targeting privileged {category} configuration "
                f"(`{tok}`) requires the human directly (see `docs/adr/`)."
            )
    return _privileged_folder_or_find_reason(verb, args, mutating_find, cwd, root, protected)


def _privileged_folder_or_find_reason(
    verb: str,
    args: tuple[str, ...],
    mutating_find: bool,
    cwd: str,
    root: Path,
    protected: tuple[str, ...],
) -> str | None:
    import _guards_shell

    pattern = _find_privileged_pattern(args) if mutating_find else None
    if pattern:
        return (
            f"`find -name {pattern}` with -delete/-exec matches privileged hook, MCP or "
            "baseline configuration; the human decides (see `docs/adr/`)."
        )
    eff_cwd = _guards_shell._effective_cwd(verb, args, cwd, root)
    folder = _protected_parent(verb, args, eff_cwd, root, protected)
    if folder:
        return (
            f"removing, moving or overwriting `{folder}` would take hook, MCP or baseline "
            "configuration with it; the human decides (see `docs/adr/`)."
        )
    for tok in _inline_code_targets(verb, args):
        target = _lexical_abs(tok, cwd, root)
        if any(_covers(target, prot) for prot in protected):
            return (
                f"removing, moving or overwriting `{tok}` would take hook, MCP or baseline "
                "configuration with it; the human decides (see `docs/adr/`)."
            )
    return None


def _guarded_basenames() -> tuple[str, ...]:
    return (*_PRIVILEGED_BASENAMES, *(Path(m).name for m in cli.PROTECTED_MODULES))


def _has_glob(token: str) -> bool:
    return any(ch in token for ch in ("*", "?", "["))


def _is_win_switch(tok: str) -> bool:
    return bool(_WIN_SWITCH_RE.match(tok))


def _lexical_abs(token: str, cwd: str, root: Path) -> str:
    """Absolute, normalized POSIX form of `token` without touching the filesystem (globs ok)."""
    text = _normalize_input_path(_expand_home_vars(token.strip("\"'").replace("\\", "/")))
    if not (text.startswith("/") or re.match(r"^[A-Za-z]:", text)):
        base = _normalize_input_path(cwd or str(root)).rstrip("/")
        text = f"{base}/{text}"
    return _norm_case(_norm_win_segments(posixpath.normpath(text)))


def _privileged_folders(root: Path) -> tuple[str, ...]:
    base = _norm_case(root.resolve().as_posix())
    folders = tuple(_norm_case(posixpath.normpath(f"{base}/{p}")) for p in _PRIVILEGED_PARENTS)
    return (
        *folders,
        _norm_case((Path.home() / ".gemini" / "config").resolve().as_posix()),
        *_claude_config_dirs(),
        *(_norm_case(path.as_posix()) for path in config.codex_home_paths(_ENV)),
    )


def _is_source_layout(root: Path) -> bool:
    cfg_mod = _facade_attr("config", config)
    return bool(cfg_mod.detect_layout(root) == cfg_mod.SOURCE_LAYOUT)


def _protected_folders(root: Path) -> tuple[str, ...]:
    base = _norm_case(root.resolve().as_posix())
    parents = (
        (*_PROTECTED_PARENTS, *_SOURCE_PROTECTED_PARENTS)
        if _is_source_layout(root)
        else _PROTECTED_PARENTS
    )
    return tuple(_norm_case(posixpath.normpath(f"{base}/{p}")) for p in parents)


def _covers(target: str, folder: str) -> bool:
    """`target` is `folder`, one of its ancestors, or a glob matching it."""
    prefix = target if target.endswith("/") else target + "/"
    return target == folder or folder.startswith(prefix) or fnmatch.fnmatchcase(folder, target)


def _find_starts_and_names(args: Sequence[str]) -> tuple[list[str], list[str]]:
    starts: list[str] = []
    for tok in args:
        if tok.startswith("-") or tok in ("(", "!", ")"):
            break
        starts.append(tok)
    names = [
        args[i + 1].strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].lower()
        for i, tok in enumerate(args[:-1])
        if tok.lower() in _FIND_NAME_OPTS
    ]
    return starts or ["."], names


def _split_pwsh_list(token: str) -> list[str]:
    """Expand unquoted comma-separated PowerShell `string[]` elements into items."""
    return [part.strip().strip("\"'") for part in token.split(",") if part.strip().strip("\"'")]


def _git_removal_and_destinations(
    args: Sequence[str],
) -> tuple[list[str], list[str], list[str], list[str]]:
    import _guards_shell

    sub, rest = _guards_shell._git_subcommand(args)
    if sub == "rm":
        if "--cached" in rest:
            return [], [], [], []
        files = [a for a in rest if not a.startswith("-")]
        return files, files, [], []
    if sub == "mv":
        files = [a for a in rest if not a.startswith("-")]
        if len(files) >= 2:
            return files[:-1], files[:-1], files[-1:], []
    return [], [], [], []


def _robocopy_removal_and_destinations(
    args: Sequence[str],
) -> tuple[list[str], list[str], list[str], list[str]]:
    paths = [a for a in args if not a.startswith("-") and not _is_win_switch(a)]
    flags = {a.lower() for a in args if _is_win_switch(a)}
    dest = paths[1:2]
    purges = bool(flags & {"/mir", "/purge", "/move"})
    return (dest if purges else []), paths[:1], dest, []


def _pwsh_item_removal_and_destinations(
    verb: str, args: Sequence[str]
) -> tuple[list[str], list[str], list[str], list[str]]:
    explicit_paths: list[str] = []
    explicit_dests: list[str] = []
    filters: list[str] = []
    positional: list[str] = []
    idx = 0
    while idx < len(args):
        tok = args[idx]
        low = tok.lower()
        if low in ("-path", "-literalpath", "-lp") and idx + 1 < len(args):
            explicit_paths.extend(_split_pwsh_list(args[idx + 1]))
            idx += 2
        elif low in ("-destination", "-dest") and idx + 1 < len(args):
            explicit_dests.extend(_split_pwsh_list(args[idx + 1]))
            idx += 2
        elif low in ("-include", "-filter") and idx + 1 < len(args):
            filters.extend(_split_pwsh_list(args[idx + 1]))
            idx += 2
        elif low in ("-exclude", "-newname", "-credential") and idx + 1 < len(args):
            idx += 2
        elif tok.startswith("-"):
            idx += 1
        else:
            positional.extend(_split_pwsh_list(tok))
            idx += 1
    sources, destinations = _resolve_pwsh_src_dest(verb, explicit_paths, explicit_dests, positional)
    removed = sources if verb in _REMOVE_OR_MOVE_VERBS else []
    return removed, sources, destinations, filters


def _resolve_pwsh_src_dest(
    verb: str,
    explicit_paths: list[str],
    explicit_dests: list[str],
    positional: list[str],
) -> tuple[list[str], list[str]]:
    if explicit_dests:
        return [*explicit_paths, *positional], explicit_dests
    if verb in ("move-item", "mi", "copy-item", "cpi"):
        if explicit_paths and positional:
            return explicit_paths, positional[-1:]
        if len(positional) >= 2:
            return positional[:-1], positional[-1:]
    return [*explicit_paths, *positional], []


def _parse_mv_cp_token(tok: str, next_tok: str | None) -> tuple[str | None, str | None, int, bool]:
    """Return `(dest, positional_end, step, stop_opts)` for mv/cp option tokens."""
    if tok == "--":
        return None, None, 1, True
    if tok in ("-t", "--target-directory") and next_tok is not None:
        return next_tok, None, 2, False
    if tok.startswith("--target-directory="):
        return tok.split("=", 1)[1], None, 1, False
    if tok.startswith("-t") and len(tok) > 2:
        return tok[2:], None, 1, False
    if tok in ("-S", "--suffix") and next_tok is not None:
        return None, None, 2, False
    return None, None, 0, False


def _posix_removal_and_destinations(
    verb: str, args: Sequence[str]
) -> tuple[list[str], list[str], list[str], list[str]]:
    skip_win = verb in _WIN_CMD_FILE_VERBS
    supports_target_dir = verb in ("mv", "cp")
    explicit_dests: list[str] = []
    positional: list[str] = []
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if supports_target_dir:
            next_tok = args[idx + 1] if idx + 1 < len(args) else None
            dest, _, step, stop_opts = _parse_mv_cp_token(tok, next_tok)
            if stop_opts:
                positional.extend(args[idx + 1 :])
                break
            if dest is not None:
                explicit_dests.append(dest)
            if step:
                idx += step
                continue
        if tok.startswith("-") or (skip_win and _is_win_switch(tok)):
            idx += 1
            continue
        positional.append(tok)
        idx += 1

    if explicit_dests:
        sources, destinations = positional, explicit_dests
    elif verb in _MOVE_OR_COPY_VERBS and len(positional) >= 2:
        sources, destinations = positional[:-1], positional[-1:]
    elif verb in _REMOVE_OR_MOVE_VERBS:
        sources, destinations = positional, []
    else:
        sources, destinations = [], []
    removed = sources if verb in _REMOVE_OR_MOVE_VERBS else []
    return removed, sources, destinations, []


def _removal_and_destinations(
    verb: str, args: Sequence[str]
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Return `(removed, sources, destinations, filters)` for file mutation commands."""
    if verb in ("git", "git.exe"):
        return _git_removal_and_destinations(args)
    if verb == "robocopy":
        return _robocopy_removal_and_destinations(args)
    if verb in _PWSH_ITEM_VERBS:
        return _pwsh_item_removal_and_destinations(verb, args)
    return _posix_removal_and_destinations(verb, args)


def _is_recursive_transfer(verb: str, args: Sequence[str]) -> bool:
    if verb in ("cp", "mv"):
        return any(
            t in ("--recursive", "--archive")
            or _has_short_flag(t, "r")
            or _has_short_flag(t, "R")
            or _has_short_flag(t, "a")
            for t in args
        )
    if verb in ("copy-item", "cpi", "move-item", "mi"):
        return any(t.lower() in ("-recurse", "-r") for t in args)
    if verb in ("xcopy", "robocopy"):
        return any(t.lower() in ("/s", "/e", "/mir") for t in args)
    return False


_STATIC_GUARDED_FILES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("", (".mcp.json",)),
    (
        ".agents",
        (".agents/hooks.json", ".agents/.mcp.json", ".agents/mcp.json", ".agents/mcp_config.json"),
    ),
    (
        ".claude",
        (
            ".claude/settings.json",
            ".claude/settings.local.json",
            ".claude/.mcp.json",
            ".claude/mcp.json",
            ".claude/mcp_config.json",
        ),
    ),
    (
        ".claude/rules/core",
        (
            ".claude/rules/core/security.md",
            ".claude/rules/core/ai-security.md",
            ".claude/rules/core/behavior.md",
            ".claude/rules/core/testing.md",
        ),
    ),
    ("harness", ("harness/core.toml", "harness/baseline.json")),
    (".harness", (".harness/core.toml", ".harness/baseline.json")),
    ("src/kuara", ("src/kuara/cli.py",)),
)


def _append_dynamic_subpath_files(
    root: Path,
    folders: Sequence[str],
    base: str,
    rel_root: str,
    sentinel_name: str,
    candidates: list[str],
    *,
    recursive: bool,
) -> None:
    if f"{base}/{rel_root}" not in folders:
        return
    candidates.append(f"{base}/{rel_root}/{sentinel_name}")
    target_dir = root / rel_root
    if not target_dir.is_dir() or target_dir.is_symlink():
        return
    if not recursive:
        for entry in sorted(target_dir.iterdir()):
            if entry.is_file() and not entry.is_symlink():
                candidates.append(f"{base}/{rel_root}/{_norm_case(entry.name)}")
        return
    for dirpath, dirnames, filenames in os.walk(target_dir, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not (Path(dirpath) / d).is_symlink())
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        for fname in sorted(filenames):
            candidates.append(f"{base}/{_norm_case(rel_dir)}/{_norm_case(fname)}")


def _append_dynamic_guarded_files(
    root: Path, folders: Sequence[str], base: str, candidates: list[str]
) -> None:
    _append_dynamic_subpath_files(
        root, folders, base, ".claude/rules/packs", "rule.md", candidates, recursive=False
    )
    _append_dynamic_subpath_files(
        root, folders, base, ".claude/rules/policies", "rule.md", candidates, recursive=False
    )
    _append_dynamic_subpath_files(
        root, folders, base, ".harness/packs", "pack.toml", candidates, recursive=True
    )
    _append_dynamic_subpath_files(
        root, folders, base, ".harness/policies", "policy.toml", candidates, recursive=True
    )


def _guarded_files_under(root: Path, folders: Sequence[str]) -> tuple[str, ...]:
    base = _norm_case(root.resolve().as_posix())
    candidates: list[str] = []
    for folder_rel, rel_files in _STATIC_GUARDED_FILES:
        folder_abs = f"{base}/{folder_rel}" if folder_rel else base
        if folder_abs in folders:
            candidates.extend(f"{base}/{rel}" for rel in rel_files)
    _append_dynamic_guarded_files(root, folders, base, candidates)
    for runtime_rel in ("scripts/harness", ".harness/runtime"):
        if f"{base}/{runtime_rel}" in folders:
            candidates.extend(
                f"{base}/{runtime_rel}/{_norm_case(Path(m).name)}" for m in cli.PROTECTED_MODULES
            )
    return tuple(candidates)


def _filter_hits_protected(
    target: str,
    filters: Sequence[str],
    filter_basenames: set[str],
    base: str,
) -> bool:
    if not filters:
        return True
    norm_patterns = [
        p.strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].lower() for p in filters if p
    ]
    if any(fnmatch.fnmatchcase(g.lower(), p) for p in norm_patterns for g in filter_basenames):
        return True
    dotdir_base = f"{base}/.harness"
    if (target == dotdir_base or target.startswith(dotdir_base + "/")) and any(
        p != "config.toml" for p in norm_patterns
    ):
        return True
    claude_kit_roots = (
        f"{base}/.claude",
        f"{base}/.claude/rules",
        f"{base}/.claude/rules/core",
        f"{base}/.claude/rules/packs",
        f"{base}/.claude/rules/policies",
    )
    return target in claude_kit_roots and any(
        p.endswith(".md")
        or fnmatch.fnmatchcase("rule.md", p)
        or fnmatch.fnmatchcase("security.md", p)
        for p in norm_patterns
    )


def _removed_hits_protected(
    removed: Sequence[str],
    filters: Sequence[str],
    filter_basenames: set[str],
    cwd: str,
    root: Path,
    folders: Sequence[str],
    guarded_abs: tuple[str, ...],
    base: str,
    home_cfg: str,
    claude_cfgs: tuple[str, ...],
) -> str | None:
    for tok in removed:
        target = _lexical_abs(tok, cwd, root)
        if any(_covers(target, folder) for folder in folders) and _filter_hits_protected(
            target, filters, filter_basenames, base
        ):
            return tok
        if any(
            hc in folders
            and (
                target == hc
                or (
                    target.startswith(hc + "/")
                    and not _is_claude_operational_subpath(target[len(hc) + 1 :])
                )
            )
            for hc in claude_cfgs
        ):
            return tok
        if _has_glob(target):
            if any(fnmatch.fnmatchcase(g, target) for g in guarded_abs) and _filter_hits_protected(
                target, filters, filter_basenames, base
            ):
                return tok
            if home_cfg in folders and target.startswith(home_cfg + "/"):
                return tok
    return None


def _transfer_brings_guarded(
    verb: str, args: Sequence[str], sources: Sequence[str], guarded: tuple[str, ...]
) -> bool:
    if verb == "robocopy" or _is_recursive_transfer(verb, args):
        return True
    for src in sources:
        cleaned_src = src.strip("\"'")
        if cleaned_src in (".", "..") or cleaned_src.endswith(("/", "\\", "/.", "\\.")):
            return True
        s_name = Path(cleaned_src.replace("\\", "/")).name.lower()
        if any(fnmatch.fnmatchcase(s_name, pattern) for pattern in (*guarded, "*mcp*.json")) or (
            _has_glob(s_name)
            and any(fnmatch.fnmatchcase(g.lower(), s_name) for g in (*guarded, "mcp_config.json"))
        ):
            return True
    return False


def _protected_parent(
    verb: str, args: Sequence[str], cwd: str, root: Path, folders: Sequence[str]
) -> str | None:
    """A removed, moved or overwritten folder that holds privileged or protected files."""
    base = _norm_case(root.resolve().as_posix()).rstrip("/")
    guarded = _guarded_basenames()
    guarded_abs = _guarded_files_under(root, folders)
    home_cfg = _norm_case((Path.home() / ".gemini" / "config").resolve().as_posix())
    claude_cfgs = _claude_config_dirs()
    if verb == "find":
        if not any(a in _FIND_ACTIONS for a in args):
            return None
        starts, filters = _find_starts_and_names(args)
        removed, sources, destinations = starts, [], []
    else:
        removed, sources, destinations, filters = _removal_and_destinations(verb, args)
    filter_basenames = {
        *guarded,
        "x_mcp_x.json",
        *(g.rsplit("/", 1)[-1] for g in guarded_abs),
    }
    hit = _removed_hits_protected(
        removed,
        filters,
        filter_basenames,
        cwd,
        root,
        folders,
        guarded_abs,
        base,
        home_cfg,
        claude_cfgs,
    )
    if hit:
        return hit
    if destinations and _transfer_brings_guarded(verb, args, sources, guarded):
        for tok in destinations:
            target = _lexical_abs(tok, cwd, root)
            if any(target == folder for folder in folders):
                return tok
    return None


def _find_privileged_pattern(args: Sequence[str]) -> str | None:
    """The `-name`/`-path` pattern of a mutating `find` that matches a privileged file name."""
    for index, tok in enumerate(args[:-1]):
        if tok.lower() not in _FIND_NAME_OPTS:
            continue
        pattern = args[index + 1].strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if any(fnmatch.fnmatchcase(name, pattern) for name in _PRIVILEGED_BASENAMES):
            return args[index + 1]
    return None


def _inline_code_targets(verb: str, args: Sequence[str]) -> tuple[str, ...]:
    """Quoted paths and positional args passed to mutating `python -c` invocations."""
    parsed = _parse_inline_python(verb, args)
    if parsed is None:
        return ()
    has_code, code, extra_args = parsed
    if not has_code or not _INLINE_SHELL_MUTATION_RE.search(code):
        return ()
    return (*_QUOTED_TEXT_RE.findall(code), *extra_args)


def _is_protected_script_rel(rel: str | None, *, include_source_cli: bool = False) -> bool:
    if not rel:
        return False
    norm = _norm_case(rel)
    if norm == _norm_case(_SOURCE_CLI_REL):
        return include_source_cli
    return norm in cli.NORMALIZED_PROTECTED or norm.startswith(_RUNTIME_PREFIXES)


def _is_nested_harness_subpackage(rel: str) -> bool:
    norm = _norm_case(rel)
    return any(
        norm.startswith(prefix) and "/" in norm[len(prefix) :] for prefix in _RUNTIME_PREFIXES
    )


def _sed_is_in_place(args: Sequence[str]) -> bool:
    """True when `sed` carries an in-place edit flag (`-i`, `-ni`, `--in-place`)."""
    for tok in args:
        if tok == "--":
            break
        if tok == "--in-place" or tok.startswith("--in-place=") or _has_short_flag(tok, "i"):
            return True
    return False


def _inline_python_touches_protected(
    verb: str, args: tuple[str, ...], cwd: str, root: Path, *, include_source_cli: bool
) -> str | None:
    parsed_inline = _parse_inline_python(verb, args)
    if parsed_inline is None:
        return None
    has_code, code_str, extra_args = parsed_inline
    if not (has_code and _INLINE_SHELL_MUTATION_RE.search(code_str)):
        return None
    inline = " ".join((code_str, *extra_args)) if extra_args else code_str
    base_mods = tuple(
        mod
        for mod in cli.PROTECTED_MODULES
        if include_source_cli or _norm_case(mod) != _norm_case(_SOURCE_CLI_REL)
    )
    protected_mods = (
        (*base_mods, "scripts/harness/check_tamper.py", _SOURCE_CLI_REL)
        if include_source_cli
        else (*base_mods, "scripts/harness/check_tamper.py")
    )
    for mod in protected_mods:
        if Path(mod).name in inline or mod in inline:
            return mod
    inline_norm = _norm_case(inline.replace("\\", "/"))
    for prefix in _RUNTIME_PREFIXES:
        marker = prefix.rstrip("/")
        if marker in inline_norm:
            return marker
    folders = _protected_folders(root)
    for tok in _inline_code_targets(verb, args):
        target = _lexical_abs(tok, cwd, root)
        if any(_covers(target, folder) for folder in folders):
            return tok
    return None


def _git_touches_protected(
    args: tuple[str, ...], cwd: str, root: Path, *, include_source_cli: bool
) -> tuple[bool, str | None, str, Sequence[str]]:
    import _guards_shell

    git_cmd_fn = _facade_attr("_git_command", _guards_shell._git_command)
    sub, rest, git_cwd = git_cmd_fn(args, cwd, root)
    if sub in ("diff", "show", "log"):
        for out in _guards_shell._git_output_targets(sub, rest, git_cwd):
            rel = repo_relative(out, cwd, root)
            if _is_protected_script_rel(rel, include_source_cli=include_source_cli):
                return True, rel, cwd, args
        return True, None, cwd, args
    if sub not in ("restore", "rm", "mv"):
        return True, None, cwd, args
    return False, None, git_cwd, rest


def _args_touch_protected(
    inspect_args: Sequence[str],
    target_cwd: str,
    cwd: str,
    root: Path,
    *,
    include_source_cli: bool,
) -> str | None:
    for tok in inspect_args:
        if tok.startswith("-"):
            continue
        cleaned = tok.strip("\"'")
        normalized = _norm_case(cleaned.replace("\\", "/"))
        resolved_norm = _norm_case(_resolved_str(cleaned, target_cwd, root).replace("\\", "/"))
        for prefix in _RUNTIME_PREFIXES:
            marker = prefix.rstrip("/")
            if marker in normalized or marker in resolved_norm:
                return cleaned
        rel = repo_relative(_resolve_under(cleaned, target_cwd), cwd, root)
        if _is_protected_script_rel(rel, include_source_cli=include_source_cli):
            return rel
    return None


def _touches_protected_module(seg: _Segment, cwd: str, root: Path) -> str | None:
    import _guards_shell

    include_source_cli = _is_source_layout(root)
    cmd_verb_fn = _facade_attr("_command_verb", _guards_shell._command_verb)
    verb, args = cmd_verb_fn(seg.tokens)
    for redir in seg.redirections:
        rel = repo_relative(redir, cwd, root)
        if _is_protected_script_rel(rel, include_source_cli=include_source_cli):
            return rel
    if not verb:
        return None
    inline_hit = _inline_python_touches_protected(
        verb, args, cwd, root, include_source_cli=include_source_cli
    )
    if inline_hit:
        return inline_hit
    json_outs = _guards_shell._json_tool_outfiles(verb, args)
    if json_outs is not None:
        for out in json_outs:
            rel = repo_relative(out, cwd, root)
            if _is_protected_script_rel(rel, include_source_cli=include_source_cli):
                return rel
        return None
    target_cwd = cwd
    inspect_args: Sequence[str] = args
    if verb in ("git", "git.exe"):
        handled, hit, target_cwd, inspect_args = _git_touches_protected(
            args, cwd, root, include_source_cli=include_source_cli
        )
        if handled:
            return hit
    elif verb == "sed":
        if not _sed_is_in_place(args):
            return None
    elif verb not in _MUTATING_FILE_VERBS:
        return None
    return _args_touch_protected(
        inspect_args, target_cwd, cwd, root, include_source_cli=include_source_cli
    )


def _harness_integrity_write(
    event: Event, root: Path, state_dir: Path, now: float | None
) -> str | None:
    cli_rel = _norm_case("scripts/harness/cli.py")
    source_cli_rel = _norm_case(_SOURCE_CLI_REL)
    include_source_cli = _is_source_layout(root)
    dotdir_runtime_prefix = _norm_case(".harness/runtime/")
    resolved_inputs = [_resolved_str(p, event.cwd, root) for p in event.paths]
    for raw, resolved in zip(event.paths, resolved_inputs, strict=True):
        rel = repo_relative(resolved, event.cwd, root)
        if not rel or not _is_protected_script_rel(rel, include_source_cli=include_source_cli):
            continue
        norm_rel = _norm_case(rel)
        if _is_nested_harness_subpackage(rel):
            runtime_dir = (
                ".harness/runtime"
                if norm_rel.startswith(dotdir_runtime_prefix)
                else "scripts/harness"
            )
            return (
                f"refusing write to `{raw}` inside protected `{runtime_dir}/` because "
                "nested subpackages can shadow harness modules."
            )
        if norm_rel.startswith(dotdir_runtime_prefix):
            return (
                f"modifying kit-owned runtime `{raw}` (`{rel}`) requires the human "
                "(see `docs/adr/`)."
            )
        if norm_rel == cli_rel:
            return (
                f"edits to `{raw}` (`scripts/harness/cli.py`) require the human because "
                "cli.py owns harness fail-closed recovery."
            )
        if include_source_cli and norm_rel == source_cli_rel:
            return (
                f"edits to `{raw}` (`src/kuara/cli.py`) require the human because "
                "src/kuara/cli.py owns packaged harness hook/verify dispatch."
            )
        if event.tool in FULL_WRITE_TOOLS and rel.endswith(".py") and event.content:
            try:
                ast.parse(event.content, filename=rel)
            except SyntaxError as exc:
                return (
                    f"refusing full write to protected harness module `{rel}` with invalid "
                    f"Python syntax (line {exc.lineno}: {exc.msg})."
                )
    cli.prepare_integrity_snapshot(
        resolved_inputs,
        event.session_id,
        root=root,
        state_dir=state_dir,
        now=now,
    )
    return None


def _harness_integrity_shell(event: Event, root: Path) -> str | None:
    import _guards_shell

    folders = _protected_folders(root)
    parse_fn = _facade_attr("_parse_commands", _guards_shell._parse_commands)
    cmd_verb_fn = _facade_attr("_command_verb", _guards_shell._command_verb)
    segments = parse_fn(event.command)
    seg_cwds = _guards_shell._segment_cwds(segments, event.cwd or str(root))
    for seg, tracked in zip(segments, seg_cwds, strict=True):
        verb, args = cmd_verb_fn(seg.tokens)
        for base in _guards_shell._guard_bases(event.cwd, tracked, root):
            eff_cwd = _guards_shell._effective_cwd(verb, args, base, root)
            hit = _touches_protected_module(seg, base, root) or _protected_parent(
                verb, args, eff_cwd, root, folders
            )
            if hit:
                return (
                    f"mutating protected harness path `{hit}` from shell is blocked; ask the "
                    "human to review or use verified edits."
                )
    return None


def harness_integrity(
    event: Event,
    root: Path = REPO_ROOT,
    state_dir: Path = cli.STATE_DIR,
    now: float | None = None,
) -> str | None:
    """Guard 9: validate syntax on full writes, protect cli.py and .harness/runtime/, snapshot."""
    if event.kind == "write":
        return _harness_integrity_write(event, root, state_dir, now)
    if event.kind == "shell" and event.command:
        return _harness_integrity_shell(event, root)
    return None


__all__ = [
    "_claude_config_dirs",
    "_covers",
    "_expand_home_vars",
    "_filter_hits_protected",
    "_find_privileged_pattern",
    "_find_starts_and_names",
    "_guarded_basenames",
    "_guarded_files_under",
    "_has_glob",
    "_inline_code_targets",
    "_is_nested_harness_subpackage",
    "_is_plugin_script",
    "_is_privileged_target",
    "_is_protected_script_rel",
    "_is_recursive_transfer",
    "_is_source_layout",
    "_is_win_switch",
    "_lexical_abs",
    "_privileged_folders",
    "_privileged_shell_reason",
    "_protected_folders",
    "_protected_parent",
    "_quoted_subtokens",
    "_removal_and_destinations",
    "_sed_is_in_place",
    "_split_pwsh_list",
    "_touches_protected_module",
    "harness_integrity",
    "privileged_config",
]
