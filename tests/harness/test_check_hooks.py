"""Tests for the Antigravity hook wiring check (check_structure.check_hooks)."""

from __future__ import annotations

import json
from pathlib import Path

import check_structure as cs
import cli
import hook
import pytest
from payload_fixtures import raw

PACK_SCRIPT = "harness/packs/research-guard/scripts/research_guard.py"
GROUPED = ("PreToolUse", "PostToolUse")


def cmd(event: str, agent: str = "antigravity") -> str:
    """Antigravity escapes quotes before cmd.exe sees them and runs hooks from .agents/."""
    return f"python ../scripts/harness/cli.py hook {event} --agent {agent}"


def handler(command: str) -> dict[str, object]:
    return {"type": "command", "command": command, "timeout": 30}


def harness_hooks() -> dict[str, object]:
    """The `{group: {Event: [...]}}` shape: grouped tool events, flat lifecycle events."""
    data: dict[str, object] = {}
    for event, cli_event in cs.HOOK_EVENTS.items():
        entry: dict[str, object] = (
            {"matcher": "", "hooks": [handler(cmd(cli_event))]}
            if event in GROUPED
            else handler(cmd(cli_event))
        )
        data[f"harness-{cli_event}"] = {event: [entry]}
    return data


def write_json(root: Path, rel: str, data: object) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def write_file(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_hook_configs(root: Path, data: object | None = None) -> None:
    write_file(root, cs.CLI, "# stub\n")
    write_json(root, cs.HOOKS_FILE, harness_hooks() if data is None else data)


def replace_group(group: str, event: str, entry: dict[str, object]) -> dict[str, object]:
    data = harness_hooks()
    data[group] = {event: [entry]}
    return data


def test_complete_config_is_valid(tmp_path: Path) -> None:
    write_hook_configs(tmp_path)

    assert cs.check_hooks(tmp_path) == []


def test_missing_file_is_reported(tmp_path: Path) -> None:
    assert cs.check_hooks(tmp_path) == [
        ".agents/hooks.json: file is missing (project it with `python scripts/harness/cli.py init`)"
    ]


def test_missing_events_are_reported(tmp_path: Path) -> None:
    data = harness_hooks()
    del data["harness-stop"]
    del data["harness-session-start"]
    write_hook_configs(tmp_path, data)

    assert cs.check_hooks(tmp_path) == [
        ".agents/hooks.json: missing harness events: SessionStart (hook session-start), "
        "Stop (hook stop)"
    ]


def test_every_lifecycle_event_is_required(tmp_path: Path) -> None:
    write_hook_configs(tmp_path, {})

    assert cs.check_hooks(tmp_path) == [
        ".agents/hooks.json: missing harness events: "
        "PreToolUse (hook pre), PostToolUse (hook post), SessionStart (hook session-start), "
        "Stop (hook stop)"
    ]


def test_wrong_agent_flag_is_reported(tmp_path: Path) -> None:
    data = replace_group("harness-stop", "Stop", handler(cmd("stop", agent="claude")))
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert errors == [
        ".agents/hooks.json [harness-stop].Stop[0]: command uses --agent claude; "
        "expected --agent antigravity",
        ".agents/hooks.json: missing harness events: Stop (hook stop)",
    ]


def test_invalid_json_is_reported(tmp_path: Path) -> None:
    write_file(tmp_path, cs.HOOKS_FILE, "{")

    errors = cs.check_hooks(tmp_path)

    assert len(errors) == 1
    assert errors[0].startswith(".agents/hooks.json: not valid JSON")


def test_duplicate_key_is_reported(tmp_path: Path) -> None:
    write_file(tmp_path, cs.CLI, "# stub\n")
    text = json.dumps(harness_hooks(), indent=2)
    write_file(tmp_path, cs.HOOKS_FILE, '{\n  "harness-stop": {},' + text[1:])

    assert cs.check_hooks(tmp_path) == [".agents/hooks.json: duplicate key `harness-stop`"]


def test_double_quotes_are_reported(tmp_path: Path) -> None:
    quoted = 'python "../scripts/harness/cli.py" hook pre --agent antigravity'
    data = replace_group("harness-pre", "PreToolUse", {"matcher": "", "hooks": [handler(quoted)]})
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert any(
        "[harness-pre].PreToolUse[0]: commands must contain no double quotes" in e for e in errors
    )
    assert errors[-1] == ".agents/hooks.json: missing harness events: PreToolUse (hook pre)"


def test_path_without_parent_prefix_is_reported(tmp_path: Path) -> None:
    rooted = cmd("post").replace("../", "")
    data = replace_group("harness-post", "PostToolUse", {"matcher": "", "hooks": [handler(rooted)]})
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert errors == [
        ".agents/hooks.json [harness-post].PostToolUse[0]: path `scripts/harness/cli.py` is "
        "relative to the repository root, but Antigravity runs hooks from .agents/; use "
        "`../scripts/harness/cli.py`",
        ".agents/hooks.json: missing harness events: PostToolUse (hook post)",
    ]


@pytest.mark.parametrize("matcher", ["write_to_file|run_command", "*"])
def test_non_empty_matcher_is_reported(tmp_path: Path, matcher: str) -> None:
    entry: dict[str, object] = {"matcher": matcher, "hooks": [handler(cmd("pre"))]}
    write_hook_configs(tmp_path, replace_group("harness-pre", "PreToolUse", entry))

    errors = cs.check_hooks(tmp_path)

    assert len(errors) == 2
    assert 'PreToolUse entries calling the harness must use "matcher": ""' in errors[0]
    assert errors[1] == ".agents/hooks.json: missing harness events: PreToolUse (hook pre)"


def test_missing_matcher_on_a_tool_event_is_reported(tmp_path: Path) -> None:
    write_hook_configs(
        tmp_path, replace_group("harness-post", "PostToolUse", {"hooks": [handler(cmd("post"))]})
    )

    assert any('"matcher": ""' in e for e in cs.check_hooks(tmp_path))


def test_extra_pack_command_is_allowed(tmp_path: Path) -> None:
    data = harness_hooks()
    pack = f"python ../{PACK_SCRIPT}"
    data["research-guard"] = {
        "PreToolUse": [{"matcher": "search_web|read_url_content", "hooks": [handler(pack)]}]
    }
    write_hook_configs(tmp_path, data)
    write_file(tmp_path, PACK_SCRIPT, "# stub\n")

    assert cs.check_hooks(tmp_path) == []


@pytest.mark.parametrize(
    ("command", "message"),
    [
        (f"python {PACK_SCRIPT}", "is relative to the repository root"),
        (f'python "../{PACK_SCRIPT}"', "must contain no double quotes"),
        ("python ../harness/packs/research-guard/scripts/ghost.py", "does not exist"),
    ],
)
def test_invalid_pack_command_is_reported(tmp_path: Path, command: str, message: str) -> None:
    data = harness_hooks()
    data["research-guard"] = {"PreToolUse": [{"matcher": "", "hooks": [handler(command)]}]}
    write_hook_configs(tmp_path, data)
    write_file(tmp_path, PACK_SCRIPT, "# stub\n")

    errors = cs.check_hooks(tmp_path)

    assert len(errors) == 1
    assert errors[0].startswith(".agents/hooks.json [research-guard].PreToolUse[0]: ")
    assert message in errors[0]


def test_missing_cli_script_is_reported(tmp_path: Path) -> None:
    write_json(tmp_path, cs.HOOKS_FILE, harness_hooks())

    errors = cs.check_hooks(tmp_path)

    assert any("`../scripts/harness/cli.py` does not exist" in e for e in errors)


def test_harness_event_under_the_wrong_hook_is_reported(tmp_path: Path) -> None:
    data = replace_group("harness-stop", "Stop", handler(cmd("post")))
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert errors == [
        ".agents/hooks.json [harness-stop].Stop[0]: Stop must call `hook stop`, not `hook post`",
        ".agents/hooks.json: missing harness events: Stop (hook stop)",
    ]


def test_harness_call_with_extra_arguments_is_reported(tmp_path: Path) -> None:
    data = replace_group("harness-stop", "Stop", handler(cmd("stop") + " --verbose"))
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert any("harness call must be exactly" in e for e in errors)


def test_unknown_event_and_bad_shapes_are_reported(tmp_path: Path) -> None:
    data = harness_hooks()
    data["typo"] = {"PreTooluse": [handler(cmd("pre"))]}
    data["flat"] = [handler(cmd("pre"))]
    data["not-list"] = {"Stop": handler(cmd("stop"))}
    data["empty"] = {"Stop": [{"type": "command"}, "text"]}
    write_hook_configs(tmp_path, data)

    errors = cs.check_hooks(tmp_path)

    assert errors == [
        ".agents/hooks.json [typo].PreTooluse: unknown Antigravity hook event (expected one of "
        "PreToolUse, PostToolUse, SessionStart, Stop)",
        ".agents/hooks.json [flat]: must be an object mapping hook events to handler lists",
        ".agents/hooks.json [not-list].Stop: must be a list of handlers",
        ".agents/hooks.json [empty].Stop[0]: declares no `command`",
        ".agents/hooks.json [empty].Stop[1]: must be an object",
    ]


def test_top_level_must_be_an_object(tmp_path: Path) -> None:
    write_hook_configs(tmp_path, [handler(cmd("pre"))])

    assert cs.check_hooks(tmp_path) == [
        ".agents/hooks.json: top level must be an object of groups {group: {Event: [...]}}"
    ]


def test_matchers_lists_every_entry_of_one_event() -> None:
    data = harness_hooks()
    data["extra"] = {"PreToolUse": [{"matcher": "search_web", "hooks": []}]}

    assert cs.matchers(data, "PreToolUse") == ["", "search_web"]
    assert cs.matchers(data, "Stop") == [""]
    assert cs.matchers([], "Stop") == []


def test_commands_finds_nested_and_flat_commands() -> None:
    found = cs._commands(harness_hooks())  # pyright: ignore[reportPrivateUsage]

    assert found == [cmd(event) for event in cs.HOOK_EVENTS.values()]
    assert not any('"' in command for command in found)


THIRD_PARTY_SCRIPT = "tools/meu_hook.py"


def tool_entry(command: str, matcher: str = "") -> dict[str, object]:
    return {"matcher": matcher, "hooks": [handler(command)]}


@pytest.mark.parametrize("group", ["harness-guards", "meu-grupo"])
def test_unknown_event_fails(tmp_path: Path, group: str) -> None:
    data = harness_hooks()
    data[group] = {"PreTooluse": [tool_entry(cmd("pre"))]}
    write_hook_configs(tmp_path, data)

    assert cs.check_hooks(tmp_path) == [
        f".agents/hooks.json [{group}].PreTooluse: unknown Antigravity hook event (expected one "
        "of PreToolUse, PostToolUse, SessionStart, Stop)"
    ]


@pytest.mark.parametrize(("event", "cli_event"), list(cs.HOOK_EVENTS.items()))
def test_missing_kit_event_names_event(tmp_path: Path, event: str, cli_event: str) -> None:
    data = harness_hooks()
    del data[f"harness-{cli_event}"]
    write_hook_configs(tmp_path, data)

    assert cs.check_hooks(tmp_path) == [
        f".agents/hooks.json: missing harness events: {event} (hook {cli_event})"
    ]


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        pytest.param(
            {"harness-stop": {"Stop": [handler(cmd("stop")), handler(cmd("stop"))]}},
            [".agents/hooks.json: Stop has 2 harness entries; keep exactly one"],
            id="same-group",
        ),
        pytest.param(
            {"meu-grupo": {"PreToolUse": [tool_entry(cmd("pre"))]}},
            [".agents/hooks.json: PreToolUse has 2 harness entries; keep exactly one"],
            id="third-party-group",
        ),
        pytest.param(
            {"pack-research-guard": {"PreToolUse": [tool_entry(f"python ../{PACK_SCRIPT}")]}},
            [],
            id="research-guard-pack-not-counted",
        ),
    ],
)
def test_duplicate_harness_call_fails(
    tmp_path: Path, extra: dict[str, object], expected: list[str]
) -> None:
    data = harness_hooks()
    data.update(extra)
    write_hook_configs(tmp_path, data)
    write_file(tmp_path, PACK_SCRIPT, "# stub\n")

    assert cs.check_hooks(tmp_path) == expected


