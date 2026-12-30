"""Shell parsing, working-directory tracking, and dangerous shell guard (stdlib only)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import _shell_tokens
from _guards_paths import (
    _DYNAMIC_PATH_CHARS,
    REPO_ROOT,
    _has_short_flag,
    _is_python_verb,
    _os_name,
    _resolve_under,
    _Segment,
)
from payload import Event

_RUNNER_SHELLS = frozenset({"sh", "bash", "bash.exe", "zsh", "dash", "ksh"})
_RUNNER_PWSH = frozenset({"pwsh", "pwsh.exe", "powershell", "powershell.exe"})
_EVAL_VERBS = frozenset({"eval", "iex", "invoke-expression"})
_START_PROCESS_VERBS = frozenset({"start-process", "saps", "start"})
# `-Method:Post`; the name part has no dot or slash, so URLs and paths are never split.
_PWSH_COLON_PARAM_RE = re.compile(r"^(-[A-Za-z][A-Za-z0-9]*):(.+)$")
_WIN_SWITCH_RE = re.compile(r"^/-?[A-Za-z]{1,16}(?::.*)?$")
_WIN_CMD_FILE_VERBS = frozenset(
    {"copy", "move", "xcopy", "del", "erase", "rd", "rmdir", "ren", "rename", "robocopy"}
)
_FIND_ACTIONS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir"})
_FIND_NAME_OPTS = frozenset({"-name", "-iname", "-path", "-ipath", "-wholename"})
_RUNNER_CMD = frozenset({"cmd", "cmd.exe"})
_READ_ONLY_CMDS = frozenset(
    {
        "cat",
        "head",
        "tail",
        "less",
        "more",
        "get-content",
        "gc",
        "type",
        "ls",
        "dir",
        "find",
        "rg",
        "grep",
        "ag",
        "ack",
        "pytest",
        "ruff",
        "pyright",
        "echo",
        "printf",
        "write-output",
        "get-childitem",
        "gci",
        "test-path",
        "get-item",
        "gi",
    }
)
_SEARCH_CMDS = frozenset({"rg", "grep", "ag", "ack", "egrep", "fgrep"})
_PROSE_CMDS = frozenset({"echo", "printf", "write-output", "write-host"})
_PWSH_WEB_CMDS = frozenset({"invoke-webrequest", "invoke-restmethod", "iwr", "irm"})
# Commands that only read their file arguments; for them only output redirections can write.
_READ_ONLY_INSPECTORS = frozenset({"jq", "wc", "select-string", "sls", "findstr", "diff", "fc"})
_GIT_READ_SUBCOMMANDS = frozenset(
    {"diff", "log", "show", "status", "blame", "grep", "ls-files", "cat-file", "rev-parse"}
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
_WINDOWS_SYNTAX_WRAPPERS = (
    _RUNNER_CMD | _RUNNER_PWSH | _START_PROCESS_VERBS | frozenset({"iex", "invoke-expression"})
)
_WINDOWS_SYNTAX_VERBS = (
    _WINDOWS_SYNTAX_WRAPPERS
    | _WIN_CMD_FILE_VERBS
    | _PWSH_ITEM_VERBS
    | _PWSH_WEB_CMDS
    | frozenset(
        {
            "type",
            "dir",
            "findstr",
            "fc",
            "get-content",
            "gc",
            "set-content",
            "sc",
            "add-content",
            "ac",
            "clear-content",
            "clc",
            "out-file",
            "select-string",
            "sls",
            "write-output",
            "write-host",
            "invoke-command",
            "icm",
            "set-location",
            "sl",
            "push-location",
            "pop-location",
        }
    )
)
_GIT_GLOBAL_VALUE_OPTS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
_POSIX_ONLY_SHELLS = _RUNNER_SHELLS - {"bash.exe"}

# Subcommands whose `--no-verify` skips hooks, mapped to options that consume the next token.
_GIT_NO_VERIFY_VALUE_OPTS: dict[str, frozenset[str]] = {
    "commit": frozenset({"-m", "-F", "-C", "-c", "--message", "--file"}),
    "push": frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"}),
    "merge": frozenset(
        {"-m", "-F", "--file", "-s", "--strategy", "-X", "--strategy-option", "--into-name"}
    ),
    "pull": frozenset({"-s", "--strategy", "-X", "--strategy-option"}),
    "rebase": frozenset({"-s", "--strategy", "-X", "--strategy-option", "--onto", "-x", "--exec"}),
    "am": frozenset({"--patch-format", "--resolvemsg"}),
}
_GIT_CONFIG_WRITE_FLAGS = frozenset(
    {
        "--unset",
        "--unset-all",
        "--add",
        "--replace-all",
        "--edit",
        "-e",
        "--rename-section",
        "--remove-section",
    }
)
_GIT_CONFIG_READ_FLAGS = frozenset(
    {
        "--get",
        "--get-all",
        "--get-regexp",
        "--get-urlmatch",
        "--list",
        "-l",
        "--get-color",
        "--get-colorbool",
    }
)
_SAFE_CACHE_DIR_NAMES = frozenset({".pytest_cache", "__pycache__", ".ruff_cache", ".mypy_cache"})
_PWSH_REMOVE_ITEM_VERBS = frozenset(
    {"remove-item", "ri", "rm", "rm.exe", "rmdir", "rd", "del", "erase"}
)
_CD_VERBS = frozenset({"cd", "chdir", "pushd", "set-location", "sl", "push-location"})
_PUSHD_VERBS = frozenset({"pushd", "push-location"})
_POPD_VERBS = frozenset({"popd", "pop-location"})
_PWSH_LOCATION_PATH_PARAMS = frozenset({"-path", "-literalpath", "-lp", "-pspath"})
_PWSH_LOCATION_VALUE_PARAMS = frozenset({"-stackname"})


def _split_top_level(
    command: str, *, windows_syntax: bool = False
) -> list[tuple[str, bool, bool, bool]]:
    """Split into (segment_text, piped_in, piped_out, background) respecting quotes."""
    posix_mode = _os_name() != "nt" and not windows_syntax
    return [
        (seg.text, seg.piped_in, seg.piped_out, seg.background)
        for seg in _shell_tokens.split_top_level(
            command,
            windows_syntax=windows_syntax,
            posix_mode=posix_mode,
            respect_subshells=False,
        )
    ]


def _tokenize(segment: str, *, windows_syntax: bool = False) -> tuple[list[str], list[str]]:
    """Return (tokens, raw_tokens) surviving unbalanced quotes safely."""
    posix_mode = _os_name() != "nt" and not windows_syntax
    return _shell_tokens.tokenize_with_raw(
        segment, windows_syntax=windows_syntax, posix_mode=posix_mode
    )


def _extract_redirections(tokens: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Separate redirection targets (`<file`, `3> file`, `*> file`, `&> file`) from args."""
    args, redirs = _shell_tokens.extract_redirections(tokens)
    return tuple(args), tuple(redirs)


