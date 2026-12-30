"""Tests for the bi-pbip Contrib Pack under harness/packs-contrib/bi-pbip/."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import check_structure
import config
import pytest

REPO_ROOT = config.REPO_ROOT
PACK_DIR = REPO_ROOT / "harness" / "packs-contrib" / "bi-pbip"
RULE_PATH = PACK_DIR / "rules" / "bi-pbip.md"
SCRIPT_PATH = PACK_DIR / "scripts" / "check_pbip_sanity.py"
MAX_RULE_BYTES = 24_000


def _load_pbip_mod() -> Any:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_pbip_sanity_contrib", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_pbip_sanity_contrib"] = module
    spec.loader.exec_module(module)
    return module


def test_bi_pbip_contrib_manifest_rule_and_skills() -> None:
    assert not (REPO_ROOT / "harness" / "packs" / "bi-pbip").exists()
    assert PACK_DIR.is_dir()

    pack = config.load_pack(REPO_ROOT, "bi-pbip")
    assert pack.name == "bi-pbip"
    assert pack.root == PACK_DIR
    assert pack.rules == ("rules/bi-pbip.md",)
    assert pack.skills == ("powerbi-pbip-tmdl", "dataviz-accessibility-darkmode")
    assert pack.recommended_mcps == ("microsoft-learn", "powerbi-authoring-ro")
    assert pack.agents == ()

    assert len(pack.gates) == 1
    gate = pack.gates[0]
    assert gate.name == "pbip-sanity"
    assert gate.fast is True
    assert gate.group == "stack"
    assert gate.timeout == 120
    assert gate.command == (
        "python",
        "harness/packs-contrib/bi-pbip/scripts/check_pbip_sanity.py",
        "--changed-only",
    )
    assert SCRIPT_PATH.is_file()

    assert RULE_PATH.is_file()
    assert len(RULE_PATH.read_bytes()) < MAX_RULE_BYTES
    text = RULE_PATH.read_text(encoding="utf-8")
    meta = check_structure.parse_front_matter(text)
    assert meta is not None
    assert meta.get("trigger") == "glob"
    assert check_structure.check_rule_file(RULE_PATH, REPO_ROOT) == []
    for skill in pack.skills:
        assert skill in text
        assert (REPO_ROOT / "plugin" / "skills" / skill / "SKILL.md").is_file()


def test_bi_pbip_contrib_pbip_sanity_gate_execution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_pbip_mod()

    valid_tmdl = tmp_path / "Sales.tmdl"
    valid_tmdl.write_text(
        "table Sales\n\tmeasure Total = SUM(Sales[Amount])\n",
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 0
    assert "PBIP SANITY CHECK PASSED" in capsys.readouterr().out

    bad_tmdl = tmp_path / "Bad.tmdl"
    bad_tmdl.write_text(
        "table Bad\n  measure Total = SUM(Bad[Amount])\n",
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "Bad.tmdl:2:" in err

    bad_tmdl.unlink()
    synthetic_email = "ana" + "@exemplo.com"
    visual = tmp_path / "visual.json"
    visual.write_text(
        '{"filters": [{"value": "' + synthetic_email + '"}]}',
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 1
    err2 = capsys.readouterr().err
    assert "visual.json:" in err2