@pytest.mark.parametrize(
    ("event", "cli_event", "group", "fixture_group"),
    [
        ("PreToolUse", "pre", "harness-guards", "harness-pre"),
        ("PostToolUse", "post", "harness-post", "harness-post"),
    ],
)
def test_kit_tool_event_requires_empty_matcher(
    tmp_path: Path, event: str, cli_event: str, group: str, fixture_group: str
) -> None:
    data = harness_hooks()
    del data[fixture_group]
    data[group] = {event: [tool_entry(cmd(cli_event), matcher="*")]}
    write_hook_configs(tmp_path, data)

    assert cs.check_hooks(tmp_path) == [
        f".agents/hooks.json [{group}].{event}[0]: {event} entries calling the harness must use "
        '"matcher": "" so every tool (including MCP tools) passes through the guards',
        f".agents/hooks.json: missing harness events: {event} (hook {cli_event})",
    ]


@pytest.mark.parametrize(
    ("group", "command", "message"),
    [
        pytest.param(
            "harness-stop",
            cmd("post"),
            "Stop must call `hook stop`, not `hook post`",
            id="event-swapped",
        ),
        pytest.param(
            "harness-stop",
            cmd("stop", agent="claude"),
            "command uses --agent claude; expected --agent antigravity",
            id="wrong-agent",
        ),
        pytest.param(
            "meu-grupo",
            cmd("post"),
            "Stop must call `hook stop`, not `hook post`",
            id="third-party-group-calling-the-cli",
        ),
    ],
)
def test_kit_command_format_rules(tmp_path: Path, group: str, command: str, message: str) -> None:
    data = harness_hooks()
    del data["harness-stop"]
    data[group] = {"Stop": [handler(command)]}
    write_hook_configs(tmp_path, data)

    assert cs.check_hooks(tmp_path) == [
        f".agents/hooks.json [{group}].Stop[0]: {message}",
        ".agents/hooks.json: missing harness events: Stop (hook stop)",
    ]


