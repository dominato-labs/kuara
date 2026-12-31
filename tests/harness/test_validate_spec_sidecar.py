"""Tests for opt-in spec-state.sidecar.json validation, integration, and CLI modes."""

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


def _try_symlink(link: Path, target: Path) -> bool:
    try:
        os.symlink(target, link)
    except OSError:
        return False
    return True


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
    if not _try_symlink(spec_dir / SIDECAR_NAME, target):
        return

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
    if not _try_symlink(linked_dir, real_dir):
        return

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


# --- Task 2: validate_spec_dir, build_spec_state / --json, CLI modes ---


def _write_minimal_spec(
    spec_dir: Path,
    *,
    tasks_text: str | None = None,
    include_tasks: bool = True,
    progress_text: str | None = None,
) -> None:
    spec_dir.mkdir(parents=True, exist_ok=True)
    (spec_dir / "requirements.md").write_text(
        "# Requisitos: demo\n\n"
        "### Requisito 1: Sidecar\n\n"
        "**História:** Como mantenedor, quero sidecar opt-in, para validar transições.\n\n"
        "#### Critérios de Aceite\n\n"
        "1. QUANDO o sidecar existir, o sistema DEVE validar o contrato.\n\n"
        "## Fora de Escopo\n\n"
        "- Chamadas de rede.\n",
        encoding="utf-8",
    )
    (spec_dir / "design.md").write_text(
        "# Design: demo\n\n"
        "## Segurança\n\n"
        "| Ameaça | Vetor | Controle | Teste |\n"
        "| :--- | :--- | :--- | :--- |\n"
        "| LLM05 | Entrada inválida. | Validação estrita. | `pytest` |\n",
        encoding="utf-8",
    )
    if include_tasks:
        (spec_dir / "tasks.md").write_text(
            tasks_text
            if tasks_text is not None
            else (
                "# Plano: demo\n\n"
                "- [x] 1. Tarefa concluída\n"
                "  - _Requisitos: 1.1_\n"
                "- [-] 2. Tarefa em andamento\n"
                "  - _Requisitos: 1.1_\n"
                "  - _Depende de: 1_\n"
                "- [ ] 3. Tarefa pendente\n"
                "  - _Requisitos: 1.1_\n"
                "  - _Depende de: 2_\n"
            ),
            encoding="utf-8",
        )
    if progress_text is not None:
        (spec_dir / "progress.md").write_text(progress_text, encoding="utf-8")


# --- Integration: validate_spec_dir ---


def test_validate_spec_dir_without_sidecar_passes(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)

    assert validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root) == []


def test_validate_spec_dir_with_valid_sidecar_passes(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)
    tasks = validate_spec.parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", tasks))

    assert validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root) == []


def test_validate_spec_dir_with_sidecar_and_no_tasks_md_fails(tmp_path: Path) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir, include_tasks=False)
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", [_make_task("1")]))

    problems = validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root)

    assert any("tasks.md" in p for p in problems), problems


@pytest.mark.parametrize(
    ("status_override", "trans_override", "hash_override", "expected_fragment"),
    [
        (None, None, "sha256:" + "0" * 64, "taskHash"),
        ("done", ["todo", "done"], None, "todo -> done"),
        ("todo", ["todo"], None, "status mismatch"),
    ],
)
def test_validate_spec_dir_with_invalid_sidecar_fails(
    tmp_path: Path,
    status_override: str | None,
    trans_override: list[str] | None,
    hash_override: str | None,
    expected_fragment: str,
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(
        spec_dir,
        tasks_text="- [x] 1. Concluída\n  - _Requisitos: 1.1_\n",
        progress_text="VEREDITO: PASS\n",
    )
    tasks = validate_spec.parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": status_override} if status_override else None,
            transitions_overrides={"1": trans_override} if trans_override else None,
            hash_overrides={"1": hash_override} if hash_override else None,
        ),
    )

    problems = validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root)

    assert any(expected_fragment.lower() in p.lower() for p in problems), problems


# --- Integration: build_spec_state / --json ---


def test_build_spec_state_missing_dir_includes_sidecar_block(tmp_path: Path) -> None:
    root, _ = _make_repo(tmp_path)
    missing = root / "specs" / "missing-spec"

    state = validate_spec.build_spec_state(missing, root, missing_raw="specs/missing-spec")

    assert state["validatorPassed"] is False
    assert state["sidecar"] == {
        "present": False,
        "valid": True,
        "path": "specs/missing-spec/spec-state.sidecar.json",
    }


def test_build_spec_state_and_json_without_sidecar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)

    code = validate_spec.main(["specs/demo-feature", "--json"], root=root)
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["validatorPassed"] is True
    assert payload["sidecar"] == {
        "present": False,
        "valid": True,
        "path": "specs/demo-feature/spec-state.sidecar.json",
    }


