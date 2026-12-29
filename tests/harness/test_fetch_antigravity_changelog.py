"""Deterministic unit tests for tools/fetch_antigravity_changelog.py."""

from __future__ import annotations

import io
import json
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from http.client import HTTPMessage
from pathlib import Path
from typing import cast

import fetch_antigravity_changelog as collector
import pytest

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "antigravity_changelog_sample.html"
)
FIXED_NOW = "2026-11-20T18:00:00Z"


class _FakeResponse:
    """In-memory HTTP response stub supporting context manager and bounded reads."""

    def __init__(self, payload: bytes, final_url: str) -> None:
        self._stream = io.BytesIO(payload)
        self._final_url = final_url

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def geturl(self) -> str:
        return self._final_url

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _stub_opener(
    monkeypatch: pytest.MonkeyPatch,
    open_fn: Callable[[urllib.request.Request, float | None], _FakeResponse],
) -> list[object]:
    """Replace urllib.request.build_opener and record passed handlers."""
    captured_handlers: list[object] = []

    class _FakeOpener:
        def open(
            self,
            request: urllib.request.Request,
            timeout: float | None = None,
        ) -> _FakeResponse:
            return open_fn(request, timeout)

    def _fake_build_opener(*handlers: object) -> _FakeOpener:
        captured_handlers.extend(handlers)
        return _FakeOpener()

    monkeypatch.setattr(urllib.request, "build_opener", _fake_build_opener)
    return captured_handlers


def test_public_constants_match_contract() -> None:
    assert collector.DEFAULT_URL == "https://antigravity.google/docs/changelog?tab=cli"
    assert collector.ALLOWED_HOST == "antigravity.google"
    assert collector.ALLOWED_PATH_PREFIX == "/docs/changelog"
    assert collector.SUPPORTED_SURFACES == ("cli", "models", "hub")
    assert collector.DEFAULT_TIMEOUT_SECONDS == 15.0
    assert collector.DEFAULT_MAX_BYTES == 5 * 1024 * 1024
    assert collector.DEFAULT_LIMIT == 10
    assert collector.MAX_SUMMARY_CHARS == 1200
    assert collector.MAX_DETAILS_CHARS == 2500


@pytest.mark.parametrize(
    "url",
    [
        "https://antigravity.google/docs/changelog?tab=cli",
        "https://antigravity.google/docs/changelog",
        "https://antigravity.google/docs/changelog/archive",
    ],
)
def test_validate_url_accepts_allowlisted_urls(url: str) -> None:
    assert collector.validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://antigravity.google:443/docs/changelog",
        "https://antigravity.google:443/docs/changelog?tab=cli",
        "https://antigravity.google:443/docs/changelog/foo?tab=models",
    ],
)
def test_validate_url_accepts_default_https_port_443(url: str) -> None:
    assert collector.validate_url(url) == url


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://antigravity.google:8443/docs/changelog",
        "https://antigravity.google:80/docs/changelog",
        "https://" + "user" + ":" + "pass" + "@antigravity.google:443/docs/changelog",
        "https://antigravity.google:/docs/changelog",
        "https://antigravity.google:0443/docs/changelog",
        "https://antigravity.google:abc/docs/changelog",
        "https://antigravity.google:99999/docs/changelog",
    ],
)
def test_validate_url_rejects_nonstandard_port_userinfo_and_malformed_port(
    bad_url: str,
) -> None:
    with pytest.raises(ValueError):
        collector.validate_url(bad_url)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://antigravity.google/docs/changelog?tab=cli",
        "https://evil.example/docs/changelog",
        "https://antigravity.google/blog",
        "https://sub.antigravity.google/docs/changelog",
    ],
)
def test_validate_url_rejects_disallowed_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        collector.validate_url(bad_url)


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://antigravity.google/docs/changelog/../blog",
        "https://antigravity.google/docs/changelog/..",
        "https://antigravity.google/docs/changelog/%2e%2e/x",
    ],
)
def test_validate_url_rejects_dotdot_traversal(bad_url: str) -> None:
    with pytest.raises(ValueError):
        collector.validate_url(bad_url)


def test_main_returns_exit_code_2_for_disallowed_url() -> None:
    assert collector.main(["--url", "https://evil.example/docs/changelog"]) == 2


