"""Deterministic offline tests for the OSS hygiene gate (check_oss_hygiene.py)."""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, cast

import config
import pytest
import verify

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "harness" / "packs" / "github" / "scripts" / "check_oss_hygiene.py"


class _ViolationProto(Protocol):
    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str: ...


class _OssHygieneModule(Protocol):
    def main(self, argv: Sequence[str] | None = None) -> int: ...

    def scan_text(
        self,
        text: str,
        rel_path: str,
        *,
        check_public: bool = True,
        allowed_emails: Sequence[str] = (),
        allowed_email_domains: Sequence[str] = (),
        allowed_path_prefixes: Sequence[str] = (),
        denylist_terms: Sequence[str] = (),
    ) -> list[_ViolationProto]: ...


def _load_module() -> _OssHygieneModule:
    spec = importlib.util.spec_from_file_location("check_oss_hygiene", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None, f"missing script: {SCRIPT_PATH}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return cast(_OssHygieneModule, module)


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
        timeout=30,
        check=True,
    )


def _run_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: Sequence[str],
) -> tuple[int, str, str]:
    mod = _load_module()
    monkeypatch.delenv("KUARA_OSS_DENYLIST", raising=False)
    monkeypatch.delenv("KUARA_OSS_DENYLIST_FILE", raising=False)
    code = mod.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_script_is_stdlib_only_and_has_zero_harness_imports() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    harness_stems = {p.stem for p in (REPO_ROOT / "scripts" / "harness").glob("*.py")}
    allowed = set(sys.stdlib_module_names)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed, f"non-stdlib import: {alias.name}"
                assert top not in harness_stems, f"forbidden scripts/harness import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            assert top in allowed, f"non-stdlib import: {node.module}"
            assert top not in harness_stems, f"forbidden scripts/harness import: {node.module}"
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                assert func.id not in {"eval", "exec", "compile"}, f"banned call: {func.id}"
            for kw in node.keywords:
                if kw.arg == "shell":
                    assert isinstance(kw.value, ast.Constant) and kw.value.value is False
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "run"
                and isinstance(func.value, ast.Name)
                and func.value.id == "subprocess"
            ):
                timeout_kw = [kw for kw in node.keywords if kw.arg == "timeout"]
                assert len(timeout_kw) == 1
                assert isinstance(timeout_kw[0].value, ast.Constant)
                assert isinstance(timeout_kw[0].value.value, (int, float))


@pytest.mark.parametrize(
    "line",
    [
        r"C:\Users\alice\work\repo",
        "C:/Users/bob/project",
        "d:/Users/charlie/app",
        "/Users/bob/workspace",
        "/home/alice/project",
        "/data/myworkspace/service",
        r"\\fileserver\shared\docs",
    ],
)
def test_public_layer_detects_host_paths(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "docs/guide.md")
    assert len(violations) == 1
    assert violations[0].rule == "oss-host-path"
    assert violations[0].line == 1
    assert violations[0].format().startswith("docs/guide.md:1: [oss-host-path] ")


@pytest.mark.parametrize(
    "line",
    [
        "/path/to/repo",
        "/workspace/project",
        "/home/user/project",
        "/home/dev/project",
        "/home/example/project",
        "/Users/user/project",
        "/Users/dev/project",
        "/Users/example/project",
        r"C:\Users\user\work",
        r"C:\Users\dev\work",
        "C:/Users/user/work",
        "C:/Users/dev/work",
        "/home/<username>/project",
        "/data/<project>/out",
        r"C:\Users\<user>\work",
        r"\\<host>\<share>",
        "/home/...",
        "/Users/...",
        "/data/...",
        r"C:\Users\...",
        "C:/Users/...",
        "https://example.com/home/alice",
        "https://api.example.com/data/items",
        "relative/data/sample.txt",
    ],
)
def test_public_layer_allows_neutral_and_non_host_paths(line: str) -> None:
    mod = _load_module()
    assert mod.scan_text(line, "docs/guide.md") == []


@pytest.mark.parametrize(
    "line",
    [
        "/home/alice/...",
        "/home/...evil",
        r"C:\Users\alice\...",
    ],
)
def test_public_layer_still_flags_real_user_before_ellipsis(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "docs/guide.md")
    assert [v.rule for v in violations] == ["oss-host-path"]