def test_build_spec_state_and_json_with_valid_sidecar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)
    tasks = validate_spec.parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", tasks))

    code = validate_spec.main(["specs/demo-feature", "--json"], root=root)
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["validatorPassed"] is True
    assert payload["sidecar"] == {
        "present": True,
        "valid": True,
        "path": "specs/demo-feature/spec-state.sidecar.json",
    }
    statuses = {t["status"] for t in payload["tasks"]}
    assert statuses <= {"todo", "in_progress", "done"}


def test_build_spec_state_and_json_with_invalid_sidecar_matches_validate_spec_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(
        spec_dir,
        tasks_text="- [x] 1. Feita\n  - _Requisitos: 1.1_\n",
        progress_text="VEREDITO: PASS\n",
    )
    tasks = validate_spec.parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    _write_sidecar(
        spec_dir,
        _valid_sidecar(
            "demo-feature",
            tasks,
            status_overrides={"1": "done"},
            transitions_overrides={"1": ["todo", "done"]},
        ),
    )

    dir_problems = validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root)
    code = validate_spec.main(["specs/demo-feature", "--json"], root=root)
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["validatorPassed"] is False
    assert payload["sidecar"] == {
        "present": True,
        "valid": False,
        "path": "specs/demo-feature/spec-state.sidecar.json",
    }
    error_messages = [e["message"] for e in payload["validationErrors"]]
    assert any("todo -> done" in msg for msg in error_messages), error_messages
    assert len(payload["validationErrors"]) == len(dir_problems)


# --- CLI: --init-sidecar ---


def test_cli_init_sidecar_dry_run_maps_statuses_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)

    code = validate_spec.main(["--init-sidecar", "specs/demo-feature", "--repo-root", str(root)])
    out = capsys.readouterr().out

    assert code == 0
    assert not (spec_dir / SIDECAR_NAME).exists()
    data = json.loads(out)
    assert data["schemaVersion"] == 1
    assert data["kind"] == "spec-state-sidecar.v1"
    assert data["feature"] == "demo-feature"
    assert data["tasks"]["1"]["status"] == "done"
    assert data["tasks"]["1"]["transitions"] == ["todo", "in_progress", "done"]
    assert data["tasks"]["2"]["status"] == "in_progress"
    assert data["tasks"]["2"]["transitions"] == ["todo", "in_progress"]
    assert data["tasks"]["3"]["status"] == "todo"
    assert data["tasks"]["3"]["transitions"] == ["todo"]


def test_cli_init_sidecar_write_creates_valid_file_and_refuses_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)
    sidecar_path = spec_dir / SIDECAR_NAME

    code = validate_spec.main(
        ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
    )
    capsys.readouterr()

    assert code == 0
    assert sidecar_path.is_file()
    raw = sidecar_path.read_text(encoding="utf-8")
    assert raw.endswith("\n")
    assert validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root) == []

    code_again = validate_spec.main(
        ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
    )
    err_out = capsys.readouterr().out
    assert code_again == 1
    assert "exists" in err_out.lower() or "overwrite" in err_out.lower()


def test_cli_init_sidecar_write_refuses_broken_symlink(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir)
    missing_target = tmp_path / "does-not-exist.json"
    if not _try_symlink(spec_dir / SIDECAR_NAME, missing_target):
        return

    code = validate_spec.main(
        ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
    )
    out = capsys.readouterr().out

    assert code == 1
    assert "symlink" in out.lower()
    assert not missing_target.exists()


@pytest.mark.parametrize(
    ("include_tasks", "tasks_text"),
    [
        (False, None),
        (
            True,
            "- [ ] 1. Duplicada A\n  - _Requisitos: 1.1_\n- [ ] 1. Duplicada B\n",
        ),
        (
            True,
            "- [ ] 1. Pai\n  - [ ] 1.1 Filho\n    - _Depende de: 1_\n",
        ),
    ],
)
def test_cli_init_sidecar_rejects_missing_or_invalid_tasks_md(
    tmp_path: Path,
    include_tasks: bool,
    tasks_text: str | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir, include_tasks=include_tasks, tasks_text=tasks_text)

    code = validate_spec.main(
        ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
    )
    out = capsys.readouterr().out

    assert code == 1
    assert "USAGE ERROR" not in out
    assert not (spec_dir / SIDECAR_NAME).exists()


# --- CLI: --transition ---


