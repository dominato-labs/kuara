"""PreToolUse security and safety guards (stdlib only).

All 9 core guards in `ALL` and 1 confirmation guard in `CONFIRM` (10 total in
`harness/core.toml [controls] required_guards`) operate solely on normalized `Event`
values from `payload.py`:
  1. secret_in_write   block literal secrets or unignored credential files on writes
  2. sensitive_file    block reading/searching sensitive files or ignored paths
  3. privileged_config block agent writes to hooks, core.toml, MCP configs, or ~/.gemini/config/
  4. dangerous_shell   block destructive git, rm, PowerShell, or cmd commands
  5. data_egress       block outbound file uploads, pipes to network clients, scp/rsync uploads
  6. exfil_url         block auto-loading URLs or curl commands carrying encoded payloads
  7. subagent_routing  enforce light model routing and prevent heavy model subagent runaway
  8. git_workflow      protect main/master in the main checkout and in linked worktrees
  9. harness_integrity protect harness scripts, validate Python syntax, snapshot incremental edits
 10. pr_confirmation   (CONFIRM) require explicit human confirmation before creating a Pull Request

`harness_integrity` MUST remain last in `ALL` so blocked calls never create recovery snapshots.
`privileged_config` also keeps blocking hook files of other agents (`.claude/settings*.json`,
`.codex/hooks.json`, `.kiro/hooks/*.json`) as defense in depth when they exist on the machine.

Domain logic is split across flat modules (`_guards_paths.py`, `_guards_shell.py` delegating
tokenizing to `_shell_tokens.py`, `_guards_secrets.py`, `_guards_egress.py`,
`_guards_integrity.py`, `_guards_workflow.py`) and loaded lazily by event kind.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path
from typing import TYPE_CHECKING

import _guards_paths
import cli
import config
from _guards_paths import (
    FULL_WRITE_TOOLS,
    REPO_ROOT,
    _is_windows,
    _normalize_input_path,
    _Segment,
    _strip_win32_device_prefix,
    _worktree_info,
    repo_relative,
)
from payload import Event

if TYPE_CHECKING:
    from _guards_egress import (
        _is_loopback_only_target as _is_loopback_only_target,
    )
    from _guards_egress import (
        _url_host as _url_host,
    )
    from _guards_integrity import (
        _is_privileged_target as _is_privileged_target,
    )
    from _guards_integrity import (
        _privileged_shell_reason as _privileged_shell_reason,
    )
    from _guards_integrity import (
        _removal_and_destinations as _removal_and_destinations,
    )
    from _guards_integrity import (
        _touches_protected_module as _touches_protected_module,
    )
    from _guards_paths import (
        _has_short_flag as _has_short_flag,
    )
    from _guards_paths import (
        _is_python_verb as _is_python_verb,
    )
    from _guards_paths import (
        _linked_worktree_root as _linked_worktree_root,
    )
    from _guards_paths import (
        _norm_case as _norm_case,
    )
    from _guards_paths import (
        _norm_win_segment as _norm_win_segment,
    )
    from _guards_paths import (
        _norm_win_segments as _norm_win_segments,
    )
    from _guards_paths import (
        _parse_inline_python as _parse_inline_python,
    )
    from _guards_paths import (
        _read_git_branch as _read_git_branch,
    )
    from _guards_paths import (
        _resolve_git_dir as _resolve_git_dir,
    )
    from _guards_paths import (
        _resolve_under as _resolve_under,
    )
    from _guards_paths import (
        _resolved_str as _resolved_str,
    )
    from _guards_secrets import (
        _is_loopback_url as _is_loopback_url,
    )
    from _guards_secrets import (
        _is_sensitive_name as _is_sensitive_name,
    )
    from _guards_secrets import (
        _safe_secret_settings as _safe_secret_settings,
    )
    from _guards_secrets import (
        _shell_sensitive_target as _shell_sensitive_target,
    )
    from _guards_secrets import (
        _url_payload_finding as _url_payload_finding,
    )
    from _guards_shell import (
        _cd_literal_target as _cd_literal_target,
    )
    from _guards_shell import (
        _check_git_danger as _check_git_danger,
    )
    from _guards_shell import (
        _command_verb as _command_verb,
    )
    from _guards_shell import (
        _extract_redirections as _extract_redirections,
    )
    from _guards_shell import (
        _git_command as _git_command,
    )
    from _guards_shell import (
        _inline_subshells as _inline_subshells,
    )
    from _guards_shell import (
        _keyword_body as _keyword_body,
    )
    from _guards_shell import (
        _parse_commands as _parse_commands,
    )
    from _guards_shell import (
        _pwsh_scan as _pwsh_scan,
    )
    from _guards_shell import (
        _segment_cwds as _segment_cwds,
    )
    from _guards_shell import (
        _split_top_level as _split_top_level,
    )
    from _guards_shell import (
        _strip_outer_quotes as _strip_outer_quotes,
    )
    from _guards_shell import (
        _tokenize as _tokenize,
    )
    from _guards_shell import (
        _unwrap_wrapper as _unwrap_wrapper,
    )
    from _guards_workflow import (
        _check_git_workflow_push as _check_git_workflow_push,
    )
    from _guards_workflow import (
        _resolve_git_workflow_segments as _resolve_git_workflow_segments,
    )

_PR_MCP_TOOL_SUBSTRINGS = ("create_pull_request", "open_pull_request", "create_pr")


def secret_in_write(
    event: Event, config_path: Path | None = None, root: Path = REPO_ROOT
) -> str | None:
    """Guard 1: block literal secrets on writes, subagents, and in unknown/MCP tool arguments."""
    if event.kind not in ("write", "other", "subagent"):
        return None
    import _guards_secrets

    return _guards_secrets.secret_in_write(event, config_path, root)


def sensitive_file(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 2: block reads/searches on credential files or ignored files."""
    if not event.include_ignored and event.kind not in ("read", "search", "shell"):
        return None
    import _guards_secrets

    return _guards_secrets.sensitive_file(event, root)