def _inline_subshells(segment: str, *, windows_syntax: bool = False) -> list[str]:
    """Extract commands embedded in backticks or $(...) outside single quotes."""
    posix_mode = _os_name() != "nt" and not windows_syntax
    return _shell_tokens.extract_subshells(
        segment,
        windows_syntax=windows_syntax,
        posix_mode=posix_mode,
        skip_ps_interp="dotted",
    )


def _strip_outer_quotes(text: str) -> str:
    return _shell_tokens.strip_outer_quotes(text)


def _raw_tail_args(raw_tokens: Sequence[str], *, split_params: bool = True) -> list[str]:
    """Return raw post-verb tokens without redirections, leading env assigns, or grouping."""
    return _shell_tokens.raw_tail_args(raw_tokens, split_params=split_params)


def _unwrap_wrapper(seg: _Segment) -> str | None:
    """If `seg` executes an inner shell script or command via a wrapper, return the inner text."""
    return _shell_tokens.unwrap_wrapper_command(
        seg.tokens, seg.raw_tokens, posix_mode=(_os_name() != "nt")
    )


def _pwsh_scan(rest: Sequence[str]) -> tuple[str | None, bool]:
    """Return `(inner_command, uses_encoded_command)` while respecting outer host flags only."""
    return _shell_tokens.pwsh_scan(rest)