def test_default_ssl_context_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx_calls: list[bool] = []
    recorded_timeouts: list[float | None] = []

    def _fake_create_default_context() -> ssl.SSLContext:
        ctx_calls.append(True)
        return sentinel_ctx

    monkeypatch.setattr(ssl, "create_default_context", _fake_create_default_context)
    handlers = _stub_opener(
        monkeypatch,
        lambda req, timeout: (
            recorded_timeouts.append(timeout) or _FakeResponse(b"<html></html>", req.full_url)
        ),
    )

    html = collector.fetch_html(collector.DEFAULT_URL, timeout=7.5)

    assert html == "<html></html>"
    assert ctx_calls == [True]
    assert recorded_timeouts == [7.5]
    assert any(isinstance(handler, urllib.request.HTTPSHandler) for handler in handlers)


def test_validate_url_and_redirect_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    handlers: list[object] = []

    def _redirect_open(req: urllib.request.Request, _timeout: float | None) -> _FakeResponse:
        redirect_handler = next(
            (h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)),
            None,
        )
        assert redirect_handler is not None
        redirect_handler.redirect_request(
            req,
            io.BytesIO(b""),
            302,
            "Found",
            HTTPMessage(),
            "https://evil.example/docs/changelog",
        )
        return _FakeResponse(b"", "https://evil.example/docs/changelog")

    handlers = _stub_opener(monkeypatch, _redirect_open)

    with pytest.raises(ValueError):
        collector.fetch_html(collector.DEFAULT_URL)
    assert collector.main(["--url", collector.DEFAULT_URL]) == 2


def test_rejects_oversized_response_and_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_opener(
        monkeypatch,
        lambda req, _timeout: _FakeResponse(b"x" * 128, req.full_url),
    )
    with pytest.raises((OSError, RuntimeError)):
        collector.fetch_html(collector.DEFAULT_URL, max_bytes=64)
    assert collector.main(["--max-bytes", "64"]) == 1

    def _raise_http_error(req: urllib.request.Request, _timeout: float | None) -> _FakeResponse:
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", HTTPMessage(), None)

    _stub_opener(monkeypatch, _raise_http_error)
    assert collector.main([]) == 1

    def _raise_url_error(_req: urllib.request.Request, _timeout: float | None) -> _FakeResponse:
        raise urllib.error.URLError("connection refused")

    _stub_opener(monkeypatch, _raise_url_error)
    assert collector.main([]) == 1


def test_ignores_script_style_svg_and_other_surfaces() -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")
    entries = collector.parse_changelog_html(html, surfaces=("cli", "models", "hub"))
    keys = [entry.key for entry in entries]

    assert "rel-ide-2.8.0" not in keys
    assert keys == [
        "models/gemini-4-neon",
        "models/gemini-4-hydrogen",
        "rel-cli-1.5.12",
        "rel-cli-1.5.11",
        "rel-hub-2.33.0",
        "rel-hub-2.32.2",
    ]

    cli_1511 = next(entry for entry in entries if entry.key == "rel-cli-1.5.11")
    combined_text = f"{cli_1511.title} {cli_1511.summary} {cli_1511.details}"
    assert "window.__ignored" not in combined_text
    assert ".x{}" not in combined_text
    assert "M0 0" not in combined_text

    cli_1512 = next(entry for entry in entries if entry.key == "rel-cli-1.5.12")
    assert "Fixes" in cli_1512.details
    assert "Fixed retry bug." in cli_1512.details


def test_deduplicates_model_release_across_tabs() -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")
    entries = collector.parse_changelog_html(html, surfaces=("cli", "models", "hub"))
    neon_entries = [entry for entry in entries if entry.key == "models/gemini-4-neon"]

    assert len(neon_entries) == 1
    assert neon_entries[0].surface == "models"
    assert neon_entries[0].title == "Gemini 4 Neon"
    assert neon_entries[0].blog_url.endswith("/blog/gemini-4-neon-in-google-antigravity")


