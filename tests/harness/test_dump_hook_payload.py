"""Tests for the payload measurement tool (tools/dump_hook_payload.py)."""

import io
import json
import sys
import types
from pathlib import Path

import dump_hook_payload as dump
import pytest
from payload_fixtures import raw

FIXED_TIME = "2000-01-01T00:00:00"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the recorded timestamp deterministic instead of reading the real clock."""

    def strftime(_format: str) -> str:
        return FIXED_TIME

    monkeypatch.setattr(dump, "time", types.SimpleNamespace(strftime=strftime))


def test_record_and_summary_never_expose_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "payloads.jsonl"

    dump.record("ag-pre", raw("antigravity", "write_to_file"), log)
    dump.record("ag-post", raw("antigravity", "post_ide_no_toolcall"), log)
    dump.record("broken", "{not json", log)
    dump.record("list", "[1, 2]", log)
    assert dump.main(["--summary"], log=log) == 0

    out = capsys.readouterr().out
    assert "ag-pre | - | write_to_file | CodeContent, Description, Overwrite, TargetFile" in out
    assert "ag-post | PostToolUse | - | - | top-level: conversationId, hookEventName" in out
    assert "broken | (invalid JSON)" in out
    assert "list | (not an object)" in out
    assert "(4 payload(s) in" in out
    for value in ("VALUE = 1", "/workspace/repo", "ec33ebf9", "model-x", "/home/dev"):
        assert value not in out


def test_record_keeps_the_raw_payload_in_the_log(tmp_path: Path) -> None:
    log = tmp_path / "nested" / "payloads.jsonl"

    dump.record("ag-pre", '{"a": 1}', log)

    entry = json.loads(log.read_text(encoding="utf-8"))
    assert entry == {"label": "ag-pre", "time": FIXED_TIME, "raw": '{"a": 1}'}


def test_main_records_stdin_under_the_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "payloads.jsonl"
    stdin = io.TextIOWrapper(io.BytesIO(b'\xef\xbb\xbf{"toolCall": {}}'), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)

    assert dump.main(["pre"], log=log) == 0
    assert json.loads(log.read_text(encoding="utf-8"))["raw"] == '{"toolCall": {}}'


def test_summary_without_a_log_reports_zero_payloads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert dump.main(["--summary"], log=tmp_path / "missing.jsonl") == 0
    assert "(0 payload(s) in" in capsys.readouterr().out


def test_default_log_is_outside_the_repository() -> None:
    repo = Path(dump.__file__).resolve().parents[1]

    assert repo not in dump.LOG_PATH.resolve().parents


def test_clear_removes_the_log(tmp_path: Path) -> None:
    log = tmp_path / "payloads.jsonl"
    dump.record("x", "{}", log)

    assert dump.main(["--clear"], log=log) == 0
    assert not log.exists()
    assert dump.main(["--clear"], log=log) == 0