@pytest.mark.parametrize(
    ("event", "entry"),
    [
        ("Stop", handler(f"python ../{THIRD_PARTY_SCRIPT}")),
        ("PreInvocation", handler(f"python ../{THIRD_PARTY_SCRIPT}")),
        ("PostInvocation", handler(f"python ../{THIRD_PARTY_SCRIPT}")),
        ("PreToolUse", tool_entry(f"python ../{THIRD_PARTY_SCRIPT}", matcher="run_command")),
    ],
)
def test_valid_third_party_group_is_accepted(
    tmp_path: Path, event: str, entry: dict[str, object]
) -> None:
    data = harness_hooks()
    data["meu-grupo"] = {event: [entry]}
    write_hook_configs(tmp_path, data)
    write_file(tmp_path, THIRD_PARTY_SCRIPT, "# stub\n")

    assert cs.check_hooks(tmp_path) == []


def test_tool_events_keep_empty_matcher_and_post_clears_snapshot_without_toolcall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    target = repo / "scripts" / "harness" / "guards.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    state = tmp_path / "state"
    session = "ec33ebf9-0000-4100-8142-c61503f6c587"

    template_path = (
        Path(__file__).resolve().parents[2] / "harness" / "templates" / "hooks.antigravity.json"
    )
    template_doc = json.loads(template_path.read_text(encoding="utf-8"))
    assert template_doc["harness-guards"]["PreToolUse"][0]["matcher"] == ""
    assert template_doc["harness-post"]["PostToolUse"][0]["matcher"] == ""
    assert "harness-pre-invocation" not in template_doc
    assert "harness-post-invocation" not in template_doc

    cli.prepare_integrity_snapshot((str(target),), session, repo, state, now=100.0)
    assert len(list(state.glob("integrity-*.json"))) == 1

    original_clear = cli.clear_integrity_snapshot

    def _clear(sid: str) -> None:
        original_clear(sid, root=repo, state_dir=state)

    monkeypatch.setattr(cli, "clear_integrity_snapshot", _clear)

    response = hook.run("antigravity", "post", raw("antigravity", "post_ide_no_toolcall"))

    assert response == hook.Response(0, "{}")
    assert not list(state.glob("integrity-*.json"))