def test_public_layer_host_path_does_not_exempt_username_prefix() -> None:
    mod = _load_module()
    violations = mod.scan_text("/home/username/project", "docs/guide.md")
    assert [v.rule for v in violations] == ["oss-host-path"]


@pytest.mark.parametrize(
    "line",
    [
        "host = 10.20.30.40",
        "host = 172.16.5.4",
        "host = 172.31.255.1",
        "url = http://192.168.1.50:8080/api",
        "cidr = 10.0.0.0/8",
    ],
)
def test_public_layer_detects_private_rfc1918_ips(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "app/net.py")
    assert [v.rule for v in violations] == ["oss-private-ip"]


@pytest.mark.parametrize(
    "line",
    [
        "localhost = 127.0.0.1",
        "bind = 0.0.0.0",
        "doc1 = 192.0.2.1",
        "doc2 = 198.51.100.1",
        "doc3 = 203.0.113.1",
        "pub1 = 172.15.255.255",
        "pub2 = 172.32.0.1",
        "ver = 1.10.0.0.1",
        "ver2 = 10.0.0.1.5",
        "bad = 999.168.1.1",
    ],
)
def test_public_layer_allows_loopback_rfc5737_and_dotted_versions(line: str) -> None:
    mod = _load_module()
    assert mod.scan_text(line, "app/net.py") == []


@pytest.mark.parametrize(
    "line",
    [
        "endpoint = db.internal",
        "url = https://api.staging.internal/v1",
        "wiki = intranet.corp",
        "gateway = router.office.lan",
        "printer = office-printer.local",
        "Connect to db.internal.",
    ],
)
def test_public_layer_detects_internal_domains(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "config/app.toml")
    assert [v.rule for v in violations] == ["oss-internal-domain"]


@pytest.mark.parametrize(
    "line",
    [
        "AGENTS.local.md",
        "settings.local.json",
        "override.local.toml",
        "values.local.yaml",
        "*.local",
        "*.local.md",
        ".env.local",
        ".harness/oss-denylist.local",
        "*.oss-denylist.local",
        "local_state = threading.local()",
        "self.local = True",
        "public = service.internal.example.com",
    ],
)
def test_public_layer_allows_local_filenames_and_code_attrs(line: str) -> None:
    mod = _load_module()
    assert mod.scan_text(line, "README.md") == []


@pytest.mark.parametrize(
    "line",
    [
        "contact = alice@myprovider.net",
        "author = bob.smith@acme-widgets.org",
    ],
)
def test_public_layer_detects_personal_emails(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "README.md")
    assert [v.rule for v in violations] == ["oss-personal-email"]


@pytest.mark.parametrize(
    "line",
    [
        "a@example.com",
        "b@example.org",
        "c@example.net",
        "d@example.invalid",
        "e@example.test",
        "12345+alice@users.noreply.github.com",
        "git@github.com:org/repo.git",
        "@pytest.mark.parametrize('x', [1])",
        r"import pytest\n@pytest.mark.skip(reason='slow')",
        r"header\t@mark.xfail",
        r"header\r@pt.mark.skipif",
        "pkg = '@scope/pkg'",
        "uses: actions/checkout@v4",
        "dep = foo@1.2.3",
        "ref = module@helper.py",
        "doc = section@notes.md",
    ],
)
def test_public_layer_allows_canonical_emails_and_decorators(line: str) -> None:
    mod = _load_module()
    assert mod.scan_text(line, "README.md") == []


@pytest.mark.parametrize(
    "line",
    [
        r"msg = 'contact\nalice@myprovider.net'",
        r"msg = 'user\nbob@acme.org'",
        "n@myprovider.net",
    ],
)
def test_public_layer_still_flags_emails_after_escape_or_start(line: str) -> None:
    mod = _load_module()
    violations = mod.scan_text(line, "README.md")
    assert [v.rule for v in violations] == ["oss-personal-email"]