def test_parse_and_json_contract(capsys: pytest.CaptureFixture[str]) -> None:
    result = collector.run(html_file=FIXTURE_PATH, now_fn=lambda: FIXED_NOW)
    assert isinstance(result, collector.FetchResult)
    assert result.fetched_at == FIXED_NOW
    assert result.cursor_not_found == []
    assert result.latest_cursors == {
        "cli": "rel-cli-1.5.12",
        "models": "models/gemini-4-neon",
        "hub": "rel-hub-2.33.0",
    }

    exit_code = collector.main(["--html-file", str(FIXTURE_PATH)], now_fn=lambda: FIXED_NOW)
    assert exit_code == 0

    payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
    assert set(payload.keys()) == {
        "fetched_at",
        "source_url",
        "surfaces",
        "latest_cursors",
        "cursor_not_found",
        "entries",
    }
    assert payload["fetched_at"] == FIXED_NOW
    assert payload["source_url"] == collector.DEFAULT_URL
    assert payload["surfaces"] == ["cli", "models", "hub"]
    assert payload["latest_cursors"] == {
        "cli": "rel-cli-1.5.12",
        "models": "models/gemini-4-neon",
        "hub": "rel-hub-2.33.0",
    }
    assert payload["cursor_not_found"] == []

    entries = cast(list[dict[str, object]], payload["entries"])
    assert len(entries) == 6
    expected_entry_keys = {
        "key",
        "surface",
        "version",
        "date",
        "title",
        "summary",
        "details",
        "url",
        "blog_url",
    }
    for item in entries:
        assert set(item.keys()) == expected_entry_keys


def test_since_filtering_and_empty_delta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = collector.main(
        [
            "--html-file",
            str(FIXTURE_PATH),
            "--since",
            "cli=rel-cli-1.5.11",
            "--since",
            "models=models/gemini-4-hydrogen",
            "--since",
            "hub=rel-hub-2.32.2",
        ],
        now_fn=lambda: FIXED_NOW,
    )
    assert exit_code == 0
    payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
    entries = cast(list[dict[str, object]], payload["entries"])
    assert [item["key"] for item in entries] == [
        "models/gemini-4-neon",
        "rel-cli-1.5.12",
        "rel-hub-2.33.0",
    ]
    assert payload["cursor_not_found"] == []

    since_file = tmp_path / "cursors.json"
    since_file.write_text(
        json.dumps(
            {
                "cli": "rel-cli-1.5.12",
                "models": "models/gemini-4-neon",
                "hub": "rel-hub-2.33.0",
            }
        ),
        encoding="utf-8",
    )
    exit_empty = collector.main(
        ["--html-file", str(FIXTURE_PATH), "--since-json", str(since_file)],
        now_fn=lambda: FIXED_NOW,
    )
    assert exit_empty == 0
    empty_payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
    assert empty_payload["entries"] == []
    assert empty_payload["cursor_not_found"] == []
    assert empty_payload["latest_cursors"] == {
        "cli": "rel-cli-1.5.12",
        "models": "models/gemini-4-neon",
        "hub": "rel-hub-2.33.0",
    }


def test_missing_cursor_sets_not_found_and_applies_limit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = collector.main(
        [
            "--html-file",
            str(FIXTURE_PATH),
            "--since",
            "cli=rel-cli-0.0.0",
            "--since",
            "models=models/gemini-4-neon",
            "--since",
            "hub=rel-hub-2.33.0",
            "--limit",
            "1",
        ],
        now_fn=lambda: FIXED_NOW,
    )
    assert exit_code == 0
    payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
    assert payload["cursor_not_found"] == ["cli"]
    entries = cast(list[dict[str, object]], payload["entries"])
    assert [item["key"] for item in entries] == ["rel-cli-1.5.12"]
    assert payload["latest_cursors"] == {
        "cli": "rel-cli-1.5.12",
        "models": "models/gemini-4-neon",
        "hub": "rel-hub-2.33.0",
    }


def test_sanitizes_invisible_chars_and_truncates() -> None:
    long_summary = "A" * (collector.MAX_SUMMARY_CHARS + 200)
    long_details = "B" * (collector.MAX_DETAILS_CHARS + 300)
    invisible_payload = "\x00\x1b\u00ad\u034f\u061c\u180e\u200b\u202e\ufeff\U000e0041"
    synthetic_html = (
        "<html><body><main><section data-tab='cli'>"
        "<article class='rn-row release-entry' id='rel-cli-9.9.9'>"
        "<a href='/releases?tab=cli&version=9.9.9' class='rn-version-tag'>v9.9.9</a>"
        "<time class='rn-date-text'>November 20, 2026</time>"
        f"<h3 class='rn-headline'>Clean{invisible_payload}Title</h3>"
        f"<div class='rn-summary'><p>{invisible_payload}{long_summary}</p></div>"
        f"<details><summary>More{invisible_payload}</summary><p>{long_details}</p></details>"
        "</article></section></main></body></html>"
    )

    entries = collector.parse_changelog_html(synthetic_html, surfaces=("cli",))
    assert len(entries) == 1
    entry = entries[0]

    for forbidden in (
        "\x00",
        "\x1b",
        "\u00ad",
        "\u034f",
        "\u061c",
        "\u180e",
        "\u200b",
        "\u202e",
        "\ufeff",
        "\U000e0041",
    ):
        assert forbidden not in entry.title
        assert forbidden not in entry.summary
        assert forbidden not in entry.details

    assert entry.title == "CleanTitle"
    assert len(entry.summary) <= collector.MAX_SUMMARY_CHARS
    assert len(entry.details) <= collector.MAX_DETAILS_CHARS


