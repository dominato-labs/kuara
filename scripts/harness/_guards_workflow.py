"""Subagent model routing, git workflow protection, and PR confirmation guards (stdlib only)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import config
from _guards_paths import (
    _DYNAMIC_PATH_CHARS,
    _PROTECTED_BRANCHES,
    _UNRESOLVED_CWD,
    REPO_ROOT,
    _facade_attr,
    _facade_worktree_info,
    _normalize_input_path,
    _resolved_str,
    _Segment,
)
from _guards_shell import (
    _GIT_GLOBAL_VALUE_OPTS,
    _command_verb,
    _git_command,
    _parse_commands,
    _segment_cwds,
)
from payload import Event

_CLAUDE_SUBAGENT_TOOLS = frozenset({"agent", "task"})
_CLAUDE_NATIVE_TYPES = frozenset({"general-purpose", "explore", "plan", "claude"})
_ANTIGRAVITY_NATIVE_TYPES = frozenset({"self", "research"})
_SWARM_READONLY_ACTIONS = frozenset({"status", "models", "title", "kill"})

_GIT_PUSH_VALUE_OPTS = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
_HISTORY_SUBCOMMANDS = frozenset({"merge", "pull", "rebase", "cherry-pick", "revert", "am"})
_HISTORY_EXIT_FLAGS = frozenset({"--abort", "--quit"})
_FF_ONLY_CONFLICTING_FLAGS = frozenset({"--no-ff", "--ff", "--rebase", "-r", "--squash"})
_STATIC_VAR_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$")
_VAR_REF_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_PR_MCP_TOOL_SUBSTRINGS = ("create_pull_request", "open_pull_request", "create_pr")


def _subagent_model_tokens(raw_model: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", raw_model.lower()))


def _is_heavy_model(
    raw_model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> bool:
    if raw_model.strip().lower() == "inherit":
        return True
    return bool(tokens & frozenset(routing.heavy_model_tokens))


def _is_light_claude(
    raw_model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> bool:
    if not raw_model or _is_heavy_model(raw_model, tokens, routing):
        return False
    return bool(tokens & frozenset(routing.light_claude_tokens))


def _is_light_antigravity(
    raw_model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> bool:
    cleaned = raw_model.strip().lower()
    if (
        not cleaned
        or _is_heavy_model(raw_model, tokens, routing)
        or (tokens & frozenset(routing.heavy_swarm_tokens))
    ):
        return False
    return cleaned in frozenset(routing.light_antigravity_models) or bool(
        tokens & frozenset(routing.light_antigravity_tokens)
    )


def _is_light_swarm_model(
    raw_model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> bool:
    cleaned = raw_model.strip().lower()
    if (
        not cleaned
        or _is_heavy_model(raw_model, tokens, routing)
        or (tokens & frozenset(routing.heavy_swarm_tokens))
    ):
        return False
    if cleaned in frozenset(routing.light_antigravity_models):
        return True
    if tokens & frozenset(routing.light_swarm_unconditional_tokens):
        return True
    if tokens & frozenset(routing.light_swarm_tiered_tokens):
        return bool(tokens & frozenset(routing.light_swarm_allowed_tiers))
    return False


def _check_swarm_routing(
    event: Event, raw_model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> str | None:
    action = (event.action or "").strip().lower()
    if action in _SWARM_READONLY_ACTIONS:
        return None
    if not _is_light_swarm_model(raw_model, tokens, routing):
        act = event.action or "unspecified"
        return (
            f"swarm action `{act}` requires an explicit light model "
            "(e.g. gemini-helium-medium, gemini-helium-low, "
            "gemini-4-hydrogen-medium, gemini-4-hydrogen-low, "
            "claude-sonnet-5-5-medium, or flash)."
        )
    return None


def _check_claude_subagent_routing(
    event: Event,
    stype: str,
    raw_model: str,
    tokens: set[str],
    routing: config.SubagentRoutingConfig,
) -> str | None:
    if stype == "explore" and not raw_model:
        return None
    if stype in _CLAUDE_NATIVE_TYPES and not _is_light_claude(raw_model, tokens, routing):
        return (
            f"native subagent `{event.subagent_type}` needs an explicit light model "
            "(sonnet or haiku); or use the implementer / researcher subagents."
        )
    return None


def _check_antigravity_subagent_routing(
    event: Event,
    stype: str,
    raw_model: str,
    tokens: set[str],
    routing: config.SubagentRoutingConfig,
) -> str | None:
    if stype in _ANTIGRAVITY_NATIVE_TYPES:
        if not _is_light_antigravity(raw_model, tokens, routing):
            return (
                f"native subagent `{event.subagent_type}` needs an explicit light model "
                "(flash, flash_lite, or gemini-helium-low/medium/high); "
                "or use the implementer / researcher subagents."
            )
        return None
    if stype == "researcher":
        if not _is_light_antigravity(raw_model, tokens, routing):
            return (
                "subagent `researcher` requires an explicit light model "
                "(flash, flash_lite, or gemini-helium-low/medium/high)."
            )
        return None
    if stype == "implementer":
        if not (
            _is_light_antigravity(raw_model, tokens, routing) or raw_model.lower() == "inherit"
        ):
            return (
                "subagent `implementer` requires an explicit model "
                "(flash, flash_lite, gemini-helium-low/medium/high, "
                "or inherit for tier escalation)."
            )
        return None
    return None


_CODEX_LIGHT_ROLES = frozenset({"researcher", "explorer", "explore"})
_CODEX_HIGH_COST = frozenset({"astra", "xhigh", "max", "ultra"})
_CODEX_LIGHT_EFFORTS = frozenset({"", "low", "medium", "high"})


def _check_codex_subagent_routing(
    event: Event, role: str, model: str, tokens: set[str], routing: config.SubagentRoutingConfig
) -> str | None:
    effort = event.reasoning_effort.strip().lower()
    costly = bool(tokens & _CODEX_HIGH_COST)
    if role in _CODEX_LIGHT_ROLES:
        light = (role == "researcher" and not model) or bool(
            tokens.intersection(routing.light_codex_tokens)
        )
        if (
            costly
            or not light
            or _is_heavy_model(model, tokens, routing)
            or effort not in _CODEX_LIGHT_EFFORTS
        ):
            return (
                f"Codex subagent {role} requires a light model (Luna, Terra, Sol or Mini) "
                "and reasoning effort up to high."
            )
    if (
        role == "implementer"
        and model
        and model.lower() != "inherit"
        and (costly or "sol" not in tokens or _is_heavy_model(model, tokens, routing))
    ):
        return "Codex implementer requires Sol or inheritance of the parent model."
    return None


def subagent_routing(event: Event, config_path: Path | None = None) -> str | None:
    """Guard 7: require light models for native subagents, researcher, implementer, and swarm."""
    if event.kind != "subagent" or event.event != "pre":
        return None

    cfg_mod = _facade_attr("config", config)
    try:
        routing = cfg_mod.load_subagent_routing(config_path)
    except (config.ConfigError, OSError) as exc:
        return f"invalid subagent_routing configuration: {exc}"

    tool = (event.tool or "").strip().lower()
    stype = (event.subagent_type or "").strip().lower()
    raw_model = (event.model or "").strip()
    tokens = _subagent_model_tokens(raw_model)

    if tool == "swarm":
        return _check_swarm_routing(event, raw_model, tokens, routing)
    if not event.subagent_type:
        return f"subagent tool `{event.tool}` requires a subagent type."
    if event.agent == "codex":
        return _check_codex_subagent_routing(event, stype, raw_model, tokens, routing)
    if tool in _CLAUDE_SUBAGENT_TOOLS:
        return _check_claude_subagent_routing(event, stype, raw_model, tokens, routing)
    if tool == "invoke_subagent":
        return _check_antigravity_subagent_routing(event, stype, raw_model, tokens, routing)
    return None


def _is_protected_ref(ref: str) -> bool:
    cleaned = ref.strip()
    if cleaned.startswith("refs/heads/"):
        cleaned = cleaned[len("refs/heads/") :]
    return cleaned in _PROTECTED_BRANCHES


def _push_positional_args(rest: Sequence[str]) -> list[str]:
    positional: list[str] = []
    idx = 0
    stop_flags = False
    while idx < len(rest):
        tok = rest[idx]
        if not stop_flags and tok == "--":
            stop_flags = True
            idx += 1
            continue
        if not stop_flags and tok in _GIT_PUSH_VALUE_OPTS and idx + 1 < len(rest):
            idx += 2
            continue
        if not stop_flags and tok.startswith("-"):
            idx += 1
            continue
        positional.append(tok)
        idx += 1
    return positional


def _check_git_workflow_push(rest: Sequence[str], target_dir: Path) -> str | None:
    positional = _push_positional_args(rest)
    refspecs = positional[1:] if len(positional) >= 2 else []
    info = _facade_worktree_info()(target_dir)

    if len(positional) == 1 and _is_protected_ref(positional[0]):
        return f"pushing `{positional[0]}` directly is blocked; push a feature branch instead."

    for refspec in refspecs:
        cleaned = refspec.lstrip("+")
        if ":" in cleaned:
            src, _, dst = cleaned.partition(":")
            parts: tuple[str, ...] = (src, dst)
        else:
            parts = (cleaned,)
        for part in parts:
            if _is_protected_ref(part):
                return (
                    f"pushing to or from protected branch `{part}` is blocked; push a feature "
                    "branch instead."
                )
        if parts[0] == "HEAD" and info is not None and info[2] in _PROTECTED_BRANCHES:
            return (
                f"pushing `HEAD` from protected branch `{info[2]}` is blocked; switch to a "
                "feature branch."
            )

    if not refspecs and info is not None and info[2] in _PROTECTED_BRANCHES:
        return f"pushing from protected branch `{info[2]}` is blocked; switch to a feature branch."
    return None


def _is_ff_only_sync(sub: str, rest: Sequence[str]) -> bool:
    """True when `git pull`/`merge` has `--ff-only` before `--` with no conflicting flags/`$`."""
    if sub not in ("pull", "merge") or any("$" in tok or "`" in tok for tok in rest):
        return False
    has_ff_only = False
    for tok in rest:
        if tok == "--":
            break
        if tok == "--ff-only":
            has_ff_only = True
        elif tok in _FF_ONLY_CONFLICTING_FLAGS or tok.startswith("--rebase="):
            return False
    return has_ff_only


def _strip_matching_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _subst_static_vars(token: str, env_vars: dict[str, str]) -> str:
    if "$" not in token or not env_vars:
        return token

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2)
        if name in env_vars:
            return env_vars[name]
        return match.group(0)

    return _VAR_REF_RE.sub(_replace, token)


def _record_static_assignment(name: str, raw_value: str, env_vars: dict[str, str]) -> None:
    cleaned = _subst_static_vars(_strip_matching_quotes(raw_value), env_vars)
    if not cleaned or any(ch in _DYNAMIC_PATH_CHARS for ch in cleaned):
        env_vars.pop(name, None)
    else:
        env_vars[name] = cleaned


def _extract_segment_assignment(tokens: tuple[str, ...]) -> tuple[str, str] | None:
    if len(tokens) == 1:
        match = _STATIC_VAR_ASSIGN_RE.match(tokens[0])
        return (match.group(1), match.group(2)) if match else None
    if len(tokens) == 2 and tokens[0] == "export":
        match = _STATIC_VAR_ASSIGN_RE.match(tokens[1])
        return (match.group(1), match.group(2)) if match else None
    if len(tokens) == 3 and tokens[0].startswith("$") and tokens[1] == "=":
        var_name = tokens[0][1:]
        return (var_name, tokens[2]) if var_name.isidentifier() else None
    return None


def _resolve_git_workflow_segments(segments: Sequence[_Segment]) -> list[_Segment]:
    """Substitute static literal variable assignments (e.g. `WT=/path/to/wt`) across segments."""
    env_vars: dict[str, str] = {}
    resolved: list[_Segment] = []
    for seg in segments:
        tokens = seg.tokens
        assigned = _extract_segment_assignment(tokens)
        if assigned is not None:
            _record_static_assignment(assigned[0], assigned[1], env_vars)
            resolved.append(seg)
            continue
        local_env = dict(env_vars)
        for tok in tokens:
            match = _STATIC_VAR_ASSIGN_RE.match(tok)
            if not match:
                break
            _record_static_assignment(match.group(1), match.group(2), local_env)
        new_tokens = tuple(_subst_static_vars(tok, local_env) for tok in tokens)
        if new_tokens == tokens:
            resolved.append(seg)
        else:
            resolved.append(
                _Segment(
                    tokens=new_tokens,
                    raw_tokens=seg.raw_tokens,
                    redirections=seg.redirections,
                    piped_in=seg.piped_in,
                    piped_out=seg.piped_out,
                    background=seg.background,
                    scope=seg.scope,
                    conditional=seg.conditional,
                    deferred=seg.deferred,
                )
            )
    return resolved


def _has_dynamic_git_dash_c(args: Sequence[str]) -> bool:
    """True when `git -C <dir>` uses an unresolved variable or subshell."""
    index = 0
    while index < len(args):
        tok = args[index]
        if tok == "-C" and index + 1 < len(args):
            target = args[index + 1].strip("\"'")
            if any(ch in _DYNAMIC_PATH_CHARS for ch in target):
                return True
            index += 2
        elif tok.startswith("-C") and len(tok) > 2:
            target = tok[2:].strip("\"'")
            if any(ch in _DYNAMIC_PATH_CHARS for ch in target):
                return True
            index += 1
        elif tok in _GIT_GLOBAL_VALUE_OPTS:
            index += 2
        elif tok.startswith("-"):
            index += 1
        else:
            break
    return False


def _check_history_target(sub: str, target_dir: Path) -> str | None:
    """Apply the commit policy (non-protected branch) to a commit or history command."""
    info = _facade_worktree_info()(target_dir)
    if info is None or info[2] not in _PROTECTED_BRANCHES:
        return None
    hint = "switch to a feature branch (`git switch -c feat/<slug>`) or a git worktree."
    if sub == "commit":
        return f"commits on branch `{info[2]}` are blocked; {hint}"
    return f"`git {sub}` on branch `{info[2]}` is blocked; {hint}"


def _switches_to_protected(sub: str, rest: Sequence[str]) -> bool:
    """True when `git switch`/`git checkout` may leave HEAD on main/master (fail closed)."""
    if sub not in ("switch", "checkout"):
        return False
    for tok in rest:
        if tok == "--":
            break
        if tok == "-" or "$" in tok or "`" in tok or _is_protected_ref(tok):
            return True
    return False


def _check_git_workflow_write(event: Event, root: Path) -> str | None:
    worktree_fn = _facade_worktree_info()
    for path in event.paths:
        resolved = _resolved_str(path, event.cwd, root)
        info = worktree_fn(Path(resolved))
        if info is not None and info[2] in _PROTECTED_BRANCHES:
            return (
                f"edits on branch `{info[2]}` are blocked; switch to a feature branch "
                "(`git switch -c feat/<slug>`) or a git worktree; see skill "
                "git-worktree-flow."
            )
    return None


def _check_git_workflow_segment(
    seg: _Segment, seg_cwd: str | None, root: Path, switched: bool
) -> tuple[bool, str | None]:
    cmd_verb_fn = _facade_attr("_command_verb", _command_verb)
    git_cmd_fn = _facade_attr("_git_command", _git_command)
    verb, args = cmd_verb_fn(seg.tokens)
    if verb not in ("git", "git.exe"):
        return switched, None
    sub, rest, git_cwd = git_cmd_fn(args, seg_cwd or _UNRESOLVED_CWD, root)
    if _has_dynamic_git_dash_c(args):
        git_cwd = _UNRESOLVED_CWD
    if _switches_to_protected(sub, rest):
        return True, None
    if sub in _HISTORY_SUBCOMMANDS and rest and set(rest) <= _HISTORY_EXIT_FLAGS:
        return switched, None
    is_mutating_git = sub in ("commit", "push") or sub in _HISTORY_SUBCOMMANDS
    if switched and is_mutating_git:
        return switched, (
            f"`git {sub}` after switching to a protected or unresolved branch in the "
            "same command line is blocked; commit and push from a feature branch."
        )
    if is_mutating_git and git_cwd.startswith(_UNRESOLVED_CWD):
        return switched, (
            f"cannot resolve the directory of `git {sub}` statically (an earlier `cd` "
            "uses a variable, subshell, `~`, `-`, or runs inside a group, pipeline or "
            "background job); run it from the checkout or with an absolute `git -C`."
        )
    target_dir = Path(_normalize_input_path(git_cwd))
    if sub == "commit" or sub in _HISTORY_SUBCOMMANDS:
        if sub in _HISTORY_SUBCOMMANDS and _is_ff_only_sync(sub, rest):
            return switched, None
        return switched, _check_history_target(sub, target_dir)
    if sub == "push":
        return switched, _check_git_workflow_push(rest, target_dir)
    return switched, None


def git_workflow(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 8: protect main/master in the main checkout and in linked worktrees (ADR-0039)."""
    if event.kind == "write":
        return _check_git_workflow_write(event, root)
    if event.kind == "shell" and event.command:
        parse_fn = _facade_attr("_parse_commands", _parse_commands)
        segments = _resolve_git_workflow_segments(parse_fn(event.command))
        seg_cwds = _segment_cwds(segments, event.cwd or str(root))
        switched = False
        for seg, seg_cwd in zip(segments, seg_cwds, strict=True):
            switched, reason = _check_git_workflow_segment(seg, seg_cwd, root, switched)
            if reason:
                return reason
    return None