def test_cli_transition_dry_run_does_not_modify_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(spec_dir, tasks_text="- [ ] 1. Tarefa\n  - _Requisitos: 1.1_\n")
    assert (
        validate_spec.main(
            ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
        )
        == 0
    )
    capsys.readouterr()
    sidecar_path = spec_dir / SIDECAR_NAME
    before = sidecar_path.read_text(encoding="utf-8")

    code = validate_spec.main(
        [
            "--transition",
            "specs/demo-feature",
            "1",
            "in_progress",
            "--repo-root",
            str(root),
        ]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert sidecar_path.read_text(encoding="utf-8") == before
    updated = json.loads(out)
    assert updated["tasks"]["1"]["status"] == "in_progress"
    assert updated["tasks"]["1"]["transitions"] == ["todo", "in_progress"]


def test_cli_transition_write_valid_chain_and_anti_deadlock_and_idempotency(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    tasks_path = spec_dir / "tasks.md"
    _write_minimal_spec(
        spec_dir,
        tasks_text="- [ ] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [ ] 2. Tarefa B\n",
    )
    assert (
        validate_spec.main(
            ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
        )
        == 0
    )
    capsys.readouterr()
    sidecar_path = spec_dir / SIDECAR_NAME

    # 1) todo -> in_progress while tasks.md still shows [ ] (anti-deadlock)
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "in_progress",
                "--write",
                "--repo-root",
                str(root),
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert data["tasks"]["1"]["status"] == "in_progress"
    assert data["tasks"]["1"]["transitions"] == ["todo", "in_progress"]

    # Complete step 1 in tasks.md before checking strict idempotency
    tasks_path.write_text(
        "- [-] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [ ] 2. Tarefa B\n", encoding="utf-8"
    )
    # Idempotency: in_progress -> in_progress does not duplicate transition
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "in_progress",
                "--write",
                "--repo-root",
                str(root),
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert data["tasks"]["1"]["transitions"] == ["todo", "in_progress"]

    # 2) in_progress -> todo (explicit rollback), with tasks.md still [-] (anti-deadlock)
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "todo",
                "--write",
                "--repo-root",
                str(root),
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert data["tasks"]["1"]["status"] == "todo"
    assert data["tasks"]["1"]["transitions"] == ["todo", "in_progress", "todo"]

    # 3) todo -> in_progress while tasks.md is already [-] (anti-deadlock reverse order)
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "in_progress",
                "--write",
                "--repo-root",
                str(root),
            ]
        )
        == 0
    )
    capsys.readouterr()

    # 4) in_progress -> done after tasks.md already flipped to [x]
    tasks_path.write_text(
        "- [x] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [ ] 2. Tarefa B\n", encoding="utf-8"
    )
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "done",
                "--write",
                "--repo-root",
                str(root),
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert data["tasks"]["1"]["status"] == "done"
    assert data["tasks"]["1"]["transitions"] == [
        "todo",
        "in_progress",
        "todo",
        "in_progress",
        "done",
    ]
    assert validate_spec.validate_spec_dir(spec_dir, "specs/demo-feature", root=root) == []


def test_cli_transition_keeps_strict_parity_on_other_tasks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(
        spec_dir,
        tasks_text="- [ ] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [ ] 2. Tarefa B\n",
    )
    assert (
        validate_spec.main(
            ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
        )
        == 0
    )
    capsys.readouterr()
    # Flip task 2 out-of-band without updating sidecar
    (spec_dir / "tasks.md").write_text(
        "- [ ] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [x] 2. Tarefa B\n", encoding="utf-8"
    )
    sidecar_path = spec_dir / SIDECAR_NAME
    before = sidecar_path.read_text(encoding="utf-8")

    code = validate_spec.main(
        [
            "--transition",
            "specs/demo-feature",
            "1",
            "in_progress",
            "--write",
            "--repo-root",
            str(root),
        ]
    )
    out = capsys.readouterr().out

    assert code == 1
    assert "task 2" in out
    assert sidecar_path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    ("initial_state", "task_id", "target_status"),
    [
        (" ", "1", "done"),
        ("x", "1", "todo"),
        ("x", "1", "in_progress"),
        (" ", "999", "in_progress"),
        (" ", "1", "blocked"),
    ],
)
def test_cli_transition_rejects_invalid_requests_without_writing(
    tmp_path: Path,
    initial_state: str,
    task_id: str,
    target_status: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, spec_dir = _make_repo(tmp_path)
    _write_minimal_spec(
        spec_dir,
        tasks_text=f"- [{initial_state}] 1. Tarefa\n  - _Requisitos: 1.1_\n",
    )
    assert (
        validate_spec.main(
            ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root)]
        )
        == 0
    )
    capsys.readouterr()
    sidecar_path = spec_dir / SIDECAR_NAME
    before = sidecar_path.read_text(encoding="utf-8")

    code = validate_spec.main(
        [
            "--transition",
            "specs/demo-feature",
            task_id,
            target_status,
            "--write",
            "--repo-root",
            str(root),
        ]
    )
    capsys.readouterr()

    assert code == 1
    assert sidecar_path.read_text(encoding="utf-8") == before