def test_public_layer_respects_allowed_emails_domains_and_prefixes() -> None:
    mod = _load_module()
    text = "\n".join(
        [
            "team@acme-widgets.org",
            "bot@allowed-org.dev",
            "/data/public/assets",
            "/data/public-secret/file",
        ]
    )
    violations = mod.scan_text(
        text,
        "README.md",
        allowed_emails=("team@acme-widgets.org",),
        allowed_email_domains=("allowed-org.dev",),
        allowed_path_prefixes=("/data/public",),
    )
    assert [(v.line, v.rule) for v in violations] == [(4, "oss-host-path")]


def test_waivers_apply_only_on_exact_line_and_matching_public_rule() -> None:
    mod = _load_module()
    text = "\n".join(
        [
            "ip = 10.0.0.1  # oss-hygiene: allow",
            "ip = 10.0.0.2  # oss-hygiene: allow oss-private-ip",
            "ip = 10.0.0.3  # oss-hygiene: allow oss-host-path",
            "# oss-hygiene: allow oss-private-ip",
            "ip = 10.0.0.4",
            "term = secret-codename-alpha  # oss-hygiene: allow",
            "term = secret-codename-alpha  # oss-hygiene: allow oss-private-denylist",
        ]
    )
    violations = mod.scan_text(
        text,
        "src/app.py",
        denylist_terms=("secret-codename-alpha",),
    )
    assert [(v.line, v.rule) for v in violations] == [
        (3, "oss-private-ip"),
        (5, "oss-private-ip"),
        (6, "oss-private-denylist"),
        (7, "oss-private-denylist"),
    ]