@pytest.mark.parametrize(
    "malicious_href",
    [
        "java" + "script:alert(1)",
        "data:" + "text/html;base64,PGI+",
        "http://antigravity.google/releases?tab=cli&version=1.0.0",
        "//evil.example/x",
        "/blog/../secret",
    ],
)
def test_sanitizes_malicious_extracted_urls(malicious_href: str) -> None:
    js_href = "java" + "script:alert(1)"
    synthetic_html = (
        "<html><body><main><section data-tab='cli'>"
        "<article class='rn-row release-entry' id='rel-cli-a b'>"
        f"<a href='{malicious_href}' class='rn-version-tag'>v1.0.0</a>"
        "<h3 class='rn-headline'>CLI update</h3>"
        "</article>"
        "</section><section data-tab='models'>"
        "<article class='rn-row release-entry' id='rel-models-x' data-release-key='models/x'>"
        "<h3 class='rn-headline'>Model X</h3>"
        f"<a href='{js_href}' class='rn-model-link'>Blog</a>"
        "</article>"
        "<article class='rn-row release-entry' id='rel-models-y' data-release-key='models/y'>"
        "<h3 class='rn-headline'>Model Y</h3>"
        "<a href='https://evil.example/blog' class='rn-model-link'>Blog</a>"
        "</article>"
        "<article class='rn-row release-entry' id='rel-models-z' data-release-key='models/z'>"
        "<h3 class='rn-headline'>Model Z</h3>"
        f"<a href='{malicious_href}' class='rn-model-link'>Blog</a>"
        "</article></section></main></body></html>"
    )

    entries = collector.parse_changelog_html(synthetic_html, surfaces=("cli", "models"))
    cli_entry = next(entry for entry in entries if entry.surface == "cli")
    model_x = next(entry for entry in entries if entry.key == "models/x")
    model_y = next(entry for entry in entries if entry.key == "models/y")
    model_z = next(entry for entry in entries if entry.key == "models/z")

    assert cli_entry.url == "https://antigravity.google/docs/changelog#rel-cli-a%20b"
    assert model_x.blog_url == ""
    assert model_y.blog_url == ""
    assert model_z.blog_url == ""


def test_sanitize_extracted_url_accepts_port_443() -> None:
    fallback = "https://antigravity.google/docs/changelog#fallback"
    url = "https://antigravity.google:443/releases?tab=models&version=helium"
    assert (
        collector._sanitize_extracted_url(url, allow_fallback=fallback)  # pyright: ignore[reportPrivateUsage]
        == url
    )

    long_url = f"https://antigravity.google:443/docs/changelog?q={'a' * 600}"
    sanitized = collector._sanitize_extracted_url(  # pyright: ignore[reportPrivateUsage]
        long_url,
        allow_fallback=fallback,
    )
    assert sanitized.startswith("https://antigravity.google:443/docs/changelog?q=")
    assert len(sanitized) == collector.MAX_URL_CHARS
    assert sanitized.endswith("...")


@pytest.mark.parametrize(
    "bad_href",
    [
        "https://antigravity.google:8443/docs/changelog",
        "https://" + "user" + ":" + "pass" + "@antigravity.google:443/docs/changelog",
        "https://antigravity.google:/docs/changelog",
        "https://antigravity.google:0443/docs/changelog",
        "https://antigravity.google:abc/docs/changelog",
        "https://antigravity.google:99999/docs/changelog",
    ],
)
def test_sanitize_extracted_url_falls_back_on_bad_port_or_userinfo(bad_href: str) -> None:
    fallback = "https://antigravity.google/docs/changelog#fallback"
    assert (
        collector._sanitize_extracted_url(bad_href, allow_fallback=fallback)  # pyright: ignore[reportPrivateUsage]
        == fallback
    )

    long_fallback = f"https://antigravity.google/docs/changelog#{'x' * 600}"
    result = collector._sanitize_extracted_url(  # pyright: ignore[reportPrivateUsage]
        bad_href,
        allow_fallback=long_fallback,
    )
    assert len(result) == collector.MAX_URL_CHARS
    assert result.endswith("...")