def _gh_pr_positionals(args: tuple[str, ...]) -> list[str]:
    """Read the command words ahead of arguments (the global repo selector takes a value)."""
    words: list[str] = []
    rest = iter(args)
    for arg in rest:
        if arg in ("-r", "--repo"):
            next(rest, None)
        elif not arg.startswith("-"):
            words.append(arg)
            if len(words) == 2:
                break
    return words


def _check_pr_shell_segment(seg: _Segment, *, codex: bool = False) -> str | None:
    cmd_verb_fn = _facade_attr("_command_verb", _command_verb)
    verb, args = cmd_verb_fn(seg.tokens)
    if not verb:
        return None
    verb_lower = verb.lower()
    args_lower = tuple(a.lower() for a in args)
    if verb_lower in ("gh", "gh.exe"):
        positional = (
            _gh_pr_positionals(args_lower)
            if codex
            else [a for a in args_lower if not a.startswith("-")]
        )
        if codex and positional[:2] == ["pr", "merge"]:
            return "Merging a Pull Request requires explicit human confirmation."
        if len(positional) >= 2 and positional[0] == "pr" and positional[1] == "create":
            return (
                "`gh pr create` opens a Pull Request; ask the human for explicit "
                "confirmation first."
            )
    all_tokens = (verb_lower, *args_lower)
    if (
        any(tok.endswith("pr_via_rest_api.py") for tok in all_tokens)
        and "--request-approval" not in args_lower
    ):
        return (
            "`pr_via_rest_api.py` opens a Pull Request; run with `--request-approval` "
            "or obtain explicit human confirmation first."
        )
    if any(tok.endswith("watch_worktree.py") for tok in all_tokens) and "publish" in args_lower:
        return (
            "`watch_worktree.py publish` pushes and opens a Draft PR; confirm with the human first."
        )
    return None