def test_cli_transition_rejects_missing_sidecar_hash_mismatch_and_max_transitions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1) Missing sidecar
    root1, spec1 = _make_repo(tmp_path / "c1")
    _write_minimal_spec(spec1, tasks_text="- [ ] 1. Tarefa\n  - _Requisitos: 1.1_\n")
    assert (
        validate_spec.main(
            [
                "--transition",
                "specs/demo-feature",
                "1",
                "in_progress",
                "--write",
                "--repo-root",
                str(root1),
            ]
        )
        == 1
    )
    capsys.readouterr()
    assert not (spec1 / SIDECAR_NAME).exists()

    # 2) Hash mismatch
    root2, spec2 = _make_repo(tmp_path / "c2")
    _write_minimal_spec(spec2, tasks_text="- [ ] 1. Original\n  - _Requisitos: 1.1_\n")
    assert (
        validate_spec.main(
            ["--init-sidecar", "specs/demo-feature", "--write", "--repo-root", str(root2)]
        )
        == 0
    )
    capsys.readouterr()
    (spec2 / "tasks.md").write_text("- [ ] 1. Alterada\n  - _Requisitos: 1.1_\n", encoding="utf-8")
    before2 = (spec2 / SIDECAR_NAME).read_text(encoding="utf-8")
    code2 = validate_spec.main(
        [
            "--transition",
            "specs/demo-feature",
            "1",
            "in_progress",
            "--write",
            "--repo-root",
            str(root2),
        ]
    )
    out2 = capsys.readouterr().out
    assert code2 == 1
    assert "taskHash" in out2
    assert (spec2 / SIDECAR_NAME).read_text(encoding="utf-8") == before2

    # 3) Exceeds MAX_SIDECAR_TRANSITIONS (32)
    root3, spec3 = _make_repo(tmp_path / "c3")
    _write_minimal_spec(spec3, tasks_text="- [-] 1. Loop\n  - _Requisitos: 1.1_\n")
    tasks3 = validate_spec.parse_tasks((spec3 / "tasks.md").read_text(encoding="utf-8"))
    maxed = ["todo", "in_progress"] * 16  # len == 32, ends in in_progress
    _write_sidecar(
        spec3,
        _valid_sidecar(
            "demo-feature",
            tasks3,
            status_overrides={"1": "in_progress"},
            transitions_overrides={"1": maxed},
        ),
    )
    before3 = (spec3 / SIDECAR_NAME).read_text(encoding="utf-8")
    code3 = validate_spec.main(
        [
            "--transition",
            "specs/demo-feature",
            "1",
            "done",
            "--write",
            "--repo-root",
            str(root3),
        ]
    )
    out3 = capsys.readouterr().out
    assert code3 == 1
    assert "32" in out3
    assert (spec3 / SIDECAR_NAME).read_text(encoding="utf-8") == before3


def test_run_transition_sidecar_rejects_duplicate_task_ids_and_outside_root(
    tmp_path: Path,
) -> None:
    # 1) spec_dir outside repository root
    root, spec_dir = _make_repo(tmp_path)
    outside_dir = tmp_path / "outside-spec"
    outside_dir.mkdir()
    _write_minimal_spec(outside_dir, tasks_text="- [ ] 1. Tarefa\n  - _Requisitos: 1.1_\n")
    _write_sidecar(outside_dir, _valid_sidecar("outside-spec", [_make_task("1")]))
    code_out, msg_out = validate_spec.run_transition_sidecar(
        outside_dir, "1", "in_progress", root=root, write=True
    )
    assert code_out == 1
    assert "escapes" in msg_out.lower() or "root" in msg_out.lower()

    # 2) tasks.md with duplicate task IDs
    _write_minimal_spec(
        spec_dir,
        tasks_text="- [ ] 1. Tarefa A\n  - _Requisitos: 1.1_\n- [ ] 1. Tarefa B\n",
    )
    _write_sidecar(spec_dir, _valid_sidecar("demo-feature", [_make_task("1")]))
    sidecar_path = spec_dir / SIDECAR_NAME
    before = sidecar_path.read_text(encoding="utf-8")
    code_dup, msg_dup = validate_spec.run_transition_sidecar(
        spec_dir, "1", "in_progress", root=root, write=True
    )
    assert code_dup == 1
    assert "duplicate task id" in msg_dup.lower()
    assert sidecar_path.read_text(encoding="utf-8") == before
