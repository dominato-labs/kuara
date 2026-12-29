"""Measure what Antigravity sends to hook commands (stdlib only).

Writes raw payloads only to the OS temp directory (NEVER inside the repository),
and `--summary` outputs only event name, tool name and key names.

  python tools/dump_hook_payload.py <label>     # append stdin JSON to temp log, exit 0
  python tools/dump_hook_payload.py --summary   # label | event | tool | keys
  python tools/dump_hook_payload.py --clear     # delete the temp log
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import cast

LOG_PATH = Path(tempfile.gettempdir()) / "harness-hook-payload.jsonl"


def record(label: str, raw: str, log: Path = LOG_PATH) -> None:
    entry = {"label": label, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "raw": raw}
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def _keys(value: object) -> str:
    return ", ".join(sorted(cast(dict[str, object], value))) if isinstance(value, dict) else "-"


def summarize(raw: str) -> str:
    try:
        data: object = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return "(invalid JSON)"
    if not isinstance(data, dict):
        return "(not an object)"
    payload = cast(dict[str, object], data)
    call = payload.get("toolCall")
    if isinstance(call, dict):
        tool_call = cast(dict[str, object], call)
        tool = tool_call.get("name", "-")
        args = tool_call.get("args")
    else:
        tool, args = "-", None
    event = payload.get("hookEventName") or payload.get("hook_event_name") or "-"
    return f"{event} | {tool} | {_keys(args)} | top-level: {_keys(payload)}"


def main(argv: Sequence[str] | None = None, log: Path = LOG_PATH) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--clear"]:
        log.unlink(missing_ok=True)
        return 0
    if args == ["--summary"]:
        lines = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
        for line in lines:
            entry = cast(dict[str, str], json.loads(line))
            print(f"{entry['label']} | {summarize(entry['raw'])}")
        print(f"({len(lines)} payload(s) in {log})")
        return 0
    record(
        args[0] if args else "unlabeled",
        sys.stdin.buffer.read().decode("utf-8-sig", "replace"),
        log,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