def _keyword_body(seg_text: str, verb: str, raw_tokens: Sequence[str]) -> tuple[str | None, str]:
    """Command text a compound command runs in this segment, and its kind."""
    return _shell_tokens.extract_keyword_body(seg_text, verb, raw_tokens)


def _split_param_values(tokens: Sequence[str]) -> list[str]:
    """PowerShell `-Param:Value` becomes `-Param`, `Value` so every guard sees both parts."""
    return _shell_tokens.split_param_values(tokens)


def _ungroup(tokens: Sequence[str]) -> tuple[str, ...]:
    """Drop scriptblock/grouping delimiters so `& { rm -rf x }` is inspected as `rm -rf x`."""
    return _shell_tokens.ungroup_tokens(tokens)


def _command_verb(tokens: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    return _shell_tokens.split_command_verb(tokens)


def _segment_verb(raw_tokens: Sequence[str]) -> str:
    cleaned_tokens = [tok.strip("\"'") for tok in raw_tokens]
    ungrouped = _ungroup(cleaned_tokens)
    verb, _args = _shell_tokens.split_command_verb(ungrouped)
    return verb


def _starts_with_posix_shell(command: str) -> bool:
    _, raw_tokens = _tokenize(command, windows_syntax=True)
    return _segment_verb(raw_tokens) in _POSIX_ONLY_SHELLS


def _is_windows_verb(verb: str) -> bool:
    return verb in _WINDOWS_SYNTAX_VERBS or verb.endswith((".exe", ".bat", ".cmd", ".ps1"))


def _expand_nested_segment(
    seg_text: str,
    seg: _Segment,
    raw_verb: str,
    raw_tokens: Sequence[str],
    effective_piped_in: bool,
    depth: int,
    *,
    windows_syntax: bool,
    uses_windows_syntax: bool,
    scope: tuple[int, ...],
    ids: list[int],
    conditional: bool,
    deferred: bool,
) -> list[_Segment]:
    nested: list[_Segment] = []

    def _next_scope() -> tuple[int, ...]:
        ids[0] += 1
        return (*scope, ids[0])

    body, body_kind = _keyword_body(seg_text, raw_verb, raw_tokens)
    if body:
        nested.extend(
            _parse_commands(
                body,
                piped_in=effective_piped_in,
                depth=depth + 1,
                windows_syntax=windows_syntax,
                scope=scope,
                scope_ids=ids,
                conditional=conditional or body_kind != "plain",
                deferred=deferred or body_kind == "function",
            )
        )
    for inline in _inline_subshells(seg_text, windows_syntax=uses_windows_syntax):
        nested.extend(
            _parse_commands(
                inline,
                piped_in=False,
                depth=depth + 1,
                windows_syntax=uses_windows_syntax,
                scope=_next_scope(),
                scope_ids=ids,
                conditional=conditional,
                deferred=deferred,
            )
        )
    unwrapped = _unwrap_wrapper(seg)
    if unwrapped:
        child_windows = (
            uses_windows_syntax
            and (windows_syntax or raw_verb in _WINDOWS_SYNTAX_WRAPPERS)
            and not (_os_name() != "nt" and _starts_with_posix_shell(unwrapped))
        )
        nested.extend(
            _parse_commands(
                unwrapped,
                piped_in=effective_piped_in,
                depth=depth + 1,
                windows_syntax=child_windows,
                scope=_next_scope(),
                scope_ids=ids,
                conditional=conditional,
                deferred=deferred,
            )
        )
    return nested


def _parse_commands(
    command: str,
    piped_in: bool = False,
    depth: int = 0,
    *,
    windows_syntax: bool = False,
    scope: tuple[int, ...] = (),
    scope_ids: list[int] | None = None,
    conditional: bool = False,
    deferred: bool = False,
) -> list[_Segment]:
    if not command or depth > 5:
        return []
    ids = scope_ids if scope_ids is not None else [0]
    result: list[_Segment] = []
    for seg_text, seg_piped_in, seg_piped_out, seg_background in _split_top_level(
        command, windows_syntax=windows_syntax
    ):
        effective_piped_in = piped_in or seg_piped_in
        tokens, raw_tokens = _tokenize(seg_text, windows_syntax=windows_syntax)
        raw_verb = _segment_verb(raw_tokens)
        uses_windows_syntax = windows_syntax or _is_windows_verb(raw_verb)
        if not windows_syntax and _os_name() != "nt" and uses_windows_syntax:
            if len(_split_top_level(seg_text, windows_syntax=True)) > 1:
                result.extend(
                    _parse_commands(
                        seg_text,
                        piped_in=effective_piped_in,
                        depth=depth + 1,
                        windows_syntax=True,
                        scope=scope,
                        scope_ids=ids,
                        conditional=conditional,
                        deferred=deferred,
                    )
                )
                continue
            tokens, raw_tokens = _tokenize(seg_text, windows_syntax=True)
        clean_args, redirs = _extract_redirections(_ungroup(_split_param_values(tokens)))
        seg = _Segment(
            clean_args,
            tuple(raw_tokens),
            redirs,
            effective_piped_in,
            seg_piped_out,
            seg_background,
            scope,
            conditional,
            deferred,
        )
        if seg.tokens or seg.redirections:
            result.append(seg)
        result.extend(
            _expand_nested_segment(
                seg_text,
                seg,
                raw_verb,
                raw_tokens,
                effective_piped_in,
                depth,
                windows_syntax=windows_syntax,
                uses_windows_syntax=uses_windows_syntax,
                scope=scope,
                ids=ids,
                conditional=conditional,
                deferred=deferred,
            )
        )
    return result


def _parse_git_global_opts(args: tuple[str, ...]) -> tuple[str | None, int]:
    """Scan git global options; return `(hookspath_error, subcommand_index)`."""
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "-c" and i + 1 < len(args):
            if "hookspath" in args[i + 1].lower():
                return (
                    "`git -c core.hooksPath=...` bypasses repository hooks; run with active hooks.",
                    i,
                )
            i += 2
            continue
        if tok in _GIT_GLOBAL_VALUE_OPTS:
            i += 2
            continue
        if tok.startswith("-"):
            if tok.startswith("-c") and "hookspath" in tok.lower():
                return "`git -c core.hooksPath=...` bypasses repository hooks.", i
            i += 1
            continue
        break
    return None, i


def _check_git_no_verify(sub: str, rest: tuple[str, ...]) -> str | None:
    value_opts = _GIT_NO_VERIFY_VALUE_OPTS.get(sub)
    if value_opts is None:
        return None
    skip = False
    for tok in rest:
        if skip:
            skip = False
            continue
        if tok == "--":
            break
        if tok in value_opts:
            skip = True
            continue
        # git accepts unambiguous long-option prefixes (`--no-verif`); `-n` is the same
        # flag only for `commit` (in `push` it is `--dry-run`, in `merge`/`rebase` `--no-stat`).
        if (tok.startswith("--no-veri") and "--no-verify".startswith(tok)) or (
            sub == "commit" and _has_short_flag(tok, "n")
        ):
            return f"`git {sub} --no-verify` bypasses git hooks."
    return None


def _check_git_push_danger(rest: tuple[str, ...]) -> str | None:
    for tok in rest:
        if tok in ("-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror"):
            return (
                "`git push` with force/mirror flags can overwrite remote history; "
                "confirm with human."
            )
        if _has_short_flag(tok, "f"):
            return (
                f"`git push {tok}` performs a force push; ask the human before rewriting "
                "remote history."
            )
        if not tok.startswith("-") and tok.startswith(("+", ":")):
            return f"`git push` refspec `{tok}` rewrites/deletes remote refs; confirm with human."
        if tok == "--delete" or _has_short_flag(tok, "d"):
            return "`git push --delete` deletes remote refs; confirm with the human first."
    return None


def _check_git_branch_danger(rest: tuple[str, ...]) -> str | None:
    has_delete = any(t == "--delete" or _has_short_flag(t, "d") for t in rest)
    has_capital_d = any(_has_short_flag(t, "D") for t in rest)
    has_force = has_capital_d or any(t == "--force" or _has_short_flag(t, "f") for t in rest)
    if has_force and (has_delete or has_capital_d):
        return "`git branch -D` force-deletes unmerged branches; use lowercase `-d` or ask human."
    return None


def _check_git_danger_config(rest: Sequence[str]) -> str | None:
    if any(t in _GIT_CONFIG_WRITE_FLAGS for t in rest):
        return "modifying git config (`git config` write) requires explicit human approval."
    if any(t in _GIT_CONFIG_READ_FLAGS for t in rest):
        return None
    positional = [t for t in rest if not t.startswith("-")]
    if len(positional) >= 2:
        return "modifying git config (`git config` assignment) requires explicit human approval."
    return None


def _check_git_danger(args: tuple[str, ...]) -> str | None:
    err, idx = _parse_git_global_opts(args)
    if err:
        return err
    if idx >= len(args):
        return None
    sub = args[idx]
    rest = args[idx + 1 :]

    no_verify_err = _check_git_no_verify(sub, rest)
    if no_verify_err:
        return no_verify_err
    if sub == "push":
        return _check_git_push_danger(rest)
    if sub == "reset" and "--hard" in rest:
        return "`git reset --hard` discards uncommitted work irreversibly."
    if sub == "clean":
        has_force = any(t == "--force" or _has_short_flag(t, "f") for t in rest)
        has_dry_run = any(t == "--dry-run" or _has_short_flag(t, "n") for t in rest)
        if has_force and not has_dry_run:
            return (
                "`git clean` with force deletes untracked files irreversibly; run `-n` dry-run "
                "instead."
            )
    if sub == "branch":
        return _check_git_branch_danger(rest)
    if sub == "config":
        return _check_git_danger_config(rest)
    return None


def _is_safe_rm_rf_target(target: str) -> bool:
    """True only for explicit cache directories or subdirectories inside `scratch/`."""
    cleaned = target.strip("\"'").replace("\\", "/").rstrip("/")
    if not cleaned or any(ch in _DYNAMIC_PATH_CHARS for ch in cleaned):
        return False
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if not parts or ".." in parts:
        return False
    return parts[-1] in _SAFE_CACHE_DIR_NAMES or "scratch" in parts[:-1]


def _rm_rf_targets_all_safe(args: Sequence[str]) -> bool:
    """True when `rm -rf` has at least one target and every target is a safe cache/scratch path."""
    targets: list[str] = []
    after_dash_dash = False
    for tok in args:
        if not after_dash_dash and tok == "--":
            after_dash_dash = True
            continue
        if not after_dash_dash and tok.startswith("-"):
            continue
        targets.append(tok)
    return bool(targets) and all(_is_safe_rm_rf_target(t) for t in targets)


def _is_pwsh_remove_param_token(raw_tok: str) -> bool:
    tok = _strip_outer_quotes(raw_tok)
    raw_name, sep, _ = tok.lower().partition(":")
    if sep and raw_name.startswith("-"):
        return True
    if len(raw_name) >= 3 and raw_name.startswith("-r") and "-recurse".startswith(raw_name):
        return True
    if len(raw_name) >= 3 and raw_name.startswith("-f") and "-force".startswith(raw_name):
        return True
    return len(raw_name) >= 3 and raw_name.startswith("-fi") and "-filter".startswith(raw_name)


def _has_pwsh_recurse_and_force(raw_args: Sequence[str]) -> bool:
    has_rec = False
    has_force = False
    for raw_tok in raw_args:
        tok = _strip_outer_quotes(raw_tok)
        if tok == "--":
            break
        raw_name, sep, raw_val = tok.lower().partition(":")
        if sep and raw_val.strip("\"'") in ("$false", "false", "0"):
            continue
        if raw_name.startswith("-r") and "-recurse".startswith(raw_name):
            has_rec = True
        if len(raw_name) >= 3 and raw_name.startswith("-f") and "-force".startswith(raw_name):
            has_force = True
    return has_rec and has_force


def _check_rm_danger(verb: str, args: tuple[str, ...], raw_args: list[str]) -> str | None:
    if verb not in ("rm", "rm.exe"):
        return None
    posix_tokens = [_strip_outer_quotes(t) for t in raw_args if not _is_pwsh_remove_param_token(t)]
    has_rec = any(
        t == "--recursive" or _has_short_flag(t, "r") or _has_short_flag(t, "R")
        for t in posix_tokens
    )
    has_force = any(t == "--force" or _has_short_flag(t, "f") for t in posix_tokens)
    if has_rec and has_force and not _rm_rf_targets_all_safe(args):
        return "`rm -rf` deletes directory trees without confirmation."
    return None


def _check_pwsh_remove_danger(verb: str, raw_args: list[str]) -> str | None:
    if verb not in _PWSH_REMOVE_ITEM_VERBS or not _has_pwsh_recurse_and_force(raw_args):
        return None
    cleaned_raw = [_strip_outer_quotes(t) for t in raw_args]
    has_pwsh_filter = any(t.lower().startswith(("-fi", "-inc", "-exc")) for t in cleaned_raw)
    if verb in ("rm", "rm.exe") and not has_pwsh_filter and _rm_rf_targets_all_safe(cleaned_raw):
        return None
    return "`Remove-Item -Recurse -Force` deletes directory trees without confirmation."


def _check_cmd_del_danger(verb: str, args: tuple[str, ...]) -> str | None:
    if verb not in ("rd", "rd.exe", "rmdir", "rmdir.exe", "del", "del.exe", "erase", "erase.exe"):
        return None
    switches: set[str] = set()
    for tok in args:
        low = tok.lower()
        if low.startswith("/"):
            for part in low.split("/"):
                if part:
                    switches.add(f"/{part}")
    if "/s" in switches and "/q" in switches:
        return f"`{verb} /s /q` deletes directory trees silently."
    return None


def _check_segment_danger(seg: _Segment) -> str | None:
    verb, args = _command_verb(seg.tokens)
    if not verb:
        return None
    if verb in ("git", "git.exe"):
        git_reason = _check_git_danger(args)
        if git_reason:
            return git_reason
    raw_args = _raw_tail_args(seg.raw_tokens, split_params=False)
    for reason in (
        _check_rm_danger(verb, args, raw_args),
        _check_pwsh_remove_danger(verb, raw_args),
        _check_cmd_del_danger(verb, args),
    ):
        if reason:
            return reason
    if verb in _RUNNER_PWSH and _pwsh_scan(args)[1]:
        return (
            f"`{verb} -EncodedCommand` hides the command from the guards and from review; "
            "run the plain command instead."
        )
    return None


def dangerous_shell(event: Event) -> str | None:
    """Guard 4: block destructive shell, git, PowerShell, and cmd operations."""
    if event.kind != "shell" or not event.command:
        return None
    for seg in _parse_commands(event.command):
        reason = _check_segment_danger(seg)
        if reason:
            return reason
    return None


def _git_command(
    args: Sequence[str], cwd: str = "", root: Path = REPO_ROOT
) -> tuple[str, tuple[str, ...], str]:
    """Return `(subcommand, rest, effective_cwd)` honoring `git -C <dir>`."""
    effective_cwd = cwd or str(root)
    index = 0
    while index < len(args):
        tok = args[index]
        if tok == "-C" and index + 1 < len(args):
            effective_cwd = _resolve_under(args[index + 1].strip("\"'"), effective_cwd)
            index += 2
        elif tok.startswith("-C") and len(tok) > 2:
            effective_cwd = _resolve_under(tok[2:].strip("\"'"), effective_cwd)
            index += 1
        elif tok in _GIT_GLOBAL_VALUE_OPTS:
            index += 2
        elif tok.startswith("-"):
            index += 1
        else:
            return tok, tuple(args[index + 1 :]), effective_cwd
    return "", (), effective_cwd


def _cd_literal_target(args: Sequence[str]) -> str | None:
    """Return the single static `cd`/`Set-Location` target, or None when not resolvable."""
    positional: list[str] = []
    idx = 0
    while idx < len(args):
        tok = args[idx]
        lowered = tok.lower()
        if lowered in _PWSH_LOCATION_PATH_PARAMS:
            positional.extend(args[idx + 1 : idx + 2])
            idx += 2
            continue
        if lowered in _PWSH_LOCATION_VALUE_PARAMS:
            idx += 2
            continue
        if tok == "--":
            positional.extend(args[idx + 1 :])
            break
        if (tok.startswith("-") and tok != "-") or lowered == "/d":
            idx += 1
            continue
        positional.append(tok)
        idx += 1
    if len(positional) != 1:
        return None
    target = positional[0].strip("\"'")
    if not target or target == "-" or target.startswith("~"):
        return None
    if any(ch in _DYNAMIC_PATH_CHARS for ch in target):
        return None
    return target


def _ensure_scope_dir(
    dirs: dict[tuple[int, ...], str | None], scope: tuple[int, ...]
) -> str | None:
    if scope not in dirs:
        parent = scope[:-1]
        while parent not in dirs:
            parent = parent[:-1]
        dirs[scope] = dirs[parent]
    return dirs[scope]


def _resolve_next_cd_dir(
    verb: str,
    args: tuple[str, ...],
    current: str | None,
    stack: list[str | None],
    seg: _Segment,
    depth: int,
) -> str | None:
    if verb in _POPD_VERBS:
        new_dir = stack.pop() if stack else None
    else:
        target = _cd_literal_target(args)
        new_dir = (
            _resolve_under(target, current) if target is not None and current is not None else None
        )
        if verb in _PUSHD_VERBS:
            stack.append(current)
    if (
        depth > 0
        or seg.piped_in
        or seg.piped_out
        or seg.background
        or seg.conditional
        or seg.deferred
    ):
        return None
    return new_dir


def _segment_cwds(segments: Sequence[_Segment], cwd: str) -> list[str | None]:
    """Directory each segment runs in after earlier `cd`/`pushd`/`Set-Location` in the chain.

    `None` means the directory cannot be resolved statically: a `cd` to a variable, subshell,
    `~` or `-`, a `popd` without a matching `pushd`, or a `cd` whose effect may not persist
    (inside `( ... )`, a pipeline or a background job). A `cd` inside a nested shell
    (`bash -c`, `$(...)`) is tracked in its own scope and makes the enclosing chain unresolved.
    """
    dirs: dict[tuple[int, ...], str | None] = {(): cwd}
    stacks: dict[tuple[int, ...], list[str | None]] = {}
    group_depth: dict[tuple[int, ...], int] = {}
    result: list[str | None] = []
    for seg in segments:
        scope = seg.scope
        current = _ensure_scope_dir(dirs, scope)
        result.append(None if seg.deferred else current)
        raw = seg.raw_tokens
        depth = group_depth.get(scope, 0)
        if raw and raw[0].startswith("("):
            depth += len(raw[0]) - len(raw[0].lstrip("("))
        verb, args = _command_verb(seg.tokens)
        if verb in _CD_VERBS or verb in _POPD_VERBS:
            stack = stacks.setdefault(scope, [])
            dirs[scope] = _resolve_next_cd_dir(verb, args, current, stack, seg, depth)
            for level in range(len(scope)):
                dirs[scope[:level]] = None
        if raw and depth > 0 and raw[-1].endswith(")"):
            depth = max(0, depth - (len(raw[-1]) - len(raw[-1].rstrip(")"))))
        group_depth[scope] = depth
    return result


def _guard_bases(cwd: str, tracked: str | None, root: Path) -> tuple[str, ...]:
    """Event cwd plus the chain-tracked directory, so a `cd` never hides a target."""
    if tracked is None or tracked == (cwd or str(root)):
        return (cwd,)
    return (cwd, tracked)


def _git_subcommand(args: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    sub, rest, _ = _git_command(args)
    return sub, rest


def _effective_cwd(verb: str, args: Sequence[str], cwd: str, root: Path) -> str:
    if verb in ("git", "git.exe"):
        _, _, git_cwd = _git_command(args, cwd, root)
        return git_cwd
    return cwd


def _git_output_targets(sub: str, rest: Sequence[str], git_cwd: str = "") -> list[str]:
    outputs: list[str] = []
    accept_short_o = sub in ("diff", "show")
    idx = 0
    while idx < len(rest):
        tok = rest[idx]
        if tok.startswith("--output="):
            outputs.append(tok.split("=", 1)[1])
        elif (tok == "--output" or (accept_short_o and tok == "-o")) and idx + 1 < len(rest):
            outputs.append(rest[idx + 1])
            idx += 2
            continue
        elif accept_short_o and tok.startswith("-o") and len(tok) > 2:
            outputs.append(tok[2:])
        idx += 1
    if not git_cwd:
        return outputs
    return [_resolve_under(out.strip("\"'"), git_cwd) for out in outputs]


def _json_tool_outfiles(verb: str, args: Sequence[str]) -> tuple[str, ...] | None:
    """Return `python -m json.tool` output file targets, or None for other commands."""
    if not _is_python_verb(verb) or list(args[:2]) != ["-m", "json.tool"]:
        return None
    positional: list[str] = []
    idx = 2
    stop_flags = False
    while idx < len(args):
        tok = args[idx]
        if not stop_flags and tok == "--":
            stop_flags = True
        elif not stop_flags and tok == "--indent":
            idx += 2
            continue
        elif not stop_flags and tok.startswith("-") and tok != "-":
            pass
        else:
            positional.append(tok)
        idx += 1
    return tuple(positional[1:])


def _write_targets(
    seg: _Segment, verb: str, args: Sequence[str], cwd: str = "", root: Path = REPO_ROOT
) -> tuple[str, ...] | None:
    """Tokens a known read-only command may write; None means "inspect every token"."""
    if verb in _READ_ONLY_CMDS or verb in _READ_ONLY_INSPECTORS:
        return seg.redirections
    if verb in ("git", "git.exe"):
        sub, rest, git_cwd = _git_command(args, cwd, root)
        if sub == "grep" and any(t.startswith(("-O", "--open-files-in-pager")) for t in rest):
            return None
        if sub in _GIT_READ_SUBCOMMANDS:
            return (*seg.redirections, *_git_output_targets(sub, rest, git_cwd))
    json_outs = _json_tool_outfiles(verb, args)
    if json_outs is not None:
        return (*seg.redirections, *json_outs)
    return None


__all__ = [
    "_GIT_GLOBAL_VALUE_OPTS",
    "_PWSH_COLON_PARAM_RE",
    "_PWSH_WEB_CMDS",
    "_cd_literal_target",
    "_check_git_danger",
    "_check_git_danger_config",
    "_command_verb",
    "_effective_cwd",
    "_extract_redirections",
    "_git_command",
    "_git_output_targets",
    "_git_subcommand",
    "_guard_bases",
    "_has_pwsh_recurse_and_force",
    "_inline_subshells",
    "_is_pwsh_remove_param_token",
    "_is_safe_rm_rf_target",
    "_is_windows_verb",
    "_json_tool_outfiles",
    "_keyword_body",
    "_parse_commands",
    "_pwsh_scan",
    "_raw_tail_args",
    "_rm_rf_targets_all_safe",
    "_segment_cwds",
    "_segment_verb",
    "_split_param_values",
    "_split_top_level",
    "_starts_with_posix_shell",
    "_strip_outer_quotes",
    "_tokenize",
    "_ungroup",
    "_unwrap_wrapper",
    "_write_targets",
    "dangerous_shell",
]