def pr_confirmation(event: Event) -> str | None:
    """Require explicit confirmation for PR creation and Codex PR merges."""
    tool_lower = event.tool.lower()
    codex = event.agent == "codex"
    if codex and tool_lower.endswith(("__merge_pull_request", "__merge_pr")):
        return "Merging a Pull Request via MCP requires explicit human confirmation."
    if any(marker in tool_lower for marker in _PR_MCP_TOOL_SUBSTRINGS):
        return (
            f"opening a Pull Request via `{event.tool}` requires explicit human confirmation "
            "at the end of the task."
        )
    if event.kind == "shell" and event.command:
        parse_fn = _facade_attr("_parse_commands", _parse_commands)
        for seg in parse_fn(event.command):
            reason = _check_pr_shell_segment(seg, codex=codex)
            if reason:
                return reason
    return None


__all__ = [
    "_check_git_workflow_push",
    "_check_history_target",
    "_has_dynamic_git_dash_c",
    "_is_ff_only_sync",
    "_is_heavy_model",
    "_is_light_antigravity",
    "_is_light_claude",
    "_is_light_swarm_model",
    "_is_protected_ref",
    "_push_positional_args",
    "_resolve_git_workflow_segments",
    "_subagent_model_tokens",
    "_switches_to_protected",
    "git_workflow",
    "pr_confirmation",
    "subagent_routing",
]