def test_extract_entries_parses_gemini_helium_model() -> None:
    synthetic_html = (
        "<!doctype html><html><body><main><section data-tab='models'>"
        "<article class='rn-row release-entry rn-model-row' "
        "id='rel-models-gemini-helium' data-release-key='models/gemini-helium'>"
        "<div class='rn-meta'>"
        "<time class='rn-date rn-model-date' datetime='2026-12-18'>December 18, 2026</time>"
        "</div>"
        "<div class='rn-body'>"
        "<h3 class='rn-headline rn-model-name'>Gemini Helium</h3>"
        "<div class='rn-summary rn-model-summary'>"
        "<p>Gemini Helium model launch for fast agentic execution.</p>"
        "</div>"
        "<a href='https://antigravity.google:443/blog/gemini-helium' class='rn-model-link'>"
        "Read on the Antigravity blog</a>"
        "</div></article></section></main></body></html>"
    )
    entries = collector.parse_changelog_html(synthetic_html, surfaces=("models",))
    assert len(entries) == 1
    entry = entries[0]
    assert entry.key == "models/gemini-helium"
    assert entry.surface == "models"
    assert entry.date == "2026-12-18"
    assert entry.title == "Gemini Helium"
    assert "Gemini Helium" in entry.summary
    assert entry.url == "https://antigravity.google/docs/changelog#rel-models-gemini-helium"
    assert entry.blog_url == "https://antigravity.google:443/blog/gemini-helium"


def test_truncates_all_release_entry_fields() -> None:
    assert collector.MAX_KEY_CHARS == 128
    assert collector.MAX_SURFACE_CHARS == 32
    assert collector.MAX_VERSION_CHARS == 64
    assert collector.MAX_DATE_CHARS == 64
    assert collector.MAX_TITLE_CHARS == 300
    assert collector.MAX_URL_CHARS == 512

    long_key = f"models/{'k' * 200}"
    long_version = f"v{'1' * 100}"
    long_date = f"2026-{'1' * 100}"
    long_title = "T" * 400
    long_summary = "S" * (collector.MAX_SUMMARY_CHARS + 200)
    long_details = "D" * (collector.MAX_DETAILS_CHARS + 200)
    long_url = f"/releases?tab=models&q={'u' * 600}"
    long_blog = f"/blog/{'b' * 600}"

    synthetic_html = (
        "<html><body><main><section data-tab='models'>"
        f"<article class='rn-row release-entry' id='rel-models-long' data-release-key='{long_key}'>"
        f"<a href='{long_url}' class='rn-version-tag'>{long_version}</a>"
        f"<time datetime='{long_date}'>Nov 20</time>"
        f"<h3 class='rn-headline'>{long_title}</h3>"
        f"<div class='rn-summary'><p>{long_summary}</p></div>"
        f"<details><p>{long_details}</p></details>"
        f"<a href='{long_blog}' class='rn-model-link'>Blog</a>"
        "</article></section></main></body></html>"
    )

    entries = collector.parse_changelog_html(synthetic_html, surfaces=("models",))
    assert len(entries) == 1
    entry = entries[0]

    assert len(entry.key) == collector.MAX_KEY_CHARS
    assert len(entry.surface) <= collector.MAX_SURFACE_CHARS
    assert len(entry.version) == collector.MAX_VERSION_CHARS
    assert len(entry.date) == collector.MAX_DATE_CHARS
    assert len(entry.title) == collector.MAX_TITLE_CHARS
    assert len(entry.url) == collector.MAX_URL_CHARS
    assert len(entry.blog_url) == collector.MAX_URL_CHARS
    assert len(entry.summary) == collector.MAX_SUMMARY_CHARS
    assert len(entry.details) == collector.MAX_DETAILS_CHARS


def test_html_file_respects_max_bytes(tmp_path: Path) -> None:
    html_path = tmp_path / "oversized.html"
    html_path.write_bytes(b"<html><body>" + (b"x" * 100) + b"</body></html>")

    with pytest.raises((OSError, RuntimeError)):
        collector.run(html_file=html_path, max_bytes=64)

    assert collector.main(["--html-file", str(html_path), "--max-bytes", "64"]) == 1


