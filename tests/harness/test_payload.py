"""Tests for Antigravity hook payload normalization (scripts/harness/payload.py)."""

import ast
import json
from pathlib import Path

import hook
import payload
import pytest
from payload import PayloadError
from payload_fixtures import raw


@pytest.mark.parametrize(
    ("name", "tool", "kind", "paths", "content", "command"),
    [
        (
            "write_to_file",
            "write_to_file",
            "write",
            ("/workspace/repo/src/app.py",),
            "VALUE = 1",
            "",
        ),
        (
            "multi_replace",
            "multi_replace_file_content",
            "write",
            ("/workspace/repo/src/app.py",),
            "NAME = 'b'",
            "",
        ),
        ("run_command", "run_command", "shell", (), "", "npm test"),
        ("view_file", "view_file", "read", ("/workspace/repo/README.md",), "", ""),
        ("view_code_item", "view_code_item", "read", ("/workspace/repo/.env",), "", ""),
    ],
)
def test_pre_tool_payloads_are_normalized(
    name: str,
    tool: str,
    kind: str,
    paths: tuple[str, ...],
    content: str,
    command: str,
) -> None:
    event = payload.parse("antigravity", "pre", raw("antigravity", name))

    assert (event.agent, event.event, event.tool, event.kind) == ("antigravity", "pre", tool, kind)
    assert event.paths == paths
    assert content in event.content
    assert event.command == command


def test_old_target_content_is_excluded_from_written_content() -> None:
    event = payload.parse("antigravity", "pre", raw("antigravity", "multi_replace"))

    assert "VALUE = 1" not in event.content
    assert "NAME = 'a'" not in event.content
    assert "VALUE = 2" in event.content


def test_stop_fields_extract_cli_and_ide_variants() -> None:
    ide_stop = payload.parse("antigravity", "stop", raw("antigravity", "stop"))
    cli_stop = payload.parse("antigravity", "stop", raw("antigravity", "stop_cli_continuation"))

    assert (ide_stop.termination_reason, ide_stop.continuation_active, ide_stop.cwd) == (
        "model_stop",
        False,
        "/workspace/repo",
    )
    assert (cli_stop.termination_reason, cli_stop.continuation_active) == ("NO_TOOL_CALL", True)


_MISSING = object()


def test_stop_payload_fully_idle_false() -> None:
    default_event = payload.Event(agent="antigravity", event="stop")
    not_idle_event = payload.parse("antigravity", "stop", raw("antigravity", "stop_not_idle"))

    assert default_event.fully_idle is True
    assert not_idle_event.fully_idle is False


@pytest.mark.parametrize(
    "raw_value",
    [_MISSING, True, None, 0, "", "false", []],
)
def test_stop_payload_fully_idle_fail_safe(raw_value: object) -> None:
    data: dict[str, object] = {"terminationReason": "model_stop"}
    if raw_value is not _MISSING:
        data["fullyIdle"] = raw_value

    event = payload.parse("antigravity", "stop", json.dumps(data))

    assert event.fully_idle is True


def test_post_tool_use_without_tool_call_is_tolerated_for_ide() -> None:
    event = payload.parse("antigravity", "post", raw("antigravity", "post_ide_no_toolcall"))

    assert (event.event, event.tool, event.kind, event.paths) == ("post", "", "other", ())


def envelope(tool: str, args: object) -> str:
    return json.dumps(
        {
            "conversationId": "conv-1",
            "workspacePaths": ["/workspace/repo"],
            "toolCall": {"name": tool, "args": args},
        }
    )