def test_fixtures_and_configured_exempt_paths_are_skipped_for_public_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "sample.txt").write_text(
        "/home/alice/project\n10.0.0.1\n", encoding="utf-8"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ssrf_guard.py").write_text("CIDR = '192.168.0.0/16'\n", encoding="utf-8")
    (tmp_path / "oss-hygiene.toml").write_text(
        '[oss_hygiene]\nexempt_paths = ["src/ssrf_guard.py"]\n', encoding="utf-8"
    )

    code, out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 0, f"stdout={out}\nstderr={err}"
    assert err == ""


def test_private_denylist_from_local_file_zero_echo_and_self_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    secret_term = "secret-codename-alpha"
    harness_dir = tmp_path / ".harness"
    harness_dir.mkdir()
    (harness_dir / "oss-denylist.local").write_text(
        f"# private comment\n\n{secret_term}\nx\n", encoding="utf-8"
    )
    (tmp_path / "notes.md").write_text(f"Mentions {secret_term.upper()} here\n", encoding="utf-8")

    code, out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 1
    assert "notes.md:1: [oss-private-denylist] matched private denylist rule" in out
    assert "oss-denylist.local" not in out
    assert secret_term.lower() not in out.lower()
    assert secret_term.lower() not in err.lower()


def test_private_denylist_from_env_var_newline_and_semicolon_zero_echo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    term_a = "CodenameAlpha"
    term_b = "CodenameBeta"
    (tmp_path / "a.txt").write_text(f"hello {term_a.lower()}\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text(f"hello {term_b.upper()}\n", encoding="utf-8")
    (tmp_path / "c.txt").write_text(f"super{term_a}suffix\n", encoding="utf-8")

    mod = _load_module()
    monkeypatch.delenv("KUARA_OSS_DENYLIST_FILE", raising=False)
    monkeypatch.setenv("KUARA_OSS_DENYLIST", f"# header\n{term_a}; {term_b}\n")
    code = mod.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()

    assert code == 1
    assert "a.txt:1: [oss-private-denylist] matched private denylist rule" in captured.out
    assert "b.txt:1: [oss-private-denylist] matched private denylist rule" in captured.out
    assert "c.txt:" not in captured.out
    assert term_a.lower() not in captured.out.lower()
    assert term_b.lower() not in captured.out.lower()
    assert term_a.lower() not in captured.err.lower()
    assert term_b.lower() not in captured.err.lower()


def test_private_denylist_from_cli_flag_and_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    term = "secret-codename-gamma"
    custom_file = tmp_path / "custom.local"
    custom_file.write_text(f"{term}\n", encoding="utf-8")
    (tmp_path / "doc.md").write_text(f"value={term}\n", encoding="utf-8")

    mod = _load_module()
    monkeypatch.delenv("KUARA_OSS_DENYLIST", raising=False)
    monkeypatch.setenv("KUARA_OSS_DENYLIST_FILE", str(custom_file))
    code_env = mod.main(["--root", str(tmp_path)])
    cap_env = capsys.readouterr()
    assert code_env == 1
    assert "doc.md:1: [oss-private-denylist] matched private denylist rule" in cap_env.out
    assert "custom.local" not in cap_env.out
    assert term not in cap_env.out and term not in cap_env.err

    # CLI flag overrides env var
    cli_file = tmp_path / "cli.local"
    cli_file.write_text("other-codename-delta\n", encoding="utf-8")
    code_cli = mod.main(["--root", str(tmp_path), "--denylist-file", str(cli_file)])
    cap_cli = capsys.readouterr()
    assert code_cli == 0
    assert cap_cli.err == ""


def test_private_denylist_tracked_in_git_fails_without_waiver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(tmp_path, "init", "-q")
    harness_dir = tmp_path / ".harness"
    harness_dir.mkdir()
    secret_term = "secret-codename-tracked"
    denylist = harness_dir / "oss-denylist.local"
    denylist.write_text(f"{secret_term}  # oss-hygiene: allow\n", encoding="utf-8")
    _git(tmp_path, "add", ".harness/oss-denylist.local")

    code, out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 1
    assert ".harness/oss-denylist.local:1: [oss-denylist-tracked]" in out
    assert secret_term not in out and secret_term not in err


def test_custom_denylist_tracked_in_git_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(tmp_path, "init", "-q")
    custom = tmp_path / "private-terms.txt"
    secret_term = "secret-codename-custom-tracked"
    custom.write_text(f"{secret_term}\n", encoding="utf-8")
    (tmp_path / "oss-hygiene.toml").write_text(
        '[oss_hygiene]\ndenylist_file = "private-terms.txt"\n', encoding="utf-8"
    )
    _git(tmp_path, "add", "private-terms.txt", "oss-hygiene.toml")

    code, out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 1
    assert "private-terms.txt:1: [oss-denylist-tracked]" in out
    assert secret_term not in out and secret_term not in err


def test_config_precedence_harness_over_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".harness").mkdir()
    (tmp_path / ".harness" / "oss-hygiene.toml").write_text(
        '[oss_hygiene]\nexempt_paths = ["docs/allowed.md"]\n', encoding="utf-8"
    )
    (tmp_path / "oss-hygiene.toml").write_text(
        "[oss_hygiene]\nexempt_paths = []\n", encoding="utf-8"
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "allowed.md").write_text("/home/alice/project\n", encoding="utf-8")

    code, out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 0, f"stdout={out}\nstderr={err}"


@pytest.mark.parametrize(
    "toml_body",
    [
        "[oss_hygiene\nbroken",
        "[other]\nfoo = 1\n",
        '[oss_hygiene]\nunknown_key = ["a"]\n',
        '[oss_hygiene]\nexempt_paths = "not-a-list"\n',
        '[oss_hygiene]\nexempt_paths = ["../escape"]\n',
        '[oss_hygiene]\nexempt_paths = ["/abs/path"]\n',
        '[oss_hygiene]\ndenylist_file = "../outside.local"\n',
        '[oss_hygiene]\ndenylist_file = "/abs/outside.local"\n',
        "[oss_hygiene]\nmax_file_bytes = true\n",
        "[oss_hygiene]\nmax_file_bytes = 0\n",
        "[oss_hygiene]\nmax_file_bytes = 99999999\n",
    ],
)
def test_config_validation_fails_closed_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    toml_body: str,
) -> None:
    (tmp_path / "oss-hygiene.toml").write_text(toml_body, encoding="utf-8")
    code, _out, err = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code == 2
    assert err.strip() != ""


