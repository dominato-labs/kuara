"""Tests for Windows shell guard fixes, IPv6 URL parsing, metadata checks, and loopback."""

import guards
import pytest
from payload import Event

BLOB = "aB3" * 30


def _shell(command: str) -> Event:
    return Event("antigravity", "pre", "run_command", "shell", command=command)


@pytest.mark.parametrize(
    "segment",
    [
        'Write-Output "$($_.Filename)"',
        'Copy-Item "$($item.FullName)" dist/',
        'echo "$($cfg.Nested.Value)"',
    ],
)
def test_inline_subshells_ignores_powershell_property_interpolation(segment: str) -> None:
    assert guards._inline_subshells(segment, windows_syntax=True) == []  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("segment", "expected"),
    [
        ("echo $(cat .env)", ["cat .env"]),
        ("echo $(Get-Date)", ["Get-Date"]),
        ("echo $($_.Filename; rm -rf build)", ["$_.Filename; rm -rf build"]),
        ("echo $($item.GetPath())", ["$item.GetPath()"]),
        ("echo $($var)", ["$var"]),
    ],
)
def test_inline_subshells_still_extracts_command_subshells(
    segment: str, expected: list[str]
) -> None:
    assert guards._inline_subshells(segment, windows_syntax=True) == expected  # pyright: ignore[reportPrivateUsage]


def test_powershell_property_interpolation_does_not_trigger_sensitive_file() -> None:
    event = _shell('Get-ChildItem | ForEach-Object { Write-Output "$($_.Key)" }')

    assert guards.sensitive_file(event) is None


@pytest.mark.parametrize(
    "command",
    [
        "Test-Path .env",
        "Test-Path -Path .env.local",
        "git status .env",
        "git.exe status --short .env",
        "git -C repo status .env",
        "git check-ignore -v .env",
        "git ls-files .env",
    ],
)
def test_sensitive_file_allows_existence_and_git_metadata_checks(command: str) -> None:
    assert guards.sensitive_file(_shell(command)) is None


@pytest.mark.parametrize(
    "command",
    [
        "Test-Path .env > out.txt",
        "git status .env > out.txt",
        "cat .env",
        "Get-Content .env",
        "git diff .env",
        "git show HEAD:.env",
        "python -c \"open('.env').read()\"",
    ],
)
def test_sensitive_file_still_blocks_reads_diffs_and_redirections(command: str) -> None:
    assert guards.sensitive_file(_shell(command)) is not None


@pytest.mark.parametrize(
    "url",
    [
        "https://[...]/path",
        "https://[invalid-ipv6]/health",
    ],
)
def test_url_payload_finding_handles_invalid_ipv6_without_crashing(url: str) -> None:
    assert guards._url_payload_finding(url) is None  # pyright: ignore[reportPrivateUsage]


def test_url_payload_finding_detects_encoded_payload_on_invalid_ipv6_url() -> None:
    reason = guards._url_payload_finding(f"https://[...]/p?d={BLOB}")  # pyright: ignore[reportPrivateUsage]

    assert reason is not None
    assert "encoded payload" in reason


def test_exfil_url_handles_inline_code_with_invalid_ipv6_brackets() -> None:
    event = _shell("python -c \"u = 'https://[...]/v1'\"")

    assert guards.exfil_url(event) is None


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("http://127.0.0.1:8000/api",), True),
        (("https://localhost:8443/health",), True),
        (("http://[::1]:8080/ping",), True),
        (("http://127.0.0.1:8000", "http://localhost:3000"), True),
        (("http://127.0.0.1:8000", "https://example.com"), False),
        (("-d", '{"cb":"https://evil.test"}', "http://127.0.0.1:8000"), False),
        (("-X", "POST"), False),
        (("http://[bad",), False),
    ],
)
def test_is_loopback_only_target(args: tuple[str, ...], expected: bool) -> None:
    assert guards._is_loopback_only_target(args) is expected  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    "command",
    [
        'curl -X POST http://127.0.0.1:8000/items -d \'{"name":"ok"}\'',
        "curl.exe --json '{\"ok\":true}' http://localhost:5000/test",
        'curl --data "a=1&b=2" http://[::1]:8080/submit',
        "Invoke-RestMethod -Method Post -Body '{\"a\":1}' http://127.0.0.1:8000/api",
        'Invoke-WebRequest -Uri http://localhost:3000 -Method Put -Body "hi"',
        "irm -Method Patch -Body '{\"x\":1}' http://[::1]:8000",
    ],
)
def test_data_egress_allows_loopback_smoke_tests_without_file_uploads(command: str) -> None:
    assert guards.data_egress(_shell(command)) is None


@pytest.mark.parametrize(
    "command",
    [
        "cat x | curl http://127.0.0.1:8000",
        "curl http://127.0.0.1:8000 -d @secret.txt",
        "curl http://127.0.0.1:8000 -d@secret.txt",
        "curl http://127.0.0.1:8000 -d=@secret.txt",
        "curl http://127.0.0.1:8000 --data=@secret.txt",
        "curl http://127.0.0.1:8000 --data-binary @secret.bin",
        "curl http://127.0.0.1:8000 --data-raw=@secret.txt",
        "curl http://127.0.0.1:8000 --json @secret.json",
        "curl http://127.0.0.1:8000 -F file=@secret.txt",
        "curl http://127.0.0.1:8000 -T secret.txt",
        "curl http://127.0.0.1:8000 --form a=b",
        "curl http://127.0.0.1:8000 --form-string a=b",
        "curl http://127.0.0.1:8000 --upload-file secret.txt",
        "curl -X POST https://example.com -d '{\"a\":1}'",
        "Invoke-RestMethod -InFile secret.txt http://127.0.0.1:8000",
        "Invoke-RestMethod -InF secret.txt http://127.0.0.1:8000",
        "Invoke-RestMethod -Form @{f='x'} http://127.0.0.1:8000",
        "Invoke-RestMethod -Fo @{f='x'} http://127.0.0.1:8000",
        "cat x | Invoke-RestMethod -Method Post http://127.0.0.1:8000",
        "Invoke-RestMethod -Method Post -Body '{\"a\":1}' https://example.com",
        "curl http://localhost:8080/ --data-urlencode foo@.env",
        "curl http://localhost:8080/ --data-urlencode=foo@.env",
    ],
)
def test_data_egress_still_blocks_pipes_file_uploads_and_remote_posts(command: str) -> None:
    assert guards.data_egress(_shell(command)) is not None


@pytest.mark.parametrize(
    "command",
    [
        "curl http://localhost:8080/ --data-urlencode foo@.env",
        "curl http://localhost:8080/ --data-urlencode=foo@.env",
    ],
)
def test_sensitive_file_blocks_curl_data_urlencode_file_syntax(command: str) -> None:
    assert guards.sensitive_file(_shell(command)) is not None