@pytest.mark.parametrize(
    ("tool", "args", "kind", "paths"),
    [
        ("list_dir", {"DirectoryPath": "/workspace/repo/.env"}, "read", ("/workspace/repo/.env",)),
        (
            "view_file_outline",
            {"AbsolutePath": "/workspace/repo/secret.py"},
            "read",
            ("/workspace/repo/secret.py",),
        ),
        (
            "read_file",
            {"AbsolutePaths": ["/workspace/repo/a.py", "/workspace/repo/b.py"]},
            "read",
            ("/workspace/repo/a.py", "/workspace/repo/b.py"),
        ),
        (
            "mcp_fs_write_file",
            {"path": "a.txt", "content": "x"},
            "write",
            ("a.txt",),
        ),
        ("mcp_github_create_issue", {"title": "t"}, "other", ()),
        ("custom_exec_command", {"command": "make"}, "shell", ()),
        ("grep_search", {"SearchPath": ".env", "Query": "K"}, "search", (".env", "K")),
        ("find_by_name", {"SearchDirectory": "src", "Pattern": "*.py"}, "search", ("src", "*.py")),
    ],
)
def test_tools_and_path_keys_are_classified(
    tool: str, args: object, kind: str, paths: tuple[str, ...]
) -> None:
    event = payload.parse("antigravity", "pre", envelope(tool, args))

    assert event.kind == kind
    assert event.paths == paths


def test_send_command_input_terminate_does_not_require_command() -> None:
    event = payload.parse(
        "antigravity",
        "pre",
        envelope("send_command_input", {"CommandId": "cmd-1", "Terminate": True}),
    )

    assert event.kind == "other"


@pytest.mark.parametrize(
    ("agent", "event_name", "raw_payload", "message"),
    [
        ("cursor", "pre", "{}", "unknown agent"),
        ("unknown", "pre", "{}", "unknown agent"),
        ("antigravity", "later", "{}", "unknown event"),
        ("antigravity", "pre", "{not json", "not valid JSON"),
        ("antigravity", "pre", "[1, 2]", "not a JSON object"),
        ("antigravity", "pre", "{}", "no tool name"),
        ("antigravity", "pre", envelope("write_to_file", {"CodeContent": "x"}), "without a target"),
        ("antigravity", "pre", envelope("run_command", {"Cwd": "."}), "without a command"),
        ("antigravity", "pre", envelope("view_file", {}), "without a target"),
    ],
)
def test_unreadable_or_incomplete_payloads_raise(
    agent: str, event_name: str, raw_payload: str, message: str
) -> None:
    with pytest.raises(PayloadError, match=message):
        payload.parse(agent, event_name, raw_payload)


@pytest.mark.parametrize(
    "event_name",
    ["session-start", "pre-invocation", "post-invocation", "post", "stop"],
)
def test_non_pre_events_tolerate_minimal_payloads(event_name: str) -> None:
    event = payload.parse("antigravity", event_name, "")

    assert (event.event, event.kind, event.tool) == (event_name, "other", "")


def test_unknown_tool_collects_every_string_argument_for_inspection() -> None:
    raw = json.dumps(
        {
            "toolCall": {
                "name": "mcp_tracker_create_issue",
                "args": {"title": "t", "fields": {"body": ["b1", {"note": "b2"}]}, "n": 1},
            }
        }
    )

    event = payload.parse("antigravity", "pre", raw)

    assert event.kind == "other"
    assert event.content.splitlines() == ["t", "b1", "b2"]


@pytest.mark.parametrize(
    ("tool", "args", "expected_kind", "expected_path", "expected_content"),
    [
        ("read_file", {"Path": ".env"}, "read", ".env", ""),
        ("read_resource", {"Uri": "file:///tmp/x"}, "read", "file:///tmp/x", ""),
        ("write_file", {"Path": "a.py", "Content": "print(1)"}, "write", "a.py", "print(1)"),
        (
            "edit_file",
            {"Path": "a.py", "Target": "OLD_SECRET_CONTEXT", "Replacement": "NEW_SAFE"},
            "write",
            "a.py",
            "NEW_SAFE",
        ),
    ],
)
def test_antigravity_pascalcase_tool_keys_are_parsed(
    tool: str,
    args: dict[str, object],
    expected_kind: str,
    expected_path: str,
    expected_content: str,
) -> None:
    raw = json.dumps({"toolCall": {"name": tool, "args": args}})

    event = payload.parse("antigravity", "pre", raw)

    assert event.kind == expected_kind
    assert event.paths == (expected_path,)
    assert event.content == expected_content