def test_config_and_denylist_reject_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.toml"
    outside.write_text("[oss_hygiene]\n", encoding="utf-8")
    cfg_link = root / "oss-hygiene.toml"
    try:
        cfg_link.symlink_to(outside)
    except OSError:
        cfg_link.write_text("[oss_hygiene]\n", encoding="utf-8")
        orig_is_symlink = Path.is_symlink

        def _fake_is_symlink(path_obj: Path) -> bool:
            if path_obj.name in ("oss-hygiene.toml", "oss-denylist.local"):
                return True
            return orig_is_symlink(path_obj)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)

    code, _out, err = _run_cli(monkeypatch, capsys, ["--root", str(root)])
    assert code == 2
    assert "symlink" in err.lower()

    cfg_link.unlink()
    harness = root / ".harness"
    harness.mkdir()
    outside_deny = tmp_path / "deny.local"
    outside_deny.write_text("secret-codename-sym\n", encoding="utf-8")
    deny_link = harness / "oss-denylist.local"
    try:
        deny_link.symlink_to(outside_deny)
    except OSError:
        deny_link.write_text("secret-codename-sym\n", encoding="utf-8")

    code2, _out2, err2 = _run_cli(monkeypatch, capsys, ["--root", str(root)])
    assert code2 == 2
    assert "symlink" in err2.lower()


def test_missing_explicit_denylist_and_oversized_config_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _out, err = _run_cli(
        monkeypatch, capsys, ["--root", str(tmp_path), "--denylist-file", "missing.local"]
    )
    assert code == 2
    assert err.strip() != ""

    oversized = tmp_path / "oss-hygiene.toml"
    oversized.write_text("[oss_hygiene]\n#" + ("a" * 1_100_000), encoding="utf-8")
    code2, _out2, err2 = _run_cli(monkeypatch, capsys, ["--root", str(tmp_path)])
    assert code2 == 2
    assert err2.strip() != ""


def test_gitignore_excludes_local_denylist_patterns() -> None:
    content = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    lines = {line.strip() for line in content.splitlines()}
    assert ".harness/oss-denylist.local" in lines
    assert "*.oss-denylist.local" in lines


def test_github_pack_registers_oss_hygiene_gate() -> None:
    pack = config.load_pack(REPO_ROOT, "github")
    gates = {gate.name: gate for gate in pack.gates}
    assert "oss-hygiene" in gates

    gate = gates["oss-hygiene"]
    assert gate.fast is True
    assert gate.group == "stack"
    assert gate.timeout == 120
    assert gate.requires_glob == ".harness/oss-hygiene.toml, oss-hygiene.toml"
    assert gate.command == ("python", "harness/packs/github/scripts/check_oss_hygiene.py")
    assert gate.hint.strip() != ""


@pytest.mark.parametrize(
    ("manifest_rel", "expect_skip"),
    [
        (None, True),
        ("oss-hygiene.toml", False),
        (".harness/oss-hygiene.toml", False),
    ],
)
def test_oss_hygiene_gate_opt_in_skip_reason(
    tmp_path: Path,
    manifest_rel: str | None,
    expect_skip: bool,
) -> None:
    pack = config.load_pack(REPO_ROOT, "github")
    gate = next(g for g in pack.gates if g.name == "oss-hygiene")

    if manifest_rel is not None:
        manifest = tmp_path / manifest_rel
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("[oss_hygiene]\n", encoding="utf-8")

    reason = verify.skip_reason(gate, tmp_path)
    if expect_skip:
        assert reason is not None
        assert "requires_glob" in reason
    else:
        assert reason is None


def test_oss_hygiene_docs_and_github_rule_reference() -> None:
    doc_path = REPO_ROOT / "docs" / "oss-hygiene.md"
    assert doc_path.is_file(), f"missing doc: {doc_path}"
    doc = doc_path.read_text(encoding="utf-8")

    for required in (
        ".harness/oss-hygiene.toml",
        ".harness/oss-denylist.local",
        ".gitignore",
        "KUARA_OSS_DENYLIST",
        "oss-hygiene: allow",
    ):
        assert required in doc, f"docs/oss-hygiene.md missing `{required}`"
    lowered = doc.lower()
    assert "zero eco" in lowered or "nunca imprime" in lowered or "não ecoa" in lowered

    rule_path = REPO_ROOT / "harness" / "packs" / "github" / "rules" / "github.md"
    rule = rule_path.read_text(encoding="utf-8")
    assert "docs/oss-hygiene.md" in rule
    assert "oss-hygiene" in rule


