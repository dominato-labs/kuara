"""Normalize Google Antigravity hook payloads (2.0, CLI, IDE) into a single Event (stdlib only).

For `pre` events the parser fails closed: unreadable JSON, missing tool name, or a known
write/read/shell tool missing its target raises PayloadError so the dispatcher denies the call.
Unknown/MCP tools are classified only when evidence exists (name hint plus path or command).
`post` tolerates payloads without `toolCall` (observed in Antigravity IDE).
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from typing import cast

AGENTS = ("antigravity", "claude", "codex")
EVENTS = (
    "pre",
    "post",
    "pre-invocation",
    "post-invocation",
    "stop",
    "session-start",
    "pre-compact",
    "instructions-loaded",
)

KNOWN_KINDS: dict[str, str] = {
    "Write": "write",
    "Edit": "write",
    "MultiEdit": "write",
    "NotebookEdit": "write",
    "write_to_file": "write",
    "write_file": "write",
    "replace_file_content": "write",
    "multi_replace_file_content": "write",
    "edit_file": "write",
    "Read": "read",
    "view_file": "read",
    "view_file_outline": "read",
    "view_code_item": "read",
    "list_dir": "read",
    "read_file": "read",
    "read_resource": "read",
    "Bash": "shell",
    "PowerShell": "shell",
    "run_command": "shell",
    "send_command_input": "shell",
    "Grep": "search",
    "Glob": "search",
    "grep_search": "search",
    "find_by_name": "search",
    "list_resources": "search",
    "invoke_subagent": "subagent",
    "swarm": "subagent",
    "Agent": "subagent",
    "Task": "subagent",
    "update_steps": "other",
    "update_focus": "other",
    "manage_task": "other",
    "manage_subagents": "other",
    "ask_question": "other",
    "swarm_wait": "other",
    "read_board": "other",
}
_CODEX_KINDS = {
    "apply_patch": "write",
    "exec_command": "shell",
    "shell": "shell",
    "spawn_agent": "subagent",
    "followup_task": "subagent",
    "send_input": "subagent",
}
_PATCH_HEADERS = ("*** Add File:", "*** Update File:", "*** Delete File:")
_MOVE_HEADER = "*** Move to:"
SHELL_HINT = re.compile(r"bash|shell|pwsh|powershell|command|exec|terminal", re.IGNORECASE)
WRITE_HINT = re.compile(r"write|replace|append|delete|edit|patch|move|rename|relocate", re.I)
READ_HINT = re.compile(r"read|view|open|list_dir", re.IGNORECASE)

PATH_KEYS = (
    "TargetFile",
    "AbsolutePath",
    "AbsolutePaths",
    "DirectoryPath",
    "File",
    "Path",
    "Uri",
    "targetFile",
    "filePath",
    "file_path",
    "notebook_path",
    "path",
    "paths",
    "sourcePath",
    "destinationPath",
)
CONTENT_KEYS = frozenset(
    {
        "CodeContent",
        "ReplacementContent",
        "Content",
        "Replacement",
        "content",
        "text",
        "new_str",
        "newStr",
        "new_string",
        "new_source",
    }
)
EXCLUDED_DIFF_KEYS = frozenset({"TargetContent", "Target", "old_string", "oldStr", "old_str"})
SEARCH_KEYS = (
    "SearchPath",
    "SearchDirectory",
    "DirectoryPath",
    "Includes",
    "path",
    "glob",
    "includePattern",
)
SEARCH_PATTERN_KEYS = {"find_by_name": "Pattern", "grep_search": "Query"}
COMMAND_KEYS = ("CommandLine", "command", "cmd", "Input")


class PayloadError(ValueError):
    """The hook payload cannot be understood safely."""


@dataclass(frozen=True, slots=True)
class Event:
    agent: str
    event: str
    tool: str = ""
    kind: str = "other"  # write | read | shell | search | subagent | other
    paths: tuple[str, ...] = ()
    content: str = ""
    command: str = ""
    session_id: str = ""
    continuation_active: bool = False
    termination_reason: str = ""
    cwd: str = ""
    include_ignored: bool = False
    subagent_type: str = ""
    model: str = ""
    action: str = ""
    fully_idle: bool = True
    file_path: str = ""
    memory_type: str = ""
    load_reason: str = ""
    compact_trigger: str = ""
    session_source: str = ""
    reasoning_effort: str = ""


def _obj(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _first_str(mapping: dict[str, object], *keys: str) -> str:
    for key in keys:
        val = _str(mapping.get(key))
        if val:
            return val
    return ""


def _paths(args: dict[str, object]) -> tuple[str, ...]:
    found: list[str] = []
    for key in PATH_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value:
            found.append(value)
        elif isinstance(value, list):
            found.extend(v for v in cast(list[object], value) if isinstance(v, str) and v)
    return tuple(dict.fromkeys(found))


def _contents(value: object) -> Iterator[str]:
    """Collect newly written strings at any depth, ignoring pre-edit TargetContent text."""
    if isinstance(value, dict):
        for key, item in cast(dict[str, object], value).items():
            if key in EXCLUDED_DIFF_KEYS:
                continue
            if key in CONTENT_KEYS and isinstance(item, str):
                yield item
            else:
                yield from _contents(item)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            yield from _contents(item)


def _all_strings(value: object) -> Iterator[str]:
    """Every string leaf of an unknown tool's arguments, so guards can scan it for secrets.

    Unlike `_contents`, no key is skipped: `TargetContent`/`old_string` only mean "pre-edit text"
    for the known write tools, while an unknown tool may send any of its arguments elsewhere.
    """
    if isinstance(value, str):
        if value:
            yield value
    elif isinstance(value, dict):
        for item in cast(dict[str, object], value).values():
            yield from _all_strings(item)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            yield from _all_strings(item)


def _command(args: dict[str, object]) -> str:
    for key in COMMAND_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, list):
            return shlex.join(v for v in cast(list[object], value) if isinstance(v, str))
    return ""


def _search_targets(tool: str, args: dict[str, object]) -> tuple[str, ...]:
    pattern_key = SEARCH_PATTERN_KEYS.get(tool, "")
    keys = (*SEARCH_KEYS, pattern_key) if pattern_key else SEARCH_KEYS
    found: list[str] = []
    for key in keys:
        value = args.get(key)
        if isinstance(value, str) and value:
            found.append(value)
        elif isinstance(value, list):
            found.extend(v for v in cast(list[object], value) if isinstance(v, str) and v)
    return tuple(dict.fromkeys(found))


def _classify(tool: str, paths: tuple[str, ...], command: str) -> str:
    if tool in KNOWN_KINDS:
        return KNOWN_KINDS[tool]
    if command and SHELL_HINT.search(tool):
        return "shell"
    if paths and WRITE_HINT.search(tool):
        return "write"
    if paths and READ_HINT.search(tool):
        return "read"
    return "other"


def _first_workspace(data: dict[str, object]) -> str:
    workspaces = data.get("workspacePaths")
    if isinstance(workspaces, list) and workspaces:
        return _str(cast(list[object], workspaces)[0])
    return ""


def _parse_raw_json(raw: str) -> dict[str, object]:
    try:
        loaded: object = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        raise PayloadError(f"payload is not valid JSON ({exc.msg})") from exc
    except RecursionError as exc:
        raise PayloadError("payload is nested too deeply to inspect") from exc
    if not isinstance(loaded, dict):
        raise PayloadError("payload is not a JSON object")
    return cast(dict[str, object], loaded)


def _extract_tool_call(data: dict[str, object]) -> tuple[str, dict[str, object]]:
    call = _obj(data.get("toolCall"))
    tool = _str(data.get("tool_name")) or _str(call.get("name"))
    args = _obj(data.get("tool_input")) if "tool_input" in data else _obj(call.get("args"))
    return tool, args


def _grep_glob_paths(tool: str, args: dict[str, object]) -> tuple[str, ...]:
    paths_found: list[str] = []
    search_path = _first_str(
        args, "path", "pathPattern", "SearchPath", "SearchDirectory", "DirectoryPath"
    )
    sub_inputs: list[str] = []
    for key in ("path", "glob", "pathPattern", "includePattern"):
        val = _str(args.get(key))
        if val:
            paths_found.append(val)
            if key in ("glob", "includePattern"):
                sub_inputs.append(val)
    if tool == "Glob":
        pat = _first_str(args, "pattern", "Pattern")
        if pat:
            paths_found.append(pat)
            sub_inputs.append(pat)
    if search_path:
        base = search_path.rstrip("/\\")
        for sub in sub_inputs:
            cleaned_sub = sub.lstrip("/\\")
            if cleaned_sub:
                paths_found.append(f"{base}/{cleaned_sub}" if base else cleaned_sub)
    paths_found.extend(_search_targets(tool, args))
    return tuple(dict.fromkeys(p for p in paths_found if p))


def _normalize_search_tool(tool: str, args: dict[str, object]) -> tuple[tuple[str, ...], bool]:
    paths = (
        _grep_glob_paths(tool, args) if tool in ("Grep", "Glob") else _search_targets(tool, args)
    )
    include_ignored = args.get("includeIgnoredFiles") in (True, "yes", "true")
    return paths, include_ignored


def _patch_path(header: str, prefix: str) -> str:
    raw_path = header.removeprefix(prefix)
    path = raw_path.removeprefix(" ")
    if not raw_path.startswith(" ") or not path or path != path.strip() or "\x00" in path:
        raise PayloadError("write tool apply_patch contains an invalid file path")
    return path


def _extract_apply_patch(raw: str) -> tuple[tuple[str, ...], str]:
    """Collect paths and additions using the Codex patch envelope and hunk headers."""
    lines = raw.strip().replace("\r\n", "\n").split("\n")
    if len(lines) < 3 or lines[0].strip() != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise PayloadError("write tool apply_patch without a complete patch and target path")
    paths: list[str] = []
    additions: list[str] = []
    current = ""
    accepts_move = False
    for line in lines[1:-1]:
        header = line.rstrip() if current == "*** Update File:" else line.strip()
        if file_header := next((item for item in _PATCH_HEADERS if header.startswith(item)), ""):
            paths.append(_patch_path(header, file_header))
            current = file_header
            accepts_move = current == "*** Update File:"
            continue
        if header.startswith(_MOVE_HEADER):
            if not accepts_move:
                raise PayloadError("write tool apply_patch has a move outside an update header")
            paths.append(_patch_path(header, _MOVE_HEADER))
            accepts_move = False
            continue
        accepts_move = False
        if current in ("*** Add File:", "*** Update File:") and line.startswith("+"):
            # A unified-diff destination header matching this hunk is not new file content.
            if line != "+++" and not (
                line.startswith("+++ ") and line[4:].removeprefix("b/") in paths
            ):
                additions.append(line[1:])
            continue
        if current == "*** Update File:" and (
            line == "" or line.startswith((" ", "-", "@@")) or header == "*** End of File"
        ):
            continue
        raise PayloadError("write tool apply_patch contains an invalid hunk")
    if not paths:
        raise PayloadError("write tool apply_patch without a valid target path")
    return tuple(dict.fromkeys(paths)), "\n".join(additions)


def _normalize_shell_or_subagent(
    tool: str,
    kind: str,
    args: dict[str, object],
    command: str,
    content: str,
) -> tuple[str, str, str, str, str]:
    subagent_type = ""
    model = ""
    action = ""
    if tool == "send_command_input" and not command and args.get("Terminate") is True:
        kind = "other"
    if kind == "subagent":
        content = "\n".join(_all_strings(args))
        subagent_type = _first_str(args, "subagent_type", "TypeName")
        model = _first_str(args, "model", "Model")
        action = _first_str(args, "action", "Action")
    elif kind == "other" and tool not in KNOWN_KINDS:
        # Unknown and MCP tools: inspect every argument string (messages, issue bodies, ...).
        content = "\n".join(_all_strings(args))
    return kind, content, subagent_type, model, action


def _validate_pre_event(
    tool: str,
    kind: str,
    paths: tuple[str, ...],
    command: str,
    subagent_type: str,
    action: str,
) -> None:
    if not tool:
        raise PayloadError("pre-tool payload has no tool name")
    if kind in ("write", "read") and not paths:
        raise PayloadError(f"{kind} tool `{tool}` without a target path")
    if kind == "shell" and not command:
        raise PayloadError(f"shell tool `{tool}` without a command")
    if kind == "subagent":
        if tool == "swarm" and not action:
            raise PayloadError(f"subagent tool `{tool}` without an action")
        if tool != "swarm" and not subagent_type:
            raise PayloadError(f"subagent tool `{tool}` without a subagent type")


def _extract_lifecycle_fields(data: dict[str, object]) -> tuple[str, str, str, str, str]:
    return (
        _str(data.get("file_path")),
        _str(data.get("memory_type")),
        _str(data.get("load_reason")),
        _str(data.get("trigger")),
        _str(data.get("source")),
    )


def parse(agent: str, event: str, raw: str) -> Event:
    if agent not in AGENTS:
        raise PayloadError(f"unknown agent `{agent}` (expected one of {', '.join(AGENTS)})")
    if event not in EVENTS:
        raise PayloadError(f"unknown event `{event}` (expected one of {', '.join(EVENTS)})")

    data = _parse_raw_json(raw)
    tool, args = _extract_tool_call(data)
    if (
        agent == "codex"
        and tool.startswith("mcp__")
        and not isinstance(data.get("tool_input"), dict)
    ):
        raise PayloadError("Codex MCP tool_input must be a JSON object")
    session = _str(data.get("session_id")) or _str(data.get("conversationId"))
    cwd = _str(data.get("cwd")) or _str(args.get("Cwd")) or _first_workspace(data)
    raw_stop = data.get("stop_hook_active")
    continuation_active = (
        raw_stop if isinstance(raw_stop, bool) else (data.get("continuationActive") is True)
    )
    termination_reason = _str(data.get("terminationReason"))
    fully_idle = data.get("fullyIdle") is not False

    paths = _paths(args)
    content = "\n".join(_contents(args))
    command = _command(args)
    kind = _classify(tool, paths, command)
    if agent == "codex":
        kind = _CODEX_KINDS.get(tool, kind)
        if tool == "apply_patch":
            paths, content = _extract_apply_patch(_str(args.get("command")))
            command = ""
    include_ignored = False

    if kind == "search":
        paths, include_ignored = _normalize_search_tool(tool, args)
        command = ""

    kind, content, subagent_type, model, action = _normalize_shell_or_subagent(
        tool, kind, args, command, content
    )

    reasoning_effort = ""
    if agent == "codex" and kind == "subagent":
        subagent_type = subagent_type or _first_str(args, "agent_type", "role", "task_name")
        subagent_type = subagent_type or "default"
        reasoning_effort = _first_str(args, "reasoning_effort", "model_reasoning_effort")

    if event == "pre":
        _validate_pre_event(tool, kind, paths, command, subagent_type, action)

    file_path, memory_type, load_reason, compact_trigger, session_source = (
        _extract_lifecycle_fields(data)
    )

    return Event(
        agent=agent,
        event=event,
        tool=tool,
        kind=kind,
        paths=paths,
        content=content,
        command=command,
        session_id=session,
        continuation_active=continuation_active,
        termination_reason=termination_reason,
        cwd=cwd,
        include_ignored=include_ignored,
        subagent_type=subagent_type,
        model=model,
        action=action,
        fully_idle=fully_idle,
        file_path=file_path,
        memory_type=memory_type,
        load_reason=load_reason,
        compact_trigger=compact_trigger,
        session_source=session_source,
        reasoning_effort=reasoning_effort,
    )