def test_subagent_tools_are_normalized() -> None:
    # 1. Antigravity invoke_subagent fixture
    event_subagent = payload.parse("antigravity", "pre", raw("antigravity", "invoke_subagent"))
    assert event_subagent.kind == "subagent"
    assert event_subagent.tool == "invoke_subagent"
    assert event_subagent.subagent_type == "researcher"
    assert event_subagent.model == "flash"
    assert event_subagent.action == ""
    assert "Map affected files in src/" in event_subagent.content

    # 2. Antigravity swarm fixture (action=status)
    event_swarm = payload.parse("antigravity", "pre", raw("antigravity", "swarm"))
    assert event_swarm.kind == "subagent"
    assert event_swarm.tool == "swarm"
    assert event_swarm.subagent_type == ""
    assert event_swarm.action == "status"
    assert event_swarm.model == ""
    assert "status" in event_swarm.content

    # 3. Antigravity swarm with action=add, model, brief
    swarm_add = envelope(
        "swarm",
        {"action": "add", "model": "flash_lite", "brief": "Explore architecture"},
    )
    event_swarm_add = payload.parse("antigravity", "pre", swarm_add)
    assert event_swarm_add.kind == "subagent"
    assert event_swarm_add.tool == "swarm"
    assert event_swarm_add.action == "add"
    assert event_swarm_add.model == "flash_lite"
    assert "Explore architecture" in event_swarm_add.content

    # 4. Claude Agent (lowercase subagent_type, model, prompt)
    claude_agent = envelope(
        "Agent",
        {
            "subagent_type": "general-purpose",
            "model": "sonnet",
            "prompt": "Fix styling in CSS",
        },
    )
    event_agent = payload.parse("antigravity", "pre", claude_agent)
    assert event_agent.kind == "subagent"
    assert event_agent.tool == "Agent"
    assert event_agent.subagent_type == "general-purpose"
    assert event_agent.model == "sonnet"
    assert event_agent.action == ""
    assert "Fix styling in CSS" in event_agent.content

    # 5. Claude Task (lowercase subagent_type, model, prompt)
    claude_task = envelope(
        "Task",
        {
            "subagent_type": "Explore",
            "model": "haiku",
            "prompt": "Trace callers of parse()",
        },
    )
    event_task = payload.parse("antigravity", "pre", claude_task)
    assert event_task.kind == "subagent"
    assert event_task.tool == "Task"
    assert event_task.subagent_type == "Explore"
    assert event_task.model == "haiku"
    assert event_task.action == ""
    assert "Trace callers of parse()" in event_task.content


@pytest.mark.parametrize(
    ("tool", "args", "expected_match"),
    [
        ("invoke_subagent", {"Model": "flash", "Prompt": "hi"}, "without a subagent type"),
        ("invoke_subagent", {"TypeName": "", "Model": "flash"}, "without a subagent type"),
        ("Agent", {"model": "sonnet", "prompt": "hi"}, "without a subagent type"),
        ("Agent", {"subagent_type": "", "model": "sonnet"}, "without a subagent type"),
        ("Task", {"model": "haiku", "prompt": "hi"}, "without a subagent type"),
        ("Task", {"subagent_type": "", "model": "haiku"}, "without a subagent type"),
        ("swarm", {"model": "flash", "brief": "hi"}, "without an action"),
        ("swarm", {"action": ""}, "without an action"),
    ],
)
def test_subagent_without_type_raises(
    tool: str, args: dict[str, object], expected_match: str
) -> None:
    with pytest.raises(PayloadError, match=expected_match):
        payload.parse("antigravity", "pre", envelope(tool, args))


def _claude_envelope(
    tool: str,
    tool_input: dict[str, object],
    *,
    session_id: str = "sess-claude-1",
    cwd: str = "/workspace/repo",
) -> str:
    return json.dumps(
        {
            "tool_name": tool,
            "tool_input": tool_input,
            "session_id": session_id,
            "cwd": cwd,
        }
    )