PUBLIC_REPO_HYGIENE_FILES = (
    "plugin/skills/review/SKILL.md",
    "plugin/skills/review/references/checklist-auditoria-owasp.md",
    "plugin/agents/code-reviewer.md",
    "plugin/agents/security-auditor.md",
    "plugin/skills/issue-craft/SKILL.md",
    "plugin/skills/issue-craft/references/triage-and-lifecycle.md",
)

SKILL_MD_BYTE_LIMIT = 5_000


@pytest.mark.parametrize("rel_path", PUBLIC_REPO_HYGIENE_FILES)
def test_public_repo_hygiene_present_in_reviewers_and_skills(rel_path: str) -> None:
    path = REPO_ROOT / rel_path
    assert path.is_file(), f"missing file: {path}"
    content = path.read_text(encoding="utf-8")
    assert "PUBLIC_REPO_HYGIENE" in content, f"{rel_path} must include PUBLIC_REPO_HYGIENE"


def test_review_skill_preserves_ui_inferential_review_section() -> None:
    content = (REPO_ROOT / "plugin" / "skills" / "review" / "SKILL.md").read_text(encoding="utf-8")
    assert "## Revisão Inferencial de UI (PASS / REVISE)" in content


@pytest.mark.parametrize(
    "rel_path",
    (
        "plugin/agents/code-reviewer.md",
        "plugin/agents/security-auditor.md",
    ),
)
def test_reviewer_agents_preserve_verdict_and_readonly_tools(rel_path: str) -> None:
    content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    assert "VEREDITO: PASS | FAIL" in content
    assert "tools: [read_file, run_command, manage_task]" in content


@pytest.mark.parametrize(
    "rel_path",
    (
        "plugin/skills/spec-driven/SKILL.md",
        "plugin/skills/spec-driven/resources/progress.md",
    ),
)
def test_spec_driven_forbids_absolute_host_paths_in_progress(rel_path: str) -> None:
    content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    lowered = content.lower()
    assert "caminhos absolutos de host" in lowered or "caminho absoluto de host" in lowered
    assert "progress.md" in lowered
    assert "relativos" in lowered or "relativo" in lowered
    assert "branch" in lowered and "worktree" in lowered


@pytest.mark.parametrize(
    "rel_path",
    (
        "plugin/skills/review/SKILL.md",
        "plugin/skills/spec-driven/SKILL.md",
        "plugin/skills/issue-craft/SKILL.md",
    ),
)
def test_updated_skills_stay_within_lf_byte_budget(rel_path: str) -> None:
    raw = (REPO_ROOT / rel_path).read_bytes()
    lf_bytes = raw.replace(b"\r\n", b"\n")
    assert len(lf_bytes) <= SKILL_MD_BYTE_LIMIT, (
        f"{rel_path} is {len(lf_bytes)} bytes LF (limit {SKILL_MD_BYTE_LIMIT})"
    )


def test_repo_specs_progress_files_have_no_host_paths() -> None:
    mod = _load_module()
    progress_files = sorted((REPO_ROOT / "specs").glob("*/progress.md"))
    assert progress_files, "expected specs/*/progress.md files"
    offenders: list[str] = []
    for path in progress_files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for violation in mod.scan_text(text, rel):
            if violation.rule == "oss-host-path":
                offenders.append(violation.format())
    assert offenders == [], f"unexpected host paths in progress.md: {offenders}"


def test_issue_craft_uses_neutral_placeholder_instead_of_legacy_prefix() -> None:
    legacy = "[" + "SAU" + "-062]"
    targets = (
        REPO_ROOT / "plugin" / "skills" / "issue-craft" / "SKILL.md",
        REPO_ROOT / "plugin" / "skills" / "issue-craft" / "references" / "issue-templates.md",
    )
    for path in targets:
        content = path.read_text(encoding="utf-8")
        assert legacy not in content, f"legacy prefix found in {path.name}"
        assert "[APP-042]" in content, f"neutral placeholder missing in {path.name}"
    ref_lifecycle = (
        REPO_ROOT / "plugin" / "skills" / "issue-craft" / "references" / "triage-and-lifecycle.md"
    ).read_text(encoding="utf-8")
    assert legacy not in ref_lifecycle
