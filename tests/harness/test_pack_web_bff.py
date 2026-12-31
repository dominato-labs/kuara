"""Unit tests for the web-bff static security gate (check_bff_security.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "harness" / "packs" / "web-bff" / "scripts" / "check_bff_security.py"


def _load_module() -> ModuleType:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_bff_security", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_bff_security"] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return target


@pytest.mark.parametrize(
    ("rel", "code", "expected_rule"),
    [
        (
            "app/auth.py",
            'def login(resp):\n    resp.set_cookie("session", "v", httponly=True, secure=True)\n',
            "BFF-COOKIE-PREFIX",
        ),
        (
            "app/auth.py",
            "def login(resp):\n"
            '    resp.set_cookie(key="access_token", value="v", httponly=True, secure=True)\n',
            "BFF-COOKIE-PREFIX",
        ),
        (
            "src/auth.ts",
            "export function login(res: any) {\n"
            '  res.cookie("refresh_token", "v", '
            '{ httpOnly: true, secure: true, sameSite: "lax" });\n'
            "}\n",
            "BFF-COOKIE-PREFIX",
        ),
        (
            "app/auth.py",
            "def login(resp):\n"
            '    resp.set_cookie("__Host-session", "v", httponly=False, secure=True)\n',
            "BFF-COOKIE-FLAGS",
        ),
        (
            "app/auth.py",
            "def login(resp):\n"
            '    resp.set_cookie("__Host-session", "v", httponly=True, secure=False)\n',
            "BFF-COOKIE-FLAGS",
        ),
        (
            "app/auth.py",
            'def login(resp):\n    resp.set_cookie("__Host-session", "v", httponly=True)\n',
            "BFF-COOKIE-FLAGS",
        ),
        (
            "app/auth.py",
            'def login(resp):\n    resp.set_cookie("__Host-session", "v", samesite="none")\n',
            "BFF-COOKIE-FLAGS",
        ),
        (
            "src/auth.js",
            "function login(res) {\n"
            '  res.cookie("__Host-sid", "v", { httpOnly: false, secure: true });\n'
            "}\n",
            "BFF-COOKIE-FLAGS",
        ),
        (
            "src/auth.ts",
            "function login(cookies: any) {\n"
            '  cookies.set("__Host-auth", "v", { httpOnly: true });\n'
            "}\n",
            "BFF-COOKIE-FLAGS",
        ),
        (
            "app/views.py",
            "@csrf_exempt\ndef update_profile(request):\n    return None\n",
            "BFF-CSRF-DISABLED",
        ),
        (
            "app/settings.py",
            "WTF_CSRF_ENABLED = False\n",
            "BFF-CSRF-DISABLED",
        ),
        (
            "src/bff.ts",
            "export const config = { csrf: false };\n",
            "BFF-CSRF-DISABLED",
        ),
        (
            "src/client.ts",
            'localStorage.setItem("access_token", payload.token);\n',
            "BFF-JWT-STORAGE",
        ),
        (
            "src/client.js",
            'sessionStorage.setItem("jwt", payload.jwt);\n',
            "BFF-JWT-STORAGE",
        ),
        (
            "src/client.tsx",
            'localStorage.setItem("id_token", data.idToken);\n',
            "BFF-JWT-STORAGE",
        ),
    ],
)
def test_bff_security_detects_violations(
    tmp_path: Path, rel: str, code: str, expected_rule: str, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path, rel, code)

    rc = mod.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out + capsys.readouterr().err

    assert rc == 1
    assert f"[{expected_rule}]" in out
    assert rel in out


def test_bff_security_accepts_compliant_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(
        tmp_path,
        "app/auth.py",
        "def login(resp):\n"
        "    resp.set_cookie(\n"
        '        "__Host-session",\n'
        '        "opaque-id",\n'
        "        httponly=True,\n"
        "        secure=True,\n"
        '        samesite="lax",\n'
        '        path="/",\n'
        "    )\n",
    )
    _write(
        tmp_path,
        "src/auth.ts",
        "export function login(res: any) {\n"
        '  res.cookie("__Host-session", "opaque", {\n'
        "    httpOnly: true,\n"
        "    secure: true,\n"
        '    sameSite: "lax",\n'
        '    path: "/",\n'
        "  });\n"
        '  localStorage.setItem("theme", "dark");\n'
        "}\n"
        "// localStorage.setItem('access_token', 'ignored-comment')\n",
    )

    rc = mod.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out

    assert rc == 0
    assert "PASSED" in out


def test_bff_security_returns_zero_without_bff_surface(tmp_path: Path) -> None:
    mod = _load_module()
    _write(tmp_path, "src/math.py", "def add(a: int, b: int) -> int:\n    return a + b\n")
    _write(tmp_path, "src/util.ts", "export const sum = (a: number, b: number) => a + b;\n")

    assert mod.main(["--root", str(tmp_path)]) == 0


def test_bff_security_skips_test_directories_and_test_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(
        tmp_path,
        "tests/test_auth.py",
        'def test_session(client):\n    client.cookies.set("session", "abc")\n',
    )
    _write(
        tmp_path,
        "backend/tests/test_session.py",
        'def test_cookie(resp):\n    resp.set_cookie("access_token", "tok")\n',
    )
    _write(
        tmp_path,
        "test/auth_test.py",
        "WTF_CSRF_ENABLED = False\n",
    )
    _write(
        tmp_path,
        "frontend/__tests__/auth.test.ts",
        'localStorage.setItem("access_token", "tok");\n',
    )
    _write(
        tmp_path,
        "src/auth.spec.ts",
        'res.cookie("session", "tok", { httpOnly: false });\n',
    )
    _write(
        tmp_path,
        "src/test_cookies.py",
        'def test_helper(client):\n    client.cookies.set("auth_token", "tok")\n',
    )
    _write(
        tmp_path,
        "tests/conftest.py",
        'def make_client(client):\n    client.cookies.set("session", "tok")\n',
    )

    rc = mod.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out + capsys.readouterr().err

    assert rc == 0, out
    assert "PASSED: 0 file(s) checked" in out


def test_bff_security_still_blocks_production_code_alongside_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(
        tmp_path,
        "tests/test_auth.py",
        'def test_session(client):\n    client.cookies.set("session", "abc")\n',
    )
    _write(
        tmp_path,
        "src/app.py",
        'def handler(client):\n    client.cookies.set("session", "abc")\n',
    )
    _write(
        tmp_path,
        "core/auth.py",
        'def login(resp):\n    resp.set_cookie("auth_token", "tok")\n',
    )
    _write(
        tmp_path,
        "src/attestation.py",
        'def issue(resp):\n    resp.set_cookie("__Host-session", "tok", httponly=False)\n',
    )

    rc = mod.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out + capsys.readouterr().err

    assert rc == 1
    assert "tests/test_auth.py" not in out
    assert "src/app.py:2 [BFF-COOKIE-PREFIX]" in out
    assert "src/app.py:2 [BFF-COOKIE-FLAGS]" in out
    assert "core/auth.py:2 [BFF-COOKIE-PREFIX]" in out
    assert "core/auth.py:2 [BFF-COOKIE-FLAGS]" in out
    assert "src/attestation.py:2 [BFF-COOKIE-FLAGS]" in out