@pytest.mark.parametrize(
    ("tool", "tool_input", "kind", "paths", "content", "command"),
    [
        (
            "Write",
            {"file_path": "src/a.py", "content": "X = 1\n"},
            "write",
            ("src/a.py",),
            "X = 1\n",
            "",
        ),
        (
            "Edit",
            {"file_path": "src/a.py", "old_string": "OLD_SECRET", "new_string": "NEW_VAL"},
            "write",
            ("src/a.py",),
            "NEW_VAL",
            "",
        ),
        (
            "MultiEdit",
            {
                "file_path": "src/a.py",
                "edits": [{"old_string": "OLD_1", "new_string": "NEW_1"}],
            },
            "write",
            ("src/a.py",),
            "NEW_1",
            "",
        ),
        (
            "NotebookEdit",
            {"notebook_path": "nb/demo.ipynb", "new_source": "x = 2"},
            "write",
            ("nb/demo.ipynb",),
            "x = 2",
            "",
        ),
        ("Read", {"file_path": ".env"}, "read", (".env",), "", ""),
        ("Bash", {"command": "pytest -q"}, "shell", (), "", "pytest -q"),
        ("PowerShell", {"command": "Get-ChildItem"}, "shell", (), "", "Get-ChildItem"),
        ("WebSearch", {"query": "python docs"}, "other", (), "python docs", ""),
        ("WebFetch", {"url": "https://example.test"}, "other", (), "https://example.test", ""),
    ],
)
def test_claude_pre_tool_payloads_are_normalized(
    tool: str,
    tool_input: dict[str, object],
    kind: str,
    paths: tuple[str, ...],
    content: str,
    command: str,
) -> None:
    event = payload.parse("claude", "pre", _claude_envelope(tool, tool_input))

    assert (event.agent, event.event, event.tool, event.kind) == ("claude", "pre", tool, kind)
    assert event.paths == paths
    assert content in event.content
    assert "OLD_SECRET" not in event.content
    assert "OLD_1" not in event.content
    assert event.command == command
    assert event.session_id == "sess-claude-1"
    assert event.cwd == "/workspace/repo"


def test_claude_web_tools_block_literal_secrets_in_hook() -> None:
    synthetic_token = "ghp_" + "A" * 36
    cases: tuple[tuple[str, dict[str, object]], ...] = (
        ("WebFetch", {"url": "https://example.test", "prompt": f"token={synthetic_token}"}),
        ("WebSearch", {"query": f"leak {synthetic_token}"}),
    )
    for tool, tool_input in cases:
        resp = hook.run("claude", "pre", _claude_envelope(tool, tool_input))
        assert resp.code == 2, f"{tool} must fail-closed with exit 2 on literal secret"
        assert "secret_in_write" in resp.stderr


def test_claude_search_tools_combine_path_and_glob_or_pattern() -> None:
    grep_ev = payload.parse(
        "claude",
        "pre",
        _claude_envelope("Grep", {"path": "config", "glob": "*.env*", "pattern": "SECRET"}),
    )
    glob_ev = payload.parse(
        "claude",
        "pre",
        _claude_envelope("Glob", {"path": "secrets", "pattern": "*.pem"}),
    )
    include_ev = payload.parse(
        "claude",
        "pre",
        _claude_envelope("Grep", {"path": "src/", "includePattern": ".env"}),
    )

    assert grep_ev.kind == "search"
    assert "config/*.env*" in grep_ev.paths
    assert "config" in grep_ev.paths
    assert "*.env*" in grep_ev.paths
    assert glob_ev.kind == "search"
    assert "secrets/*.pem" in glob_ev.paths
    assert "src/.env" in include_ev.paths


def test_claude_stop_hook_active_maps_to_continuation_active() -> None:
    active_ev = payload.parse(
        "claude",
        "stop",
        json.dumps({"session_id": "s1", "stop_hook_active": True}),
    )
    idle_ev = payload.parse(
        "claude",
        "stop",
        json.dumps({"session_id": "s1", "stop_hook_active": False}),
    )

    assert active_ev.continuation_active is True
    assert idle_ev.continuation_active is False