def privileged_config(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 3: keep hooks, core.toml, baseline.json, packs, kit rules, MCP & global human-owned."""
    if event.kind == "write" or (event.kind == "shell" and event.command):
        import _guards_integrity

        return _guards_integrity.privileged_config(event, root)
    return None


def dangerous_shell(event: Event) -> str | None:
    """Guard 4: block destructive shell, git, PowerShell, and cmd operations."""
    if event.kind != "shell" or not event.command:
        return None
    import _guards_shell

    return _guards_shell.dangerous_shell(event)


def data_egress(event: Event) -> str | None:
    """Guard 5: block outbound file uploads, piped network sends, and raw sockets."""
    if event.kind != "shell" or not event.command:
        return None
    import _guards_egress

    return _guards_egress.data_egress(event)


def exfil_url(event: Event) -> str | None:
    """Guard 6: block remote markdown/HTML resource embeds or curl calls carrying encoded blobs."""
    if event.kind == "write":
        if not event.content:
            return None
        import _guards_secrets

        return _guards_secrets._exfil_url_write(event.content)
    if event.kind == "shell" and event.command:
        import _guards_egress

        return _guards_egress.exfil_url(event)
    return None


def subagent_routing(event: Event, config_path: Path | None = None) -> str | None:
    """Guard 7: require light models for native subagents, researcher, implementer, and swarm."""
    if event.kind != "subagent" or event.event != "pre":
        return None
    import _guards_workflow

    return _guards_workflow.subagent_routing(event, config_path)


def git_workflow(event: Event, root: Path = REPO_ROOT) -> str | None:
    """Guard 8: protect main/master in the main checkout and in linked worktrees (ADR-0039)."""
    if event.kind == "write":
        worktree_fn = _guards_paths._facade_worktree_info()
        for path in event.paths:
            resolved = _guards_paths._resolved_str(path, event.cwd, root)
            info = worktree_fn(Path(resolved))
            if info is not None and info[2] in _guards_paths._PROTECTED_BRANCHES:
                return (
                    f"edits on branch `{info[2]}` are blocked; switch to a feature branch "
                    "(`git switch -c feat/<slug>`) or a git worktree; see skill "
                    "git-worktree-flow."
                )
        return None
    if event.kind == "shell" and event.command:
        import _guards_workflow

        return _guards_workflow.git_workflow(event, root)
    return None


def harness_integrity(
    event: Event,
    root: Path = REPO_ROOT,
    state_dir: Path = cli.STATE_DIR,
    now: float | None = None,
) -> str | None:
    """Guard 9: validate syntax on full writes, protect cli.py and .harness/runtime/, snapshot."""
    if event.kind == "write" or (event.kind == "shell" and event.command):
        import _guards_integrity

        return _guards_integrity.harness_integrity(event, root=root, state_dir=state_dir, now=now)
    return None


def pr_confirmation(event: Event) -> str | None:
    """Confirm guard: require explicit human confirmation before creating a Pull Request."""
    tool_lower = event.tool.lower()
    if any(marker in tool_lower for marker in _PR_MCP_TOOL_SUBSTRINGS):
        return (
            f"opening a Pull Request via `{event.tool}` requires explicit human confirmation "
            "at the end of the task."
        )
    if event.agent == "codex" or (event.kind == "shell" and event.command):
        import _guards_workflow

        return _guards_workflow.pr_confirmation(event)
    return None


ALL = (
    secret_in_write,
    sensitive_file,
    privileged_config,
    dangerous_shell,
    data_egress,
    exfil_url,
    subagent_routing,
    git_workflow,
    harness_integrity,
)

CONFIRM = (pr_confirmation,)

_MODULE_EXPORTS: dict[str, tuple[str, ...]] = {
    "_guards_paths": (
        "_norm_win_segment",
        "_norm_win_segments",
        "_resolve_git_dir",
        "_linked_worktree_root",
        "_read_git_branch",
        "_norm_case",
        "_has_short_flag",
        "_resolve_under",
        "_resolved_str",
        "_is_python_verb",
        "_parse_inline_python",
    ),
    "_guards_shell": (
        "_split_top_level",
        "_tokenize",
        "_extract_redirections",
        "_inline_subshells",
        "_strip_outer_quotes",
        "_raw_tail_args",
        "_unwrap_wrapper",
        "_pwsh_scan",
        "_segment_verb",
        "_starts_with_posix_shell",
        "_is_windows_verb",
        "_parse_commands",
        "_keyword_body",
        "_split_param_values",
        "_ungroup",
        "_command_verb",
        "_check_git_danger",
        "_check_git_danger_config",
        "_is_safe_rm_rf_target",
        "_rm_rf_targets_all_safe",
        "_is_pwsh_remove_param_token",
        "_has_pwsh_recurse_and_force",
        "_git_command",
        "_cd_literal_target",
        "_segment_cwds",
        "_guard_bases",
        "_git_subcommand",
        "_effective_cwd",
        "_git_output_targets",
        "_json_tool_outfiles",
        "_write_targets",
    ),
    "_guards_secrets": (
        "_safe_secret_settings",
        "_stat_signature",
        "_secret_watched_paths",
        "_evict_secret_cache",
        "_is_sensitive_name",
        "_shell_sensitive_target",
        "_url_payload_finding",
        "_is_loopback_url",
        "_url_host",
    ),
    "_guards_egress": (
        "_is_remote_rsync_or_scp",
        "_is_loopback_host",
        "_collect_pwsh_targets",
        "_parse_curl_short_value_opt",
        "_collect_curl_targets",
        "_is_loopback_only_target",
        "_curl_has_file_upload",
        "_wget_upload",
        "_is_node_verb",
        "_parse_inline_node",
        "_inline_targets_all_loopback",
        "_inline_http_egress",
        "_curl_write_method",
        "_curl_has_upload_flag",
        "_curl_upload",
        "_pwsh_param",
        "_pwsh_web_upload",
    ),
    "_guards_integrity": (
        "_expand_home_vars",
        "_claude_config_dirs",
        "_is_privileged_target",
        "_quoted_subtokens",
        "_is_plugin_script",
        "_privileged_shell_reason",
        "_guarded_basenames",
        "_has_glob",
        "_is_win_switch",
        "_lexical_abs",
        "_privileged_folders",
        "_is_source_layout",
        "_protected_folders",
        "_covers",
        "_find_starts_and_names",
        "_split_pwsh_list",
        "_removal_and_destinations",
        "_is_recursive_transfer",
        "_guarded_files_under",
        "_filter_hits_protected",
        "_protected_parent",
        "_find_privileged_pattern",
        "_inline_code_targets",
        "_is_protected_script_rel",
        "_is_nested_harness_subpackage",
        "_sed_is_in_place",
        "_touches_protected_module",
    ),
    "_guards_workflow": (
        "_subagent_model_tokens",
        "_is_heavy_model",
        "_is_light_claude",
        "_is_light_antigravity",
        "_is_light_swarm_model",
        "_is_protected_ref",
        "_push_positional_args",
        "_check_git_workflow_push",
        "_is_ff_only_sync",
        "_resolve_git_workflow_segments",
        "_has_dynamic_git_dash_c",
        "_check_history_target",
        "_switches_to_protected",
    ),
}

_LAZY_EXPORTS: dict[str, str] = {
    sym: mod_name for mod_name, symbols in _MODULE_EXPORTS.items() for sym in symbols
}


def __getattr__(name: str) -> object:
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is not None:
        mod = importlib.import_module(module_name)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ALL",
    "CONFIRM",
    "FULL_WRITE_TOOLS",
    "REPO_ROOT",
    "_Segment",
    "_is_windows",
    "_normalize_input_path",
    "_strip_win32_device_prefix",
    "_worktree_info",
    "cli",
    "config",
    "dangerous_shell",
    "data_egress",
    "exfil_url",
    "git_workflow",
    "harness_integrity",
    "os",
    "pr_confirmation",
    "privileged_config",
    "repo_relative",
    "secret_in_write",
    "sensitive_file",
    "subagent_routing",
]
