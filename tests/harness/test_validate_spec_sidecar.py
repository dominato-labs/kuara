"""Tests for opt-in spec-state.sidecar.json validation (Task 1)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import cast

import pytest
import validate_spec

SIDECAR_NAME = "spec-state.sidecar.json"


def _make_repo(tmp_path: Path, feature: str = "demo-feature") -> tuple[Path, Path]:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    spec_dir = root / "specs" / feature
    spec_dir.mkdir(parents=True)
    return root, spec_dir


def _make_task(
    task_id: str = "1",
    title: str = "Implementar helper",
    *,
    state: str = " ",
    optional: bool = False,
    executor: str = "agent",
    requirements: tuple[str, ...] = ("1.1",),
    depends_on: tuple[str, ...] = (),
    demo: str | None = "pytest -q",
) -> validate_spec.Task:
    return validate_spec.Task(
        task_id=task_id,
        line=1,
        title=title,
        done=state in ("x", "X"),
        optional=optional,
        state=state,
        executor=executor,
        demo=demo,
        requirements=[validate_spec.Reference(r, 2) for r in requirements],
        depends_on=[validate_spec.Reference(d, 3) for d in depends_on],
    )


def _valid_sidecar(
    feature: str,
    tasks: list[validate_spec.Task],
    *,
    status_overrides: dict[str, str] | None = None,
    transitions_overrides: dict[str, list[str]] | None = None,
    hash_overrides: dict[str, str] | None = None,
) -> dict[str, object]:
    status_overrides = status_overrides or {}
    transitions_overrides = transitions_overrides or {}
    hash_overrides = hash_overrides or {}
    entries: dict[str, object] = {}
    for task in tasks:
        if task.state in ("x", "X"):
            default_status = "done"
            default_trans = ["todo", "in_progress", "done"]
        elif task.state in ("-", "~"):
            default_status = "in_progress"
            default_trans = ["todo", "in_progress"]
        else:
            default_status = "todo"
            default_trans = ["todo"]
        entries[task.task_id] = {
            "status": status_overrides.get(task.task_id, default_status),
            "taskHash": hash_overrides.get(task.task_id, validate_spec.compute_task_hash(task)),
            "transitions": transitions_overrides.get(task.task_id, default_trans),
        }
    return {
        "schemaVersion": 1,
        "kind": "spec-state-sidecar.v1",
        "feature": feature,
        "tasks": entries,
    }


def _write_sidecar(spec_dir: Path, payload: object) -> Path:
    path = spec_dir / SIDECAR_NAME
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _try_symlink(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link)
    except OSError as exc:
        pytest.skip(f"symlink not supported in this environment: {exc}")


# --- Req 1.1: Opt-in backward compatibility ---


def test_spec_without_sidecar_is_backward_compatible(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert problems == []
    assert payload is None


def test_sidecar_without_tasks_md_fails(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", [_make_task("1")]))

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", None
    )

    assert payload is None
    assert len(problems) == 1
    assert "tasks.md" in problems[0]


def test_valid_sidecar_passes(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [
        _make_task("1", state="x"),
        _make_task("2", state="-", depends_on=("1",)),
        _make_task("3", state=" ", depends_on=("2",)),
    ]
    expected = _valid_sidecar("demo-feature", tasks)
    _write_sidecar(spec_dir, expected)

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert problems == []
    assert payload == expected


# --- Req 1.2 / 1.4: Closed schema ---


@pytest.mark.parametrize(
    ("action", "key", "value", "expected_fragment"),
    [
        ("set", "extra", "nope", "unknown root key"),
        ("pop", "feature", None, "missing required root key"),
        ("set", "schemaVersion", True, "schemaVersion"),
        ("set", "schemaVersion", 2, "schemaVersion"),
        ("set", "schemaVersion", "1", "schemaVersion"),
        ("set", "kind", "other.v1", "kind"),
        ("set", "tasks", [], "tasks"),
    ],
)
def test_sidecar_rejects_invalid_root_schema(
    tmp_path: Path, action: str, key: str, value: object, expected_fragment: str
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    data = _valid_sidecar("demo-feature", tasks)
    if action == "pop":
        data.pop(key)
    else:
        data[key] = value
    _write_sidecar(spec_dir, data)

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert any(expected_fragment in p for p in problems), problems


@pytest.mark.parametrize(
    ("action", "key", "value", "expected_fragment"),
    [
        ("set", "notes", "free text", "unknown key"),
        ("pop", "taskHash", None, "missing required key"),
    ],
)
def test_sidecar_rejects_extra_or_missing_task_keys(
    tmp_path: Path, action: str, key: str, value: object, expected_fragment: str
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    data = _valid_sidecar("demo-feature", tasks)
    task_map = cast(dict[str, object], data["tasks"])
    entry = cast(dict[str, object], task_map["1"])
    if action == "pop":
        entry.pop(key)
    else:
        entry[key] = value
    _write_sidecar(spec_dir, data)

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert any(expected_fragment in p for p in problems), problems


def test_sidecar_rejects_non_object_task_entry(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    data = _valid_sidecar("demo-feature", tasks)
    data["tasks"] = {"1": "not-an-object"}
    _write_sidecar(spec_dir, data)

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert any("must be a JSON object" in p or "object" in p for p in problems), problems


# --- Req 1.3: Security checks (symlink, escape, size, UTF-8, strict JSON, secrets) ---


def test_sidecar_rejects_symlink_file(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    target = tmp_path / "external.json"
    target.write_text(json.dumps(_valid_sidecar("demo-feature", tasks)), encoding="utf-8")
    _try_symlink(spec_dir / SIDECAR_NAME, target)

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert payload is None
    assert any("symlink" in p.lower() for p in problems), problems


def test_sidecar_rejects_symlink_parent_dir(tmp_path: Path) -> None:
    root, _ = _make_repo(tmp_path, feature="real-feature")
    real_dir = root / "specs" / "real-feature"
    tasks = [_make_task("1")]
    _write_sidecar(real_dir, _valid_sidecar("linked-feature", tasks))
    linked_dir = root / "specs" / "linked-feature"
    _try_symlink(linked_dir, real_dir)

    problems, payload = validate_spec.validate_spec_sidecar(
        linked_dir, root, "specs/linked-feature", tasks
    )

    assert payload is None
    assert any("symlink" in p.lower() for p in problems), problems


def test_sidecar_rejects_path_outside_repo_root(tmp_path: Path) -> None:
    root, _ = _make_repo(tmp_path)
    outside_dir = tmp_path / "outside-spec"
    outside_dir.mkdir()
    tasks = [_make_task("1")]
    _write_sidecar(outside_dir, _valid_sidecar("outside-spec", tasks))

    problems, payload = validate_spec.validate_spec_sidecar(
        outside_dir, root, "outside-spec", tasks
    )

    assert payload is None
    assert any("escapes" in p.lower() or "root" in p.lower() for p in problems), problems


def test_sidecar_rejects_oversize_file(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    content = " " * (validate_spec.MAX_SIDECAR_BYTES + 1)
    (spec_dir / SIDECAR_NAME).write_bytes(content.encode("utf-8"))

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert payload is None
    assert any("65536" in p or "limit" in p.lower() for p in problems), problems


def test_sidecar_rejects_invalid_utf8(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    (spec_dir / SIDECAR_NAME).write_bytes(b'{"schemaVersion": \xff}')

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert payload is None
    assert any("utf-8" in p.lower() for p in problems), problems


@pytest.mark.parametrize(
    ("raw_json", "expected_fragment"),
    [
        ('{"schemaVersion": 1, "schemaVersion": 1}', "duplicate"),
        ('{"schemaVersion": NaN}', "non-finite"),
        ('{"schemaVersion": 1,}', "Expecting"),
        ("[1, 2, 3]", "object"),
    ],
)
def test_sidecar_rejects_invalid_strict_json(
    tmp_path: Path, raw_json: str, expected_fragment: str
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    (spec_dir / SIDECAR_NAME).write_text(raw_json, encoding="utf-8")

    problems, payload = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert payload is None
    assert any(expected_fragment.lower() in p.lower() for p in problems), problems


def test_sidecar_rejects_secret_pattern(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1")]
    fake_token = "ghp" + "_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    payload = _valid_sidecar("demo-feature", tasks)
    payload["feature"] = fake_token
    _write_sidecar(spec_dir, payload)

    problems, result = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", tasks
    )

    assert result is None
    assert any("secret" in p.lower() for p in problems), problems


# --- Req 2.1: Deterministic taskHash ---


def test_task_hash_is_deterministic_and_ignores_checkbox_and_whitespace() -> None:
    t_todo = _make_task("1", title="Implementar   helper", state=" ", demo="pytest   -q")
    t_prog = _make_task("1", title="Implementar helper", state="-", demo="pytest -q")
    t_tilde = _make_task("1", title="Implementar helper", state="~", demo="pytest -q")
    t_done_l = _make_task("1", title="Implementar helper", state="x", demo="pytest -q")
    t_done_u = _make_task("1", title="Implementar helper", state="X", demo="pytest -q")

    digest = validate_spec.compute_task_hash(t_todo)
    assert validate_spec.SHA256_DIGEST_RE.fullmatch(digest) is not None
    assert validate_spec.compute_task_hash(t_prog) == digest
    assert validate_spec.compute_task_hash(t_tilde) == digest
    assert validate_spec.compute_task_hash(t_done_l) == digest
    assert validate_spec.compute_task_hash(t_done_u) == digest


@pytest.mark.parametrize(
    "changed",
    [
        _make_task("1", title="Outro titulo"),
        _make_task("1", optional=True),
        _make_task("1", executor="human"),
        _make_task("1", requirements=("1.1", "1.2")),
        _make_task("1", depends_on=("0",)),
        _make_task("1", demo="pytest tests/harness -q"),
        _make_task("1", demo=None),
    ],
)
def test_task_hash_changes_when_definition_changes(changed: validate_spec.Task) -> None:
    base = _make_task("1")
    assert validate_spec.compute_task_hash(changed) != validate_spec.compute_task_hash(base)


# --- Req 2.2 / 2.3 / 2.4: ID parity, taskHash mismatch, feature mismatch ---


def test_sidecar_rejects_missing_and_extra_task_ids(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1"), _make_task("2")]
    data = _valid_sidecar("demo-feature", [_make_task("1"), _make_task("9")])
    _write_sidecar(spec_dir, data)

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    joined = "\n".join(problems)
    assert "missing" in joined.lower() and "2" in joined
    assert "extra" in joined.lower() and "9" in joined


def test_sidecar_rejects_divergent_task_hash_after_task_edit(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    original = _make_task("1", title="Titulo original")
    edited = _make_task("1", title="Titulo alterado silenciosamente")
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", [original]))

    problems, _ = validate_spec.validate_spec_sidecar(
        spec_dir, root, "specs/demo-feature", [edited]
    )

    assert any("1" in p and "taskHash" in p for p in problems), problems


def test_sidecar_rejects_mismatched_feature_name(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path, feature="expected-name")
    tasks = [_make_task("1")]
    _write_sidecar(spec_dir, _valid_sidecar("other-name", tasks))

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/expected-name", tasks)

    assert any("expected-name" in p and "other-name" in p for p in problems), problems


# --- Req 3.1 / 3.2: Valid and invalid transitions ---


@pytest.mark.parametrize(
    ("state", "transitions", "status"),
    [
        (" ", ["todo"], "todo"),
        ("-", ["todo", "in_progress"], "in_progress"),
        ("x", ["todo", "in_progress", "done"], "done"),
        ("x", ["todo", "in_progress", "todo", "in_progress", "done"], "done"),
    ],
)
def test_sidecar_accepts_valid_transitions(
    tmp_path: Path, state: str, transitions: list[str], status: str
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1", state=state)]
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": status},
            transitions_overrides={"1": transitions},
        ),
    )

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert problems == []


@pytest.mark.parametrize(
    ("state", "status", "transitions", "expected_fragment"),
    [
        ("x", "done", ["todo", "done"], "todo -> done"),
        (" ", "todo", ["todo", "in_progress", "done", "todo"], "done -> todo"),
        (
            "-",
            "in_progress",
            ["todo", "in_progress", "done", "in_progress"],
            "done -> in_progress",
        ),
        (" ", "todo", ["todo", "todo"], "todo -> todo"),
        ("-", "in_progress", ["in_progress"], "todo"),
        ("-", "in_progress", ["todo"], "status"),
        (" ", "todo", [], "non-empty"),
        (
            " ",
            "todo",
            (["todo", "in_progress"] * 16) + ["todo"],
            "32",
        ),
        (" ", "blocked", ["todo", "blocked"], "status"),
    ],
)
def test_sidecar_rejects_invalid_transitions_and_bounds(
    tmp_path: Path,
    state: str,
    status: str,
    transitions: list[str],
    expected_fragment: str,
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1", state=state)]
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": status},
            transitions_overrides={"1": transitions},
        ),
    )

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert any(expected_fragment.lower() in p.lower() for p in problems), problems


# --- Req 3.3: Sidecar vs tasks.md status mismatch ---


@pytest.mark.parametrize(
    ("md_state", "sidecar_status", "sidecar_trans", "expected_note"),
    [
        ("x", "todo", ["todo"], "todo -> done"),
        (" ", "done", ["todo", "in_progress", "done"], "regression"),
        ("-", "done", ["todo", "in_progress", "done"], "regression"),
        ("-", "todo", ["todo"], "sidecar=todo"),
    ],
)
def test_sidecar_rejects_status_mismatch_with_tasks_markdown(
    tmp_path: Path,
    md_state: str,
    sidecar_status: str,
    sidecar_trans: list[str],
    expected_note: str,
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1", state=md_state)]
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": sidecar_status},
            transitions_overrides={"1": sidecar_trans},
        ),
    )

    problems, _ = validate_spec.validate_spec_sidecar(spec_dir, root, "specs/demo-feature", tasks)

    assert any(expected_note.lower() in p.lower() for p in problems), problems


def test_sidecar_relaxed_status_allows_transition_target_only(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks = [_make_task("1", state="x"), _make_task("2", state=" ")]
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": "in_progress", "2": "todo"},
            transitions_overrides={"1": ["todo", "in_progress"], "2": ["todo"]},
        ),
    )

    problems, _ = validate_spec.validate_spec_sidecar(
        spec_dir,
        root,
        "specs/demo-feature",
        tasks,
        relaxed_status_task_id="1",
        relaxed_allowed_statuses={"in_progress", "done"},
    )

    assert problems == []