def test_claude_pre_missing_target_or_tool_raises_payload_error() -> None:
    with pytest.raises(PayloadError, match="no tool name"):
        payload.parse("claude", "pre", "{}")
    with pytest.raises(PayloadError, match="without a target"):
        payload.parse("claude", "pre", _claude_envelope("Write", {"content": "x"}))
    with pytest.raises(PayloadError, match="without a command"):
        payload.parse("claude", "pre", _claude_envelope("Bash", {}))
    with pytest.raises(PayloadError, match="without a subagent type"):
        payload.parse("claude", "pre", _claude_envelope("Agent", {"model": "haiku"}))


def test_claude_subagent_tools_are_normalized() -> None:
    agent_ev = payload.parse(
        "claude",
        "pre",
        _claude_envelope(
            "Agent",
            {"subagent_type": "Explore", "model": "haiku", "prompt": "Find callers"},
        ),
    )
    assert agent_ev.kind == "subagent"
    assert agent_ev.tool == "Agent"
    assert agent_ev.subagent_type == "Explore"
    assert agent_ev.model == "haiku"
    assert "Find callers" in agent_ev.content

    task_ev = payload.parse(
        "claude",
        "pre",
        _claude_envelope(
            "Task",
            {"subagent_type": "general-purpose", "model": "sonnet", "prompt": "Run checks"},
        ),
    )
    assert task_ev.kind == "subagent"
    assert task_ev.tool == "Task"
    assert task_ev.subagent_type == "general-purpose"
    assert task_ev.model == "sonnet"
    assert "Run checks" in task_ev.content


def test_claude_stop_payload_fully_idle_contract() -> None:
    default_ev = payload.parse(
        "claude",
        "stop",
        json.dumps({"session_id": "s-idle", "stop_hook_active": False}),
    )
    not_idle_ev = payload.parse(
        "claude",
        "stop",
        json.dumps({"session_id": "s-idle", "stop_hook_active": False, "fullyIdle": False}),
    )
    assert default_ev.fully_idle is True
    assert not_idle_ev.fully_idle is False


_CC_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.Assert,
    ast.IfExp,
    ast.match_case,
)