@pytest.mark.parametrize(
    "args",
    [
        ["--timeout", "0"],
        ["--timeout", "-1"],
        ["--limit", "0"],
        ["--max-bytes", "0"],
    ],
)
def test_cli_rejects_invalid_numeric_flags(args: list[str]) -> None:
    assert collector.main(args) == 2


def test_cli_filters_surfaces_subset(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = collector.main(
        ["--html-file", str(FIXTURE_PATH), "--surfaces", "cli"],
        now_fn=lambda: FIXED_NOW,
    )
    assert exit_code == 0

    payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
    assert payload["surfaces"] == ["cli"]
    entries = cast(list[dict[str, object]], payload["entries"])
    assert [item["key"] for item in entries] == ["rel-cli-1.5.12", "rel-cli-1.5.11"]
    assert all(item["surface"] == "cli" for item in entries)


def test_main_reconfigures_stdout_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str | None, str | None]] = []

    class _StdoutWrapper(io.StringIO):
        def reconfigure(
            self,
            *,
            encoding: str | None = None,
            errors: str | None = None,
        ) -> None:
            calls.append((encoding, errors))

    wrapper = _StdoutWrapper()
    monkeypatch.setattr(sys, "stdout", wrapper)

    exit_code = collector.main(
        ["--html-file", str(FIXTURE_PATH)],
        now_fn=lambda: FIXED_NOW,
    )

    assert exit_code == 0
    assert calls == [("utf-8", "replace")]
    payload = cast(dict[str, object], json.loads(wrapper.getvalue()))
    assert payload["fetched_at"] == FIXED_NOW


def test_workspace_skill_contract() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    sidecar_path = repo_root / "docs" / "automations" / "antigravity-changelog-watch.sidecar.json"
    assert not sidecar_path.exists()

    skill_path = repo_root / ".agents" / "skills" / "antigravity-changelog-watch" / "SKILL.md"
    assert skill_path.is_file()
    content = skill_path.read_text(encoding="utf-8")
    lines = content.splitlines()
    assert lines[0].strip() == "---"
    closing_index = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    meta: dict[str, str] = {}
    for line in lines[1:closing_index]:
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")

    assert meta.get("name") == "antigravity-changelog-watch"
    description = meta.get("description", "")
    assert 30 <= len(description) <= 1024

    for token in (
        "/antigravity-changelog-watch",
        "trello-use",
        "docs/automations/antigravity-changelog-watch.md",
        "tools/fetch_antigravity_changelog.py",
        "tools/watch_worktree.py",
        ".harness-work/",
        "spec-driven",
        "~/.gemini/config/",
    ):
        assert token in content


def test_runbook_contract() -> None:
    runbook_path = (
        Path(__file__).resolve().parents[2]
        / "docs"
        / "automations"
        / "antigravity-changelog-watch.md"
    )
    content = runbook_path.read_text(encoding="utf-8")

    required_tokens = (
        "/antigravity-changelog-watch",
        ".agents/skills/antigravity-changelog-watch/SKILL.md",
        "https://trello.com/b/cgDbsJ0s/ai-harness",
        "ari:cloud:trello::board/workspace/60c8ec0bb43db526efd5ab87/6b0088691e603d2b3db86b11",
        "BACKLOG",
        "ari:cloud:trello::list/workspace/60c8ec0bb43db526efd5ab87/6b0088725c15e8b60e1bb666",
        "DESCARTADOS",
        "ari:cloud:trello::list/workspace/60c8ec0bb43db526efd5ab87/6b008876cedded806c565356",
        "APROVADOS",
        "ari:cloud:trello::list/workspace/60c8ec0bb43db526efd5ab87/6b0088793a89573bf4a14079",
        "CONCLUÍDOS",
        "ari:cloud:trello::list/workspace/60c8ec0bb43db526efd5ab87/6b00887ba96f0df20f0d6f0a",
        "⚙️ Cursor de Varredura — Antigravity Changelog",
        "list_comments",
        "gh pr list --state open",
        "pr-aberto",
        "decisao-humana",
        "Release ID",
        "last_checked_at",
        "--since-json .harness-work/cursors.json",
        "watch_worktree.py",
        ".harness-work/",
        "verify.py",
        "add_comment",
        "spec-driven",
    )
    for token in required_tokens:
        assert token in content

    for forbidden_token in (
        "CRON_TZ",
        "sidecar.json",
        "~/.gemini/config/sidecars/",
        "sidecar://dashboard",
    ):
        assert forbidden_token not in content