@pytest.mark.parametrize(
    ("command", "message"),
    [
        pytest.param(
            f'python "../{THIRD_PARTY_SCRIPT}"',
            "commands must contain no double quotes (Antigravity escapes them before cmd.exe "
            "runs the hook); use `python ../scripts/harness/cli.py hook <event> --agent "
            "antigravity`",
            id="double-quotes",
        ),
        pytest.param(
            f"python {THIRD_PARTY_SCRIPT}",
            f"path `{THIRD_PARTY_SCRIPT}` is relative to the repository root, but Antigravity "
            f"runs hooks from .agents/; use `../{THIRD_PARTY_SCRIPT}`",
            id="root-relative-path",
        ),
    ],
)
def test_third_party_command_obeys_adr_0004(tmp_path: Path, command: str, message: str) -> None:
    data = harness_hooks()
    data["meu-grupo"] = {"Stop": [handler(command)]}
    write_hook_configs(tmp_path, data)
    write_file(tmp_path, THIRD_PARTY_SCRIPT, "# stub\n")

    assert cs.check_hooks(tmp_path) == [f".agents/hooks.json [meu-grupo].Stop[0]: {message}"]


def test_retired_invocation_event_calling_legacy_cli_reports_error_without_keyerror(
    tmp_path: Path,
) -> None:
    write_file(tmp_path, ".harness/runtime/cli.py", "# stub\n")
    write_file(tmp_path, ".harness/config.toml", '[project]\nname = "demo"\n')
    dotdir_hooks: dict[str, object] = {}
    for event, cli_event in cs.HOOK_EVENTS.items():
        dotdir_cmd = f"python ../.harness/runtime/cli.py hook {cli_event} --agent antigravity"
        entry: dict[str, object] = (
            {"matcher": "", "hooks": [handler(dotdir_cmd)]}
            if event in GROUPED
            else handler(dotdir_cmd)
        )
        dotdir_hooks[f"harness-{cli_event}"] = {event: [entry]}
    dotdir_hooks["harness-pre-invocation"] = {
        "PreInvocation": [
            handler("python ../scripts/harness/cli.py hook pre-invocation --agent antigravity")
        ]
    }
    write_json(tmp_path, cs.HOOKS_FILE, dotdir_hooks)

    errors = cs.check_hooks(tmp_path)

    assert any("PreInvocation does not call the harness" in err for err in errors)