def _cyclomatic_complexity(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute cyclomatic complexity (1 + branch count), ignoring nested functions/classes."""
    complexity = 1
    stack = list(ast.iter_child_nodes(fn_node))
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(current, _CC_BRANCH_NODES):
            complexity += 1
        elif isinstance(current, ast.comprehension):
            complexity += len(current.ifs)
        elif isinstance(current, ast.BoolOp):
            complexity += len(current.values) - 1
        stack.extend(ast.iter_child_nodes(current))
    return complexity


def _collect_functions_cc(source: str) -> list[tuple[str, int]]:
    tree = ast.parse(source)
    results: list[tuple[str, int]] = []
    scope: list[str] = []

    class _Visitor(ast.NodeVisitor):
        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            scope.append(node.name)
            self.generic_visit(node)
            scope.pop()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            qualname = ".".join((*scope, node.name))
            results.append((qualname, _cyclomatic_complexity(node)))
            scope.append(node.name)
            self.generic_visit(node)
            scope.pop()

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            qualname = ".".join((*scope, node.name))
            results.append((qualname, _cyclomatic_complexity(node)))
            scope.append(node.name)
            self.generic_visit(node)
            scope.pop()

    _Visitor().visit(tree)
    return results


def test_claude_lifecycle_events_extract_metadata() -> None:
    compact_ev = payload.parse(
        "claude",
        "pre-compact",
        json.dumps({"session_id": "s-cmp", "cwd": "/workspace/repo", "trigger": "manual"}),
    )
    assert compact_ev.agent == "claude"
    assert compact_ev.event == "pre-compact"
    assert compact_ev.session_id == "s-cmp"
    assert compact_ev.cwd == "/workspace/repo"
    assert compact_ev.compact_trigger == "manual"

    loaded_ev = payload.parse(
        "claude",
        "instructions-loaded",
        json.dumps(
            {
                "session_id": "s-ins",
                "cwd": "/workspace/repo",
                "file_path": ".claude/rules/core/security.md",
                "memory_type": "Project",
                "load_reason": "session_start",
            }
        ),
    )
    assert loaded_ev.agent == "claude"
    assert loaded_ev.event == "instructions-loaded"
    assert loaded_ev.session_id == "s-ins"
    assert loaded_ev.cwd == "/workspace/repo"
    assert loaded_ev.file_path == ".claude/rules/core/security.md"
    assert loaded_ev.memory_type == "Project"
    assert loaded_ev.load_reason == "session_start"

    ss_ev = payload.parse(
        "claude",
        "session-start",
        json.dumps({"session_id": "s-cmp", "source": "compact"}),
    )
    assert ss_ev.session_id == "s-cmp"
    assert ss_ev.session_source == "compact"


def test_payload_functions_cyclomatic_complexity_within_limit() -> None:
    payload_path = Path(__file__).resolve().parents[2] / "scripts" / "harness" / "payload.py"
    source = payload_path.read_text(encoding="utf-8")

    measured = _collect_functions_cc(source)
    exceeded = [(name, cc) for name, cc in measured if cc > 20]

    assert measured, "expected functions in scripts/harness/payload.py"
    assert not exceeded, f"functions exceed CC <= 20: {exceeded}"


def test_codex_patch_collects_every_path_and_only_added_text() -> None:
    event = payload.parse("codex", "pre", raw("codex", "pre_apply_patch"))
    assert event.kind == "write"
    assert event.paths == ("src/old.py", "src/new.py", "tests/example.py", "src/obsolete.py")
    assert event.content == "NEW_VALUE = 2\ndef sample():\n    return 2"
    assert event.command == ""


@pytest.mark.parametrize(
    "patch",
    [
        "",
        "*** Update File: no-envelope.py",
        "*** Begin Patch\n*** End Patch",
        "*** Begin Patch\n*** Add File: file.py\n+test",
        "*** Begin Patch\n*** Add File:\n*** End Patch",
        "*** Begin Patch\n*** Move to: orphan.py\n*** End Patch",
        "*** Begin Patch\n*** Update File: old.py\n*** Move to:\n*** End Patch",
    ],
)
def test_codex_patch_rejects_missing_or_invalid_paths(patch: str) -> None:
    body = json.dumps({"tool_name": "apply_patch", "tool_input": {"command": patch}})
    with pytest.raises(payload.PayloadError, match="apply_patch"):
        payload.parse("codex", "pre", body)


@pytest.mark.parametrize("tool", ["Bash", "exec_command", "shell"])
def test_codex_shell_calls_reach_shell_guards(tool: str) -> None:
    body = json.dumps({"tool_name": tool, "tool_input": {"command": "git status"}})
    event = payload.parse("codex", "pre", body)
    assert (event.kind, event.command) == ("shell", "git status")


@pytest.mark.parametrize(
    ("tool", "tool_input", "role", "effort"),
    [
        ("spawn_agent", {"agent_type": "explorer", "reasoning_effort": "high"}, "explorer", "high"),
        ("spawn_agent", {"role": "researcher"}, "researcher", ""),
        ("spawn_agent", {"task_name": "researcher"}, "researcher", ""),
        ("spawn_agent", {"message": "Inspect docs."}, "default", ""),
        ("followup_task", {"target": "first", "message": "Read docs."}, "default", ""),
        ("send_input", {"id": "first", "message": "Read docs."}, "default", ""),
    ],
)
def test_codex_agent_calls_carry_roles_and_reasoning_effort(
    tool: str, tool_input: dict[str, str], role: str, effort: str
) -> None:
    body = json.dumps({"tool_name": tool, "tool_input": tool_input})
    event = payload.parse("codex", "pre", body)
    assert (event.kind, event.subagent_type, event.reasoning_effort) == ("subagent", role, effort)


@pytest.mark.parametrize("bad_input", [None, "", [], 3])
def test_codex_mcp_payload_requires_argument_object(bad_input: object) -> None:
    data = {"tool_name": "mcp__example__call", "tool_input": bad_input}
    with pytest.raises(payload.PayloadError, match="tool_input"):
        payload.parse("codex", "pre", json.dumps(data))
