"""Tests for the web-ui pack hybrid gate (check_web_ui.py)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol, cast

import config
import pytest
import verify

SCRIPT_PATH = config.REPO_ROOT / "harness" / "packs" / "web-ui" / "scripts" / "check_web_ui.py"


class _RunnerProto(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


class _WebUiBaselineProto(Protocol):
    max_raw_primitives: int
    max_css_file_lines: int
    max_css_important: int
    max_unresponsive_grids: int


class _WebUiConfigProto(Protocol):
    strict_csp: bool
    primitives_dir: str | None
    primitive_exempt_globs: tuple[str, ...]
    baseline: _WebUiBaselineProto


class _WebUiModule(Protocol):
    ConfigError: type[Exception]
    UI_EXTENSIONS: frozenset[str]
    MARKUP_EXTENSIONS: frozenset[str]

    def resolve_node_binary(
        self,
        name: str,
        root: Path,
        *,
        which: Callable[[str], str | None] | None = None,
        is_windows: bool | None = None,
    ) -> str | None: ...

    def collect_target_files(
        self,
        root: Path,
        explicit_paths: Sequence[str] = (),
    ) -> tuple[list[Path], list[Path], list[Path]]: ...

    def load_web_ui_config(self, root: Path) -> _WebUiConfigProto: ...

    def detect_primitives_dir(self, root: Path) -> str | None: ...

    def extract_line_waivers(self, text: str) -> dict[int, set[str]]: ...

    def is_waived(self, waivers: dict[int, set[str]], line: int, rule: str) -> bool: ...

    def scan_css_text(self, text: str, rel_path: str) -> list[object]: ...

    def scan_markup_text(self, text: str, rel_path: str) -> list[object]: ...

    def scan_dtcg_text(self, text: str, rel_path: str) -> list[object]: ...

    def main(
        self,
        argv: Sequence[str] | None = None,
        *,
        which: Callable[[str], str | None] | None = None,
        runner: _RunnerProto | None = None,
    ) -> int: ...


def _load_module() -> _WebUiModule:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_web_ui", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_web_ui"] = module
    spec.loader.exec_module(module)
    return cast(_WebUiModule, module)


def _no_which(_name: str) -> str | None:
    return None


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_web_ui_pack_registers_sanity_gate() -> None:
    pack = config.load_pack(config.REPO_ROOT, "web-ui")
    gates = {gate.name: gate for gate in pack.gates}

    assert "web-ui-sanity" in gates
    gate = gates["web-ui-sanity"]
    assert gate.group == "stack"
    assert gate.fast is True
    assert gate.timeout == 180
    assert gate.requires_glob == (
        "**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, "
        "**/*.svelte, **/*.astro, **/*tokens*.json"
    )
    assert gate.command == ("python", "harness/packs/web-ui/scripts/check_web_ui.py")
    assert any(
        word in gate.hint.lower() for word in ("corrija", "viola", "acessibilidade", "tokens")
    )


@pytest.mark.parametrize(
    ("rel_path", "should_run"),
    [
        ("README.md", False),
        ("src/app.py", False),
        ("design/theme.tokens.json", True),
        ("tokens.json", True),
        ("public/index.html", True),
        ("src/styles/main.css", True),
        ("src/components/Button.tsx", True),
        ("src/components/Card.jsx", True),
        ("src/views/Home.vue", True),
        ("src/routes/Page.svelte", True),
        ("src/pages/index.astro", True),
        ("scripts/tool.py", False),
    ],
)
def test_web_ui_sanity_skip_reason_follows_requires_glob(
    tmp_path: Path, rel_path: str, should_run: bool
) -> None:
    pack = config.load_pack(config.REPO_ROOT, "web-ui")
    gate = next(g for g in pack.gates if g.name == "web-ui-sanity")
    _write(tmp_path / rel_path, "{}\n")

    reason = verify.skip_reason(gate, tmp_path)

    if should_run:
        assert reason is None
    else:
        assert reason is not None


def test_resolve_node_binary_windows_and_posix_order(tmp_path: Path) -> None:
    mod = _load_module()
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    cmd_bin = bin_dir / "biome.cmd"
    exe_bin = bin_dir / "biome.exe"
    posix_bin = bin_dir / "biome"
    exe_bin.write_text("", encoding="utf-8")
    posix_bin.write_text("", encoding="utf-8")
    cmd_bin.write_text("", encoding="utf-8")

    resolved_win = mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=True)
    resolved_posix = mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=False)

    assert resolved_win == str(cmd_bin.resolve())
    assert resolved_posix == str(posix_bin.resolve())

    cmd_bin.unlink()
    assert mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=True) == str(
        exe_bin.resolve()
    )


def test_resolve_node_binary_rejects_escaping_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    bin_dir = project / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    outside = tmp_path / "outside.cmd"
    outside.write_text("@echo off\n", encoding="utf-8")
    link = bin_dir / "biome.cmd"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        link.write_text("", encoding="utf-8")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert mod.resolve_node_binary("biome", project, which=_no_which, is_windows=True) is None
    assert (
        mod.resolve_node_binary(
            "biome",
            project,
            which=lambda name: f"/usr/bin/{name}",
            is_windows=True,
        )
        == "/usr/bin/biome"
    )


def test_prefer_binary_runs_biome_and_stylelint_with_timeouts(tmp_path: Path) -> None:
    mod = _load_module()
    _write(tmp_path / "src" / "app.css", ".btn { transition: opacity 150ms ease; }\n")
    _write(tmp_path / "index.html", '<html lang="pt-BR"><body><button>OK</button></body></html>\n')

    calls: list[tuple[list[str], Path, int]] = []

    def fake_which(name: str) -> str | None:
        return {"biome": "/usr/bin/biome", "stylelint": "/usr/bin/stylelint"}.get(name)

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(["--root", str(tmp_path)], which=fake_which, runner=fake_runner)

    assert rc == 0
    assert len(calls) == 2
    biome_argv, biome_cwd, biome_timeout = calls[0]
    stylelint_argv, stylelint_cwd, stylelint_timeout = calls[1]
    assert biome_argv[:2] == ["/usr/bin/biome", "check"]
    assert set(biome_argv[2:]) == {"index.html", "src/app.css"}
    assert biome_cwd.resolve() == tmp_path.resolve()
    assert biome_timeout == 60
    assert stylelint_argv == ["/usr/bin/stylelint", "src/app.css"]
    assert stylelint_cwd.resolve() == tmp_path.resolve()
    assert stylelint_timeout == 60


def test_prefer_binary_runs_playwright_only_with_valid_axe_package_and_specs(
    tmp_path: Path,
) -> None:
    mod = _load_module()
    _write(tmp_path / "index.html", '<html lang="en"><body><button>Go</button></body></html>\n')
    _write(tmp_path / "tests" / "home.a11y.spec.ts", "export {};\n")
    axe_dir = tmp_path / "node_modules" / "@axe-core" / "playwright"
    axe_dir.mkdir(parents=True)
    (axe_dir / "package.json").write_text('{"name":"@axe-core/playwright"}', encoding="utf-8")

    calls: list[tuple[list[str], Path, int]] = []

    def fake_which(name: str) -> str | None:
        return "/usr/bin/playwright" if name == "playwright" else None

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(["--root", str(tmp_path)], which=fake_which, runner=fake_runner)

    assert rc == 0
    assert calls == [
        (["/usr/bin/playwright", "test", "tests/home.a11y.spec.ts"], tmp_path.resolve(), 120)
    ]


def test_prefer_binary_rejects_escaping_axe_core_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    _write(project / "index.html", '<html lang="en"><body><button>Go</button></body></html>\n')
    _write(project / "tests" / "home.axe.spec.ts", "export {};\n")
    scope_dir = project / "node_modules" / "@axe-core"
    axe_pkg = scope_dir / "playwright"
    scope_dir.mkdir(parents=True)
    outside = tmp_path / "outside-axe"
    outside.mkdir()
    try:
        os.symlink(outside, axe_pkg, target_is_directory=True)
    except (OSError, NotImplementedError):
        axe_pkg.mkdir(parents=True)
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == axe_pkg:
                return real_resolve(outside, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(project)],
        which=lambda name: "/usr/bin/playwright" if name == "playwright" else None,
        runner=fake_runner,
    )

    assert rc == 0
    assert calls == []


def test_default_runner_uses_shell_false_and_explicit_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    _write(tmp_path / "style.css", ".ok { opacity: 1; }\n")
    seen: list[tuple[list[str], Path | str | None, bool, int | None]] = []

    def fake_subprocess_run(
        argv: Sequence[str],
        *,
        cwd: Path | str | None = None,
        capture_output: bool = False,
        text: bool = False,
        encoding: str | None = None,
        errors: str | None = None,
        shell: bool = False,
        timeout: int | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        seen.append((list(argv), cwd, shell, timeout))
        assert capture_output is True
        assert text is True
        assert check is False
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/biome" if name == "biome" else None,
    )

    assert rc == 0
    assert seen == [(["/usr/bin/biome", "check", "style.css"], tmp_path.resolve(), False, 60)]


def test_prefer_binary_skips_playwright_without_axe_specs_or_package(tmp_path: Path) -> None:
    mod = _load_module()
    _write(tmp_path / "index.html", '<html lang="en"><body><button>Go</button></body></html>\n')
    _write(tmp_path / "tests" / "home.axe.spec.ts", "export {};\n")

    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/playwright" if name == "playwright" else None,
        runner=fake_runner,
    )

    assert rc == 0
    assert calls == []


def test_prefer_binary_fails_on_timeout_and_oserror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "style.css", "body { color: #111; }\n")

    def timeout_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(list(argv), timeout)

    rc_timeout = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/stylelint" if name == "stylelint" else None,
        runner=timeout_runner,
    )
    err_timeout = capsys.readouterr().err
    assert rc_timeout == 1
    assert "stylelint" in err_timeout
    assert "timed out" in err_timeout.lower()

    def os_error_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise OSError("permission denied")

    rc_os = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/biome" if name == "biome" else None,
        runner=os_error_runner,
    )
    err_os = capsys.readouterr().err
    assert rc_os == 1
    assert "biome" in err_os


def test_stdlib_fallback_passes_clean_files_and_prints_info(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "styles.css",
        ".card {\n  transition: transform 200ms ease, opacity 200ms ease;\n"
        "  min-height: 100dvh;\n  height: min(100vh, 100svh);\n}\n",
    )
    _write(
        tmp_path / "design.tokens.json",
        json.dumps(
            {
                "color": {
                    "$type": "color",
                    "surface": {
                        "$value": "oklch(0.98 0.01 240)",
                        "$description": "Canvas background",
                    },
                },
                "space": {
                    "sm": {"$value": "0.5rem", "$type": "dimension"},
                },
            }
        ),
    )
    _write(
        tmp_path / "page.html",
        '<!doctype html>\n<html lang="pt-BR">\n<body>\n'
        '  <img src="logo.webp" alt="Kuara" />\n'
        '  <img src="sep.svg" alt="" />\n'
        '  <button aria-label="Fechar"><svg></svg></button>\n'
        '  <a href="/docs">Documentacao</a>\n'
        '  <label for="email">Email</label>\n'
        '  <input id="email" type="email" />\n'
        '  <label>Nome <input type="text" /></label>\n'
        '  <input type="hidden" name="csrf" />\n'
        '  <input type="submit" value="Enviar" />\n'
        "</body>\n</html>\n",
    )
    _write(
        tmp_path / "Button.tsx",
        "export function Form() {\n"
        "  return (\n"
        "    <>\n"
        '      <button onClick={() => console.log("ok")}>Salvar</button>\n'
        '      <label htmlFor="search">Busca</label>\n'
        '      <input id="search" type="search" />\n'
        '      <input type="text" aria-label="Filtro" />\n'
        "    </>\n"
        "  );\n"
        "}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out

    assert "[web-ui-sanity] INFO:" in out


def test_stdlib_fallback_css_violations(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mod = _load_module()
    _write(
        tmp_path / "app.css",
        ".hero {\n  transition: all 0.2s ease;\n  min-height: 100vh;\n}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "app.css:2: [css-no-transition-all]" in out
    assert "app.css:3: [css-no-raw-100vh]" in out


@pytest.mark.parametrize(
    "payload",
    [
        "{invalid json",
        json.dumps({"color": {"primary": {"value": "#fff", "type": "color"}}}),
        json.dumps({"color": {"primary": {"$value": "#fff"}}}),
        json.dumps({"color": {"primary": {"$type": "color"}}}),
        json.dumps({"color": {"primary": {"$value": "#fff", "$type": "unknown-type"}}}),
        json.dumps(["not", "an", "object"]),
    ],
)
def test_stdlib_fallback_dtcg_token_violations(
    tmp_path: Path, payload: str, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:" in out
    assert "[dtcg-token-schema]" in out


@pytest.mark.parametrize(
    ("filename", "content", "expected_rule"),
    [
        ("a.html", '<html lang="en"><body><img src="x.png"></body></html>\n', "a11y-img-alt"),
        ("b.html", "<html><body><p>Oi</p></body></html>\n", "a11y-html-lang"),
        (
            "c.html",
            '<html lang="en"><body><button><svg></svg></button></body></html>\n',
            "a11y-empty-interactive",
        ),
        (
            "d.tsx",
            'export const X = () => <a href="/home"></a>;\n',
            "a11y-empty-interactive",
        ),
        (
            "e.vue",
            '<template><button type="button">   </button></template>\n',
            "a11y-empty-interactive",
        ),
        (
            "f.html",
            '<html lang="en"><body><input type="text" name="user" /></body></html>\n',
            "a11y-input-label",
        ),
        (
            "g.jsx",
            'export const Y = () => <input type="email" placeholder="Email" />;\n',
            "a11y-input-label",
        ),
    ],
)
def test_stdlib_fallback_a11y_violations(
    tmp_path: Path,
    filename: str,
    content: str,
    expected_rule: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / filename, content)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"{filename}:" in out
    assert f"[{expected_rule}]" in out


def test_stdlib_checks_still_run_when_external_binary_passes(tmp_path: Path) -> None:
    mod = _load_module()
    _write(tmp_path / "bad.css", ".x { transition: all 1s; }\n")

    def passing_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/biome" if name == "biome" else None,
        runner=passing_runner,
    )

    assert rc == 1


def test_collect_target_files_ignores_symlink_escaping_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.css"
    outside.write_text(".x { transition: all 1s; }\n", encoding="utf-8")
    escaped_file = project / "escaped.css"
    escaped_file.write_text("/* placeholder */\n", encoding="utf-8")
    safe_file = project / "safe.css"
    safe_file.write_text(".ok { color: inherit; }\n", encoding="utf-8")

    real_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        if self.name == "escaped.css":
            return real_resolve(outside, strict=strict)
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)
    ui_files, token_files, axe_specs = mod.collect_target_files(project)

    assert ui_files == [safe_file.resolve()]
    assert token_files == []
    assert axe_specs == []


def test_collect_target_files_ignores_test_and_docs_files_but_keeps_axe_specs(
    tmp_path: Path,
) -> None:
    mod = _load_module()
    prod_tsx = _write(tmp_path / "src" / "App.tsx", 'export const App = () => <img src="a.png" />;')
    prod_docs_route = _write(
        tmp_path / "src" / "pages" / "docs" / "index.tsx",
        'export const DocsPage = () => <img src="b.png" />;',
    )
    prod_html = _write(tmp_path / "index.html", "<html><body>Hi</body></html>")
    _write(
        tmp_path / "src" / "test" / "aboutSectionCarousel.test.tsx",
        'const xssPayload = "<img src=x onerror=alert(1)>";\n',
    )
    _write(
        tmp_path / "src" / "components" / "Card.spec.tsx",
        'const html = "<img src=x>";\n',
    )
    _write(tmp_path / "tests" / "unit" / "helper.tsx", '<img src="x" />')
    _write(tmp_path / "__tests__" / "widget.jsx", '<img src="x" />')
    _write(tmp_path / "e2e" / "fixture.tsx", '<img src="x" />')
    _write(tmp_path / "fixtures" / "sample.html", "<html><body>fixture</body></html>")
    _write(
        tmp_path / "docs" / "brand_kit" / "Kit de Marca Sakura.dc.html",
        "<html><body>Brand Kit</body></html>",
    )
    axe_spec = _write(tmp_path / "tests" / "home.a11y.spec.ts", "test('a11y', () => {});\n")

    ui_files, token_files, axe_specs = mod.collect_target_files(tmp_path)

    assert set(ui_files) == {prod_tsx.resolve(), prod_docs_route.resolve(), prod_html.resolve()}
    assert token_files == []
    assert axe_specs == [axe_spec.resolve()]


def test_main_ignores_test_and_docs_false_positives_and_catches_prod_violations(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "index.html", '<html lang="pt-BR"><body><main>OK</main></body></html>')
    _write(
        tmp_path / "src" / "App.tsx",
        'export const App = () => <img src="logo.png" alt="Logo" />;\n',
    )
    _write(
        tmp_path / "src" / "test" / "aboutSectionCarousel.test.tsx",
        'const xssPayload = "<img src=x onerror=alert(1)>";\n',
    )
    _write(
        tmp_path / "src" / "test" / "faqSection.test.tsx",
        "const item = { title: '<img src=x onerror=alert(\"title\")>' };\n",
    )
    _write(
        tmp_path / "docs" / "brand_kit" / "Kit de Marca Sakura.dc.html",
        "<html><body>Brand Kit</body></html>\n",
    )

    rc_clean = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_clean = capsys.readouterr().out
    assert rc_clean == 0, out_clean

    _write(tmp_path / "src" / "App.tsx", 'export const App = () => <img src="hero.png" />;\n')
    rc_bad = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_bad = capsys.readouterr().out
    assert rc_bad == 1
    assert "[a11y-img-alt]" in out_bad
    assert "src/App.tsx" in out_bad


# ---------------------------------------------------------------------------
# Task 1: [web_ui] config loader, bounded reads, primitives auto-detection,
#         local waivers, and .svelte / .astro discovery.
# ---------------------------------------------------------------------------


def test_load_web_ui_config_defaults_when_absent(tmp_path: Path) -> None:
    mod = _load_module()
    cfg = mod.load_web_ui_config(tmp_path)

    assert cfg.strict_csp is False
    assert cfg.primitives_dir is None
    assert cfg.primitive_exempt_globs == ()
    assert cfg.baseline.max_raw_primitives == 0
    assert cfg.baseline.max_css_file_lines == 800
    assert cfg.baseline.max_css_important == 0
    assert cfg.baseline.max_unresponsive_grids == 0


def test_load_web_ui_config_precedence_and_values(tmp_path: Path) -> None:
    mod = _load_module()
    _write(
        tmp_path / "harness.toml",
        "[web_ui]\n"
        "strict_csp = false\n"
        'primitives_dir = "src/legacy-ui"\n'
        'primitive_exempt_globs = ["src/vendor/**"]\n'
        "[web_ui.baseline]\n"
        "max_raw_primitives = 50\n"
        "max_css_file_lines = 1200\n"
        "max_css_important = 20\n"
        "max_unresponsive_grids = 10\n",
    )

    cfg_root = mod.load_web_ui_config(tmp_path)
    assert cfg_root.strict_csp is False
    assert cfg_root.primitives_dir == "src/legacy-ui"
    assert cfg_root.primitive_exempt_globs == ("src/vendor/**",)
    assert cfg_root.baseline.max_raw_primitives == 50
    assert cfg_root.baseline.max_css_file_lines == 1200
    assert cfg_root.baseline.max_css_important == 20
    assert cfg_root.baseline.max_unresponsive_grids == 10

    _write(
        tmp_path / ".harness" / "config.toml",
        "[web_ui]\n"
        "strict_csp = true\n"
        'primitives_dir = "src/components/ui"\n'
        'primitive_exempt_globs = ["src/pages/admin/**", "src/embed/*.tsx"]\n'
        "[web_ui.baseline]\n"
        "max_raw_primitives = 5\n"
        "max_css_file_lines = 600\n"
        "max_css_important = 2\n"
        "max_unresponsive_grids = 1\n",
    )

    cfg_harness = mod.load_web_ui_config(tmp_path)
    assert cfg_harness.strict_csp is True
    assert cfg_harness.primitives_dir == "src/components/ui"
    assert cfg_harness.primitive_exempt_globs == ("src/pages/admin/**", "src/embed/*.tsx")
    assert cfg_harness.baseline.max_raw_primitives == 5
    assert cfg_harness.baseline.max_css_file_lines == 600
    assert cfg_harness.baseline.max_css_important == 2
    assert cfg_harness.baseline.max_unresponsive_grids == 1


@pytest.mark.parametrize(
    "toml_text",
    [
        "[web_ui\nbroken = true\n",
        "[web_ui.baseline]\nmax_raw_primitives = true\n",
        "[web_ui.baseline]\nmax_css_important = -1\n",
        "[web_ui.baseline]\nmax_css_file_lines = -10\n",
        "[web_ui.baseline]\nmax_unresponsive_grids = false\n",
        '[web_ui]\nstrict_csp = "true"\n',
        '[web_ui]\nprimitives_dir = "../outside"\n',
        '[web_ui]\nprimitives_dir = "/etc/passwd"\n',
        '[web_ui]\nprimitive_exempt_globs = ["../escape/*.tsx"]\n',
        '[web_ui]\nprimitive_exempt_globs = ["/abs/path/*.tsx"]\n',
    ],
)
def test_load_web_ui_config_rejects_invalid_toml_and_types(
    tmp_path: Path,
    toml_text: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "harness.toml", toml_text)

    with pytest.raises(mod.ConfigError):
        mod.load_web_ui_config(tmp_path)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 2
    assert "[web-ui-sanity] ERROR:" in err


def test_load_web_ui_config_rejects_symlink_in_intermediate_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    project.mkdir()
    outside_dir = tmp_path / "outside_harness"
    _write(outside_dir / "config.toml", "[web_ui]\nstrict_csp = true\n")
    os.symlink(outside_dir, project / ".harness", target_is_directory=True)

    with pytest.raises(mod.ConfigError):
        mod.load_web_ui_config(project)

    rc = mod.main(["--root", str(project)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 2
    assert "symlink" in err.lower()


def test_load_web_ui_config_rejects_escaping_file_symlink(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    project.mkdir()
    outside_cfg = tmp_path / "outside.toml"
    outside_cfg.write_text("[web_ui]\nstrict_csp = true\n", encoding="utf-8")
    os.symlink(outside_cfg, project / "harness.toml")

    with pytest.raises(mod.ConfigError):
        mod.load_web_ui_config(project)

    rc = mod.main(["--root", str(project)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 2
    assert "symlink" in err.lower()


def test_load_web_ui_config_rejects_oversized_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    config_max_bytes = cast(int, vars(mod)["_CONFIG_MAX_BYTES"])
    oversized = "# " + ("a" * config_max_bytes) + "\n"
    _write(tmp_path / "harness.toml", oversized)

    with pytest.raises(mod.ConfigError):
        mod.load_web_ui_config(tmp_path)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 2
    assert "[web-ui-sanity] ERROR:" in err


def test_read_bounded_text_enforces_max_bytes_and_main_returns_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    ns = vars(mod)
    max_source_bytes = cast(int, ns["_MAX_SOURCE_BYTES"])
    read_bounded = cast(Callable[[Path, int], str], ns["_read_bounded_text"])
    assert max_source_bytes == 2 * 1024 * 1024

    target = _write(tmp_path / "sample.css", "body { color: #111; }\n")
    assert read_bounded(target, 64) == "body { color: #111; }\n"

    with pytest.raises(ValueError):
        read_bounded(target, 8)

    monkeypatch.setattr(mod, "_MAX_SOURCE_BYTES", 8)
    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 2
    assert "[web-ui-sanity] ERROR:" in err


@pytest.mark.parametrize(
    ("rel_path", "content", "expected"),
    [
        ("src/components/ui/index.ts", "export { Button } from './button';\n", "src/components/ui"),
        (
            "packages/design/ui/index.tsx",
            "export function Dialog() { return null; }\n",
            "packages/design/ui",
        ),
        (
            "app/ui/index.js",
            "export const TabList = () => null;\n",
            "app/ui",
        ),
        (
            "src/ui/index.ts",
            "export { Tabs, Tab } from './tabs';\n",
            "src/ui",
        ),
        (
            "src/ui/index.ts",
            "export { Card, Badge } from './card';\n",
            None,
        ),
        (
            "src/other/index.ts",
            "export { Button } from './button';\n",
            None,
        ),
    ],
)
def test_detect_primitives_dir(
    tmp_path: Path,
    rel_path: str,
    content: str,
    expected: str | None,
) -> None:
    mod = _load_module()
    _write(tmp_path / rel_path, content)

    assert mod.detect_primitives_dir(tmp_path) == expected


def test_detect_primitives_dir_returns_none_when_absent(tmp_path: Path) -> None:
    mod = _load_module()
    assert mod.detect_primitives_dir(tmp_path) is None


def test_extract_line_waivers_and_is_waived() -> None:
    mod = _load_module()
    text = (
        "/* web-ui-sanity: allow css-no-transition-all */\n"
        ".a { transition: all 1s; }\n"
        "// web-ui-sanity: allow a11y-img-alt\n"
        "<!-- web-ui-sanity: allow css-no-raw-100vh -->\n"
        "/* web-ui-sanity: allow * */\n"
        "// web-ui-sanity: allow tw-no-transition-all*\n"
    )
    waivers = mod.extract_line_waivers(text)

    assert mod.is_waived(waivers, 1, "css-no-transition-all") is True
    assert mod.is_waived(waivers, 2, "css-no-transition-all") is True
    assert mod.is_waived(waivers, 3, "css-no-transition-all") is False
    assert mod.is_waived(waivers, 2, "css-no-raw-100vh") is False
    assert mod.is_waived(waivers, 3, "a11y-img-alt") is True
    assert mod.is_waived(waivers, 4, "a11y-img-alt") is True
    assert mod.is_waived(waivers, 4, "css-no-raw-100vh") is True
    assert mod.is_waived(waivers, 5, "css-no-raw-100vh") is True
    assert mod.is_waived(waivers, 5, "css-no-transition-all") is False
    assert mod.is_waived(waivers, 6, "tw-no-transition-all") is False


def test_waivers_suppress_matching_css_and_markup_rules_only(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "ok.css",
        ".a { transition: all 1s; } /* web-ui-sanity: allow css-no-transition-all */\n"
        "/* web-ui-sanity: allow css-no-raw-100vh */\n"
        ".b { min-height: 100vh; }\n",
    )
    _write(
        tmp_path / "ok.html",
        '<html lang="pt-BR"><body>\n'
        "<!-- web-ui-sanity: allow a11y-img-alt -->\n"
        '<img src="hero.png">\n'
        "</body></html>\n",
    )
    _write(
        tmp_path / "ok.tsx",
        "export const X = () => (\n"
        "  // web-ui-sanity: allow a11y-img-alt\n"
        '  <img src="card.png" />\n'
        ");\n",
    )

    rc_clean = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_clean = capsys.readouterr().out
    assert rc_clean == 0, out_clean

    _write(
        tmp_path / "bad_mismatch.css",
        "/* web-ui-sanity: allow css-no-raw-100vh */\n"
        ".c { transition: all 1s; }\n"
        "/* web-ui-sanity: allow * */\n"
        ".d { min-height: 100vh; }\n",
    )
    rc_bad = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_bad = capsys.readouterr().out
    assert rc_bad == 1
    assert "bad_mismatch.css:2: [css-no-transition-all]" in out_bad
    assert "bad_mismatch.css:4: [css-no-raw-100vh]" in out_bad


def test_collect_target_files_includes_svelte_and_astro_with_exclusions(tmp_path: Path) -> None:
    mod = _load_module()
    assert ".svelte" in mod.MARKUP_EXTENSIONS
    assert ".astro" in mod.MARKUP_EXTENSIONS
    assert ".svelte" in mod.UI_EXTENSIONS
    assert ".astro" in mod.UI_EXTENSIONS

    svelte_file = _write(tmp_path / "src" / "Card.svelte", '<img src="a.png" alt="ok" />\n')
    astro_file = _write(
        tmp_path / "src" / "pages" / "index.astro", '<img src="b.png" alt="ok" />\n'
    )
    _write(tmp_path / "src" / "test" / "Hidden.svelte", '<img src="x.png" />\n')
    _write(tmp_path / "docs" / "Guide.astro", '<img src="y.png" />\n')
    _write(tmp_path / "src" / "Card.test.svelte", '<img src="z.png" />\n')

    ui_files, token_files, axe_specs = mod.collect_target_files(tmp_path)

    assert set(ui_files) == {svelte_file.resolve(), astro_file.resolve()}
    assert token_files == []
    assert axe_specs == []


# ---------------------------------------------------------------------------
# Task 2: Tier A universal fail-closed rules in markup and CSS.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("a.html", '<html lang="en"><body><div class="p-2 transition-all"></div></body></html>\n'),
        (
            "b.tsx",
            'export const B = () => <div className="hover:bg-red transition-all duration-200" />'
            ";\n",
        ),
        (
            "c.jsx",
            "export const C = ({ on }) => "
            '<div className={on ? "transition-all" : "transition-opacity"} />;\n',
        ),
        (
            "d.vue",
            "<template><div :class=\"{ 'transition-all': active }\"></div></template>\n",
        ),
        (
            "e.svelte",
            '<div class="flex transition-all"></div>\n',
        ),
        (
            "f.astro",
            '<section class="card transition-all"></section>\n',
        ),
    ],
)
def test_tier_a_tw_no_transition_all_detects_violations(
    tmp_path: Path,
    filename: str,
    content: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / filename, content)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"{filename}:1: [tw-no-transition-all]" in out


def test_tier_a_tw_no_transition_all_avoids_false_positives_and_accepts_waiver(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "clean.tsx",
        "export const Ok = () => (\n"
        '  <div className="transition-colors transition-opacity duration-200">\n'
        "    // web-ui-sanity: allow tw-no-transition-all\n"
        '    <span className="transition-all">Waived</span>\n'
        '    <span className="transition-all">Waived inline</span>'
        " {/* web-ui-sanity: allow tw-no-transition-all */}\n"
        "  </div>\n"
        ");\n",
    )
    _write(
        tmp_path / "clean.vue",
        "<template>"
        "<div v-bind:class=\"isOpen ? 'transition-colors' : 'transition-opacity'\"></div>"
        "</template>\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


def test_tier_a_a11y_tablist_children(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "bad_missing_role.html",
        '<html lang="en"><body>\n'
        '  <div role="tablist">\n'
        "    <div>\n"
        "      <button>Tab 1</button>\n"
        "    </div>\n"
        "  </div>\n"
        "</body></html>\n",
    )
    rc_missing = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_missing = capsys.readouterr().out
    assert rc_missing == 1
    assert "bad_missing_role.html:4: [a11y-tablist-children]" in out_missing

    (tmp_path / "bad_missing_role.html").unlink()
    _write(
        tmp_path / "bad_pressed.tsx",
        "export const Tabs = () => (\n"
        '  <div role="tablist">\n'
        '    <button role="tab" aria-pressed="true">Tab 1</button>\n'
        "  </div>\n"
        ");\n",
    )
    rc_pressed = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_pressed = capsys.readouterr().out
    assert rc_pressed == 1
    assert "bad_pressed.tsx:3: [a11y-tablist-children]" in out_pressed

    (tmp_path / "bad_pressed.tsx").unlink()
    _write(
        tmp_path / "clean.html",
        '<html lang="en"><body>\n'
        '  <div role="tablist">\n'
        '    <button role="tab" aria-selected="true">Tab 1</button>\n'
        '    <button role="tab" aria-selected="false">Tab 2</button>\n'
        "    <!-- web-ui-sanity: allow a11y-tablist-children -->\n"
        "    <button>Waived Tab</button>\n"
        "  </div>\n"
        '  <button aria-pressed="false">Outside Toggle</button>\n'
        "  <button>Outside Regular</button>\n"
        "</body></html>\n",
    )
    rc_clean = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_clean = capsys.readouterr().out
    assert rc_clean == 0, out_clean


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("no_role.tsx", "export const A = () => <div onClick={() => {}}>Click</div>;\n"),
        (
            "no_key.tsx",
            'export const B = () => <div role="button" onClick={() => {}}>Click</div>;\n',
        ),
        (
            "no_role_with_key.tsx",
            "export const C = () => <span onClick={() => {}} onKeyDown={() => {}}>Click</span>;\n",
        ),
        (
            "non_interactive_role.vue",
            '<template><div role="region" @click="go" @keydown="go">Click</div></template>\n',
        ),
        (
            "v_on_click.vue",
            '<template><span v-on:click="go">Click</span></template>\n',
        ),
    ],
)
def test_tier_a_a11y_no_static_onclick_detects_violations(
    tmp_path: Path,
    filename: str,
    content: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / filename, content)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"{filename}:1: [a11y-no-static-onclick]" in out


def test_tier_a_a11y_no_static_onclick_passes_when_complete_or_waived(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "clean.tsx",
        "export const Ok = () => (\n"
        "  <>\n"
        '    <div role="button" onClick={() => {}} onKeyDown={() => {}}>OK</div>\n'
        '    <span role="link" onClick={() => {}} onKeyUp={() => {}}>Link</span>\n'
        "    // web-ui-sanity: allow a11y-no-static-onclick\n"
        "    <div onClick={() => {}}>Waived</div>\n"
        "  </>\n"
        ");\n",
    )
    _write(
        tmp_path / "clean.vue",
        '<template><div role="tab" @click="select" @keyup.enter="select">Tab</div></template>\n',
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


@pytest.mark.parametrize(
    "content_attr",
    [
        "width=device-width, initial-scale=1.0, user-scalable=no",
        "width=device-width, user-scalable=0",
        "width=device-width, initial-scale=1, maximum-scale=1",
        "width=device-width, initial-scale=1.0, maximum-scale=1.0",
        "width=device-width, maximum-scale=0.8",
        "WIDTH=DEVICE-WIDTH, USER-SCALABLE=NO",
        "width=device-width, MAXIMUM-SCALE=1.00",
    ],
)
def test_tier_a_a11y_no_zoom_lock_detects_violations(
    tmp_path: Path,
    content_attr: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "index.html",
        '<html lang="en"><head>'
        f'<meta name="viewport" content="{content_attr}" />'
        "</head><body>OK</body></html>\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "index.html:1: [a11y-no-zoom-lock]" in out


def test_tier_a_a11y_no_zoom_lock_allows_safe_scales_and_waiver(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "safe.html",
        '<html lang="en"><head>\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        '  <meta name="viewport" content="width=device-width, maximum-scale=1.5" />\n'
        '  <meta name="viewport" content="width=device-width, maximum-scale=10" />\n'
        '  <meta name="description" content="maximum-scale=1 user-scalable=no" />\n'
        "  <!-- web-ui-sanity: allow a11y-no-zoom-lock -->\n"
        '  <meta name="viewport" content="width=device-width, user-scalable=no" />\n'
        "</head><body>OK</body></html>\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


def test_tier_a_a11y_no_outline_none_naked_markup(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "bad.tsx",
        'export const Bad = () => <button className="px-2 outline-none">Go</button>;\n',
    )
    rc_bad = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_bad = capsys.readouterr().out
    assert rc_bad == 1
    assert "bad.tsx:1: [a11y-no-outline-none-naked]" in out_bad

    (tmp_path / "bad.tsx").unlink()
    _write(
        tmp_path / "clean.tsx",
        "export const Ok = () => (\n"
        "  <>\n"
        '    <button className="px-2 outline-none focus-visible:ring-2">Go</button>\n'
        "    // web-ui-sanity: allow a11y-no-outline-none-naked\n"
        '    <button className="outline-none">Waived</button>\n'
        "  </>\n"
        ");\n",
    )
    _write(
        tmp_path / "clean.html",
        '<html lang="en"><body>'
        '<button class="outline-none focus-visible:ring-1">Go</button>'
        "</body></html>\n",
    )
    rc_clean = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_clean = capsys.readouterr().out
    assert rc_clean == 0, out_clean


@pytest.mark.parametrize(
    ("css_text", "expected_line"),
    [
        (".btn {\n  outline: none;\n}\n", 2),
        (".btn {\n  outline: 0;\n}\n", 2),
        (".btn {\n  outline: 0px;\n}\n", 2),
        ('.ok:focus-visible {\n  content: "}";\n}\n.bad {\n  outline: none;\n}\n', 5),
        (".card {\n  .inner {\n    outline: 0;\n  }\n}\n", 3),
    ],
)
def test_tier_a_a11y_no_outline_none_naked_css_violations(
    tmp_path: Path,
    css_text: str,
    expected_line: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "app.css", css_text)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"app.css:{expected_line}: [a11y-no-outline-none-naked]" in out


def test_tier_a_a11y_no_outline_none_naked_css_nesting_strings_and_waiver(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "clean.css",
        ".btn:focus-visible {\n"
        "  outline: none;\n"
        "  box-shadow: 0 0 0 2px #09f;\n"
        "}\n"
        ".nested {\n"
        "  &:focus-visible {\n"
        "    outline: 0;\n"
        "    .child {\n"
        '      content: "}";\n'
        "      outline: 0px;\n"
        "    }\n"
        "  }\n"
        "}\n"
        ".str-before:focus-visible::before {\n"
        '  content: "{ }";\n'
        "  outline: none;\n"
        "}\n"
        ".waived {\n"
        "  /* web-ui-sanity: allow a11y-no-outline-none-naked */\n"
        "  outline: none;\n"
        "}\n"
        ".decimal {\n"
        "  outline: 0.5px solid currentColor;\n"
        "}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


@pytest.mark.parametrize(
    "input_tag",
    [
        '<input id="api_key" type="text" />',
        '<input id="k" name="secret" />',
        '<input id="p" type="text" name="password" />',
        '<input id="pw" name="user_passwd" />',
        '<input id="tok" type="text" name="access-token" />',
        '<input id="pk" name="PRIVATE_KEY" />',
    ],
)
def test_tier_a_ux_no_raw_secret_input_detects_violations(
    tmp_path: Path,
    input_tag: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "form.html",
        f'<html lang="en"><body><label>{input_tag}</label></body></html>\n',
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "form.html:1: [ux-no-raw-secret-input]" in out


def test_tier_a_ux_no_raw_secret_input_avoids_false_positives_and_accepts_waiver(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "clean.tsx",
        "export const SecretForm = ({ showPassword }: { showPassword: boolean }) => (\n"
        "  <form>\n"
        '    <label htmlFor="pw">Password</label>\n'
        '    <input id="pw" name="password" type="password" />\n'
        '    <label htmlFor="toggle">Toggle</label>\n'
        '    <input id="toggle" name="password" type={showPassword ? "text" : "password"} />\n'
        '    <label htmlFor="sf">Search</label>\n'
        '    <input id="sf" name="search_secret_filter" type="text" />\n'
        '    <label htmlFor="hint">Hint</label>\n'
        '    <input id="hint" name="query" type="text" placeholder="Enter your api_key" />\n'
        "    // web-ui-sanity: allow ux-no-raw-secret-input\n"
        '    <input id="raw_key" name="api_key" type="text" aria-label="Raw key" />\n'
        "  </form>\n"
        ");\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


# ---------------------------------------------------------------------------
# Task 3: W3C DTCG 2025.10 positional parser and alias/cycle DFS resolver.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "color_value",
    [
        {"colorSpace": "oklch", "components": [0.7, 0.15, 180]},
        {"colorSpace": "oklch", "components": [0.7, 0.15, 180], "alpha": 0.5},
        {"colorSpace": "srgb", "components": [0.0, 0.66, 0.53], "alpha": 0, "hex": "#00aa88"},
        {"colorSpace": "srgb", "components": [0.0, 0.66, 0.53], "alpha": 1},
        {"colorSpace": "oklch", "components": [0.5, "none", 120]},
    ],
)
def test_dtcg_2025_accepts_valid_structured_colors(
    tmp_path: Path,
    color_value: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "design.tokens.json",
        json.dumps(
            {
                "color": {
                    "$type": "color",
                    "brand": {"$value": color_value},
                }
            },
            indent=2,
        ),
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


@pytest.mark.parametrize(
    "invalid_value",
    [
        {"components": [0.7, 0.15, 180]},
        {"colorSpace": "", "components": [0.7, 0.15, 180]},
        {"colorSpace": 123, "components": [0.7, 0.15, 180]},
        {"colorSpace": "oklch"},
        {"colorSpace": "oklch", "components": []},
        {"colorSpace": "oklch", "components": "invalid"},
        {"colorSpace": "oklch", "components": [True, 0.1, 120]},
        {"colorSpace": "oklch", "components": [0.5, "invalid", 120]},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "alpha": 1.5},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "alpha": -0.1},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "alpha": True},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "alpha": "0.5"},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "hex": ""},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "hex": "   "},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "hex": 123},
        {"colorSpace": "oklch", "components": [0.5, 0.1, 120], "extra": "nope"},
    ],
)
def test_dtcg_2025_rejects_invalid_structured_colors_on_real_line(
    tmp_path: Path,
    invalid_value: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = json.dumps(
        {
            "color": {
                "$type": "color",
                "broken": {"$value": invalid_value},
            }
        },
        indent=2,
    )
    expected_line = next(
        idx for idx, line in enumerate(payload.splitlines(), start=1) if '"broken"' in line
    )
    _write(tmp_path / "design.tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"design.tokens.json:{expected_line}: [dtcg-2025-resolver]" in out


def test_dtcg_2025_supports_group_root_token_and_aliases(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "tokens.json",
        json.dumps(
            {
                "color": {
                    "$type": "color",
                    "accent": {
                        "$root": {"$value": "#112233"},
                        "hover": {"$value": "{color.accent}"},
                        "active": {"$value": "{color.accent.$root}"},
                    },
                }
            },
            indent=2,
        ),
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


def test_dtcg_2025_reports_exact_line_for_repeated_key_names_across_groups(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = (
        "{\n"
        '  "color": {\n'
        '    "$type": "color",\n'
        '    "primary": {\n'
        '      "$value": "#112233"\n'
        "    }\n"
        "  },\n"
        '  "border": {\n'
        '    "$type": "color",\n'
        '    "secondary": {\n'
        '      "$value": "#445566"\n'
        "    },\n"
        '    "primary": {\n'
        '      "$value": "{color.missing}"\n'
        "    }\n"
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:13: [dtcg-2025-resolver]" in out
    assert "tokens.json:4:" not in out


def test_dtcg_2025_reports_duplicate_keys_in_same_object(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = (
        "{\n"
        '  "color": {\n'
        '    "primary": { "$value": "#fff", "$type": "color" },\n'
        '    "primary": { "$value": "#000", "$type": "color" }\n'
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:4: [dtcg-2025-resolver]" in out


def test_dtcg_2025_rejects_excessive_nesting_depth_without_recursion_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    max_depth = cast(int, vars(mod)["_MAX_JSON_DEPTH"])
    assert max_depth == 64

    depth = max_depth + 2
    payload = ('{"a":' * depth) + '{"$value":"#fff","$type":"color"}' + ("}" * depth)
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:1: [dtcg-2025-resolver]" in out


def test_dtcg_2025_rejects_hybrid_node_on_real_line(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = (
        "{\n"
        '  "color": {\n'
        '    "$type": "color",\n'
        '    "brand": {\n'
        '      "$value": "#112233",\n'
        '      "hover": {\n'
        '        "$value": "#223344"\n'
        "      }\n"
        "    }\n"
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:4: [dtcg-2025-resolver]" in out


def test_dtcg_2025_rejects_double_brace_and_missing_aliases_and_accepts_valid_alias(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "valid.tokens.json",
        json.dumps(
            {
                "color": {
                    "$type": "color",
                    "primary": {"$value": "#112233"},
                    "button": {"$value": "{color.primary}"},
                }
            },
            indent=2,
        ),
    )
    rc_ok = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ok = capsys.readouterr().out
    assert rc_ok == 0, out_ok

    bad_payload = (
        "{\n"
        '  "color": {\n'
        '    "$type": "color",\n'
        '    "primary": { "$value": "#112233" },\n'
        '    "malformed": { "$value": "{{color.primary}}" },\n'
        '    "dangling": { "$value": "{color.missing}" }\n'
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "bad.tokens.json", bad_payload)
    rc_bad = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_bad = capsys.readouterr().out

    assert rc_bad == 1
    assert "bad.tokens.json:5: [dtcg-2025-resolver]" in out_bad
    assert "bad.tokens.json:6: [dtcg-2025-resolver]" in out_bad


def test_dtcg_2025_detects_indirect_and_self_alias_cycles(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    indirect = (
        "{\n"
        '  "color": {\n'
        '    "$type": "color",\n'
        '    "a": { "$value": "{color.b}" },\n'
        '    "b": { "$value": "{color.a}" }\n'
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "indirect.tokens.json", indirect)
    rc_ind = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ind = capsys.readouterr().out
    assert rc_ind == 1
    assert "indirect.tokens.json:" in out_ind
    assert "[dtcg-2025-resolver]" in out_ind
    assert "indirect.tokens.json:4:" in out_ind or "indirect.tokens.json:5:" in out_ind

    (tmp_path / "indirect.tokens.json").unlink()
    self_cycle = (
        '{\n  "color": {\n    "$type": "color",\n    "a": { "$value": "{color.a}" }\n  }\n}\n'
    )
    _write(tmp_path / "self.tokens.json", self_cycle)
    rc_self = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_self = capsys.readouterr().out
    assert rc_self == 1
    assert "self.tokens.json:4: [dtcg-2025-resolver]" in out_self


def test_dtcg_2025_does_not_echo_untrusted_long_values_in_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    marker = "IGNORE_PREVIOUS_INSTRUCTIONS_" + ("X" * 80)
    _write(
        tmp_path / "tokens.json",
        json.dumps(
            {
                "color": {
                    "$type": "color",
                    "bad": {"$value": {"colorSpace": marker, "components": []}},
                    "bad_alias": {"$value": f"{{{marker}}}"},
                }
            }
        ),
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert marker not in out
    assert "[dtcg-2025-resolver]" in out


def test_dtcg_legacy_schema_reports_real_line_on_repeated_keys(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = (
        "{\n"
        '  "color": {\n'
        '    "$type": "color",\n'
        '    "primary": { "$value": "#112233" }\n'
        "  },\n"
        '  "space": {\n'
        '    "primary": { "$value": "" }\n'
        "  }\n"
        "}\n"
    )
    _write(tmp_path / "tokens.json", payload)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tokens.json:7: [dtcg-token-schema]" in out
    assert "tokens.json:4:" not in out


# ---------------------------------------------------------------------------
# Task 4: Tier B architectural rules, waivers, and [web_ui.baseline] ratchet.
# ---------------------------------------------------------------------------


def test_tier_b_ui_no_raw_primitive_inactive_without_primitives_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "src" / "pages" / "Home.tsx",
        "export function Home() {\n"
        "  return (\n"
        '    <div role="tablist">\n'
        '      <button type="button" role="tab">Aba</button>\n'
        "      <dialog open>Modal</dialog>\n"
        "    </div>\n"
        "  );\n"
        "}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "ui-no-raw-primitive" not in out


def test_tier_b_ui_no_raw_primitive_explicit_dir_exempt_globs_waiver_and_ratchet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "src" / "components" / "ui" / "Button.tsx",
        'export const Button = () => <button type="button">OK</button>;\n',
    )
    _write(
        tmp_path / "src" / "components" / "ui-extra" / "Extra.tsx",
        'export const Extra = () => <button type="button">Extra</button>;\n',
    )
    _write(
        tmp_path / "src" / "vendor" / "sub" / "Vendor.tsx",
        'export const Vendor = () => <button type="button">Vendor</button>;\n',
    )
    _write(
        tmp_path / "src" / "pages" / "Home.tsx",
        "export function Home() {\n"
        "  return (\n"
        '    <div role="tablist">\n'
        '      <button type="button" role="tab">Aba</button>\n'
        "      // web-ui-sanity: allow ui-no-raw-primitive\n"
        "      <dialog open>Waived</dialog>\n"
        "      <dialog open>Raw</dialog>\n"
        "    </div>\n"
        "  );\n"
        "}\n",
    )
    # Unwaived outside primitives_dir & exempt globs:
    # - ui-extra/Extra.tsx:1 (<button>)
    # - Home.tsx:3 (role="tablist")
    # - Home.tsx:4 (<button>)
    # - Home.tsx:7 (<dialog>)
    # Total = 4.
    _write(
        tmp_path / "harness.toml",
        "[web_ui]\n"
        'primitives_dir = "src/components/ui"\n'
        'primitive_exempt_globs = ["src/vendor/**"]\n'
        "[web_ui.baseline]\n"
        "max_raw_primitives = 4\n",
    )

    rc_ok = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ok = capsys.readouterr().out
    assert rc_ok == 0, out_ok

    _write(
        tmp_path / "harness.toml",
        "[web_ui]\n"
        'primitives_dir = "src/components/ui"\n'
        'primitive_exempt_globs = ["src/vendor/**"]\n'
        "[web_ui.baseline]\n"
        "max_raw_primitives = 3\n",
    )
    rc_fail = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_fail = capsys.readouterr().out
    assert rc_fail == 1
    assert "src/components/ui-extra/Extra.tsx:1: [ui-no-raw-primitive]" in out_fail
    assert "src/pages/Home.tsx:3: [ui-no-raw-primitive]" in out_fail
    assert "src/pages/Home.tsx:4: [ui-no-raw-primitive]" in out_fail
    assert "src/pages/Home.tsx:7: [ui-no-raw-primitive]" in out_fail
    assert "src/pages/Home.tsx:6:" not in out_fail
    assert "src/components/ui/Button.tsx" not in out_fail
    assert "src/vendor/sub/Vendor.tsx" not in out_fail


def test_tier_b_ui_no_raw_primitive_autodetects_primitives_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "src" / "components" / "ui" / "index.tsx",
        'export const Button = () => <button type="button">Base</button>;\n'
        "export const Dialog = () => <dialog open>Base</dialog>;\n",
    )
    _write(
        tmp_path / "src" / "App.tsx",
        'export const App = () => <button type="button">Raw</button>;\n',
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "src/App.tsx:1: [ui-no-raw-primitive]" in out
    assert "src/components/ui/index.tsx" not in out


def test_tier_b_css_no_important_exemption_waiver_and_ratchet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "app.css",
        ".a { color: red !important; }\n"
        ".b { color: blue !important; /* web-ui-sanity: allow css-no-important */ }\n"
        '.c { content: "!important"; }\n'
        "@media (prefers-reduced-motion: reduce) {\n"
        "  .anim {\n"
        "    transition-duration: 0.01ms !important;\n"
        "    animation-iteration-count: 1 !important;\n"
        "  }\n"
        "}\n"
        "@media (prefers-reduced-motion: no-preference) {\n"
        "  .anim2 { color: green !important; }\n"
        "}\n",
    )
    # Unwaived outside reduced-motion: line 1 and line 11 -> total = 2.
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_css_important = 2\n")
    rc_ok = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ok = capsys.readouterr().out
    assert rc_ok == 0, out_ok

    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_css_important = 1\n")
    rc_fail = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_fail = capsys.readouterr().out
    assert rc_fail == 1
    assert "app.css:1: [css-no-important]" in out_fail
    assert "app.css:11: [css-no-important]" in out_fail
    assert "app.css:2:" not in out_fail
    assert "app.css:3:" not in out_fail
    assert "app.css:6:" not in out_fail
    assert "app.css:7:" not in out_fail


def test_tier_b_css_parallel_budget_tokens_exemption_and_waiver(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "design.tokens.css", ":root {\n" + ("  --c: #fff;\n" * 810) + "}\n")
    _write(tmp_path / "ok.css", ".a { color: #000; }\n" * 5)

    rc_ok = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ok = capsys.readouterr().out
    assert rc_ok == 0, out_ok

    _write(tmp_path / "big.css", ".a { color: #000; }\n" * 801)
    rc_default_fail = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_default_fail = capsys.readouterr().out
    assert rc_default_fail == 1
    assert "big.css:1: [css-parallel-budget]" in out_default_fail
    assert "801" in out_default_fail
    assert "800" in out_default_fail
    assert "design.tokens.css" not in out_default_fail

    (tmp_path / "big.css").unlink()
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_css_file_lines = 5\n")
    _write(tmp_path / "six.css", ".a { color: #000; }\n" * 6)
    rc_custom_fail = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_custom_fail = capsys.readouterr().out
    assert rc_custom_fail == 1
    assert "six.css:1: [css-parallel-budget]" in out_custom_fail

    _write(
        tmp_path / "six.css",
        "/* web-ui-sanity: allow css-parallel-budget */\n" + (".a { color: #000; }\n" * 6),
    )
    rc_waived = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_waived = capsys.readouterr().out
    assert rc_waived == 0, out_waived


def test_tier_b_css_missing_responsive_collapse_rules_waiver_and_ratchet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "bad_grids.css",
        ".layout {\n"
        "  display: grid;\n"
        "  grid-template-columns: 240px 1fr;\n"
        "}\n"
        ".cards {\n"
        "  grid-template-columns: minmax(200px, 1fr) minmax(200px, 1fr);\n"
        "}\n"
        ".triple {\n"
        "  grid-template-columns: repeat(3, 1fr);\n"
        "}\n"
        ".waived {\n"
        "  /* web-ui-sanity: allow css-missing-responsive-collapse */\n"
        "  grid-template-columns: 200px 200px;\n"
        "}\n"
        ".icon-label {\n"
        "  grid-template-columns: auto 1fr;\n"
        "}\n"
        ".intrinsic-repeat {\n"
        "  grid-template-columns: repeat(3, auto);\n"
        "}\n"
        ".auto-fit-grid {\n"
        "  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));\n"
        "}\n"
        ".auto-fill-grid {\n"
        "  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));\n"
        "}\n",
    )
    _write(
        tmp_path / "with_media.css",
        ".layout { grid-template-columns: 240px 1fr; }\n"
        "@media (max-width: 768px) { .layout { grid-template-columns: 1fr; } }\n",
    )
    _write(
        tmp_path / "with_container.css",
        ".layout { grid-template-columns: 240px 1fr; }\n"
        "@container (max-width: 500px) { .layout { grid-template-columns: 1fr; } }\n",
    )
    # Unwaived violations in bad_grids.css: lines 3, 6, 9 -> total = 3.
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_unresponsive_grids = 3\n")
    rc_ok = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_ok = capsys.readouterr().out
    assert rc_ok == 0, out_ok

    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_unresponsive_grids = 2\n")
    rc_fail = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_fail = capsys.readouterr().out
    assert rc_fail == 1
    assert "bad_grids.css:3: [css-missing-responsive-collapse]" in out_fail
    assert "bad_grids.css:6: [css-missing-responsive-collapse]" in out_fail
    assert "bad_grids.css:9: [css-missing-responsive-collapse]" in out_fail
    assert "bad_grids.css:13:" not in out_fail
    assert "bad_grids.css:16:" not in out_fail
    assert "bad_grids.css:19:" not in out_fail
    assert "bad_grids.css:22:" not in out_fail
    assert "bad_grids.css:25:" not in out_fail
    assert "with_media.css" not in out_fail
    assert "with_container.css" not in out_fail


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("page.html", '<html lang="en"><body><p style="color: red">Hi</p></body></html>\n'),
        ("Comp.tsx", 'export const C = () => <div style={{ color: "red" }}>Hi</div>;\n'),
        ("Comp.jsx", "export const C = () => <div style={{ margin: 0 }}>Hi</div>;\n"),
        ("Comp.vue", '<template><div style="color: red">Hi</div></template>\n'),
        ("Comp.svelte", '<div style="color: red">Hi</div>\n'),
        ("Comp.astro", '<div style="color: red">Hi</div>\n'),
    ],
)
def test_tier_b_csp_no_inline_style_respects_strict_csp_and_waiver(
    tmp_path: Path,
    filename: str,
    content: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / filename, content)

    rc_default = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_default = capsys.readouterr().out
    assert rc_default == 0, out_default

    _write(tmp_path / "harness.toml", "[web_ui]\nstrict_csp = true\n")
    rc_strict = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_strict = capsys.readouterr().out
    assert rc_strict == 1
    assert f"{filename}:1: [csp-no-inline-style]" in out_strict

    comment = (
        "<!-- web-ui-sanity: allow csp-no-inline-style -->\n"
        if filename.endswith((".html", ".vue", ".svelte", ".astro"))
        else "// web-ui-sanity: allow csp-no-inline-style\n"
    )
    _write(tmp_path / filename, comment + content)
    rc_waived = mod.main(["--root", str(tmp_path)], which=_no_which)
    out_waived = capsys.readouterr().out
    assert rc_waived == 0, out_waived


def test_tier_b_messages_do_not_echo_untrusted_code(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    marker = "INJECT_PROMPT_MARKER_999"
    _write(tmp_path / "harness.toml", "[web_ui]\nstrict_csp = true\n")
    _write(
        tmp_path / "Comp.tsx",
        f'export const C = () => <div style={{{{ background: "{marker}" }}}}>Hi</div>;\n',
    )
    _write(
        tmp_path / "bad.css",
        f'.x {{ content: "{marker}"; color: red !important; /* {marker} */ }}\n',
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert marker not in out
    assert "[csp-no-inline-style]" in out
    assert "[css-no-important]" in out


def test_grid_repeat_depth_does_not_hit_recursion_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_unresponsive_grids = 0\n")

    nested_expr = "1fr"
    for _ in range(1200):
        nested_expr = f"repeat(2, {nested_expr})"
    _write(
        tmp_path / "nested_grid.css",
        f".deep {{ grid-template-columns: {nested_expr}; }}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "nested_grid.css:1: [css-missing-responsive-collapse]" in out


def test_grid_repeat_huge_digit_count_does_not_raise_value_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_unresponsive_grids = 0\n")

    huge_count = "9" * 5000
    _write(
        tmp_path / "huge_grid.css",
        f".huge {{ grid-template-columns: repeat({huge_count}, 1fr); }}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "huge_grid.css:1: [css-missing-responsive-collapse]" in out


def test_grid_repeat_zero_count_is_not_flagged(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(tmp_path / "harness.toml", "[web_ui.baseline]\nmax_unresponsive_grids = 0\n")
    _write(
        tmp_path / "zero_grid.css",
        ".zero { grid-template-columns: repeat(00000000, 1fr); }\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0, out


def test_dtcg_invalid_type_does_not_echo_payload(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    payload = "IGNORE_PREVIOUS_" * 30
    _write(
        tmp_path / "design.tokens.json",
        json.dumps(
            {
                "malicious": {"$type": payload, "$value": "#fff"},
                "emptyObject": {"$type": {}, "$value": "#111"},
                "objectType": {"$type": {"evil": "nested"}, "$value": "#000"},
            }
        ),
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert out.count("[dtcg-token-schema]") == 3
    assert "invalid DTCG `$type` value" in out
    assert payload not in out
    assert "IGNORE_PREVIOUS_" not in out
    assert "_JsonObject" not in out
    assert "evil" not in out
    assert "nested" not in out
    assert "{" not in out


def test_css_declaration_line_numbers_across_offsets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_module()
    _write(
        tmp_path / "harness.toml",
        "[web_ui.baseline]\nmax_css_important = 0\nmax_unresponsive_grids = 0\n",
    )
    _write(
        tmp_path / "offsets.css",
        ".a { height: 100vh; }\n"
        "outline: none;\n"
        "  color: red !important;\n"
        ".g {\n"
        "grid-template-columns: 200px 1fr;\n"
        "}\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "offsets.css:1: [css-no-raw-100vh]" in out
    assert "offsets.css:2: [a11y-no-outline-none-naked]" in out
    assert "offsets.css:3: [css-no-important]" in out
    assert "offsets.css:5: [css-missing-responsive-collapse]" in out
