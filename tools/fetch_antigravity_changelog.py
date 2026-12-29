"""Stdlib-only collector for the official Google Antigravity changelog."""

from __future__ import annotations

import argparse
import json
import math
import posixpath
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, cast

DEFAULT_URL = "https://antigravity.google/docs/changelog?tab=cli"
ALLOWED_HOST = "antigravity.google"
ALLOWED_PATH_PREFIX = "/docs/changelog"
SUPPORTED_SURFACES: tuple[str, ...] = ("cli", "models", "hub")
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_LIMIT = 10
MAX_KEY_CHARS = 128
MAX_SURFACE_CHARS = 32
MAX_VERSION_CHARS = 64
MAX_DATE_CHARS = 64
MAX_TITLE_CHARS = 300
MAX_URL_CHARS = 512
MAX_SUMMARY_CHARS = 1200
MAX_DETAILS_CHARS = 2500

_BASE_ORIGIN = f"https://{ALLOWED_HOST}"
_CHANGELOG_URL = f"{_BASE_ORIGIN}{ALLOWED_PATH_PREFIX}"
_INVISIBLE_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e"
    r"\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)
_WHITESPACE_RE = re.compile(r"\s+")
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_BLOCK_TAGS = frozenset(
    {
        "blockquote",
        "dd",
        "div",
        "dl",
        "dt",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "td",
        "th",
        "tr",
        "ul",
    }
)
_IGNORED_CONTAINER_TAGS = frozenset({"script", "style", "svg"})


@dataclass(frozen=True, slots=True)
class ReleaseEntry:
    """Normalized changelog entry extracted from an allowlisted surface."""

    key: str
    surface: str
    version: str
    date: str
    title: str
    summary: str
    details: str
    url: str
    blog_url: str


@dataclass(frozen=True, slots=True)
class FetchResult:
    """JSON-serializable collector output payload."""

    fetched_at: str
    source_url: str
    surfaces: list[str]
    latest_cursors: dict[str, str]
    cursor_not_found: list[str]
    entries: list[ReleaseEntry]


def _default_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sanitize_text(text: str) -> str:
    cleaned = _INVISIBLE_CHARS_RE.sub("", text)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return f"{text[: max_chars - 3].rstrip()}..."


def _is_allowed_https_host_port(parsed: urllib.parse.SplitResult) -> bool:
    """Return True only for allowlisted host with no userinfo and implicit or :443 port."""
    if parsed.username is not None or parsed.password is not None:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port not in (None, 443):
        return False
    return parsed.hostname == ALLOWED_HOST and parsed.netloc in (
        ALLOWED_HOST,
        f"{ALLOWED_HOST}:443",
    )


def validate_url(url: str) -> str:
    """Validate that a URL stays strictly within the antigravity.google changelog allowlist."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise ValueError(f"URL scheme must be https: {url}")
    if not _is_allowed_https_host_port(parsed):
        raise ValueError(f"URL host is not allowlisted ({ALLOWED_HOST}): {url}")
    unquoted_path = urllib.parse.unquote(parsed.path)
    if ".." in parsed.path.split("/") or ".." in unquoted_path.split("/") or "\\" in unquoted_path:
        raise ValueError(f"URL path must not contain '..' or '\\' segments: {url}")
    norm = posixpath.normpath(parsed.path)
    if norm != ALLOWED_PATH_PREFIX and not norm.startswith(f"{ALLOWED_PATH_PREFIX}/"):
        raise ValueError(f"URL path must start with {ALLOWED_PATH_PREFIX}: {url}")
    return url


def _sanitize_extracted_url(raw_href: str, *, allow_fallback: str) -> str:
    """Resolve and allowlist-check an HTML href, falling back safely if invalid."""
    cleaned_href = _sanitize_text(raw_href)
    if not cleaned_href:
        return _truncate(allow_fallback, MAX_URL_CHARS)
    try:
        raw_split = urllib.parse.urlsplit(cleaned_href)
        raw_unquoted_path = urllib.parse.unquote(raw_split.path)
        if (
            ".." in raw_split.path.split("/")
            or ".." in raw_unquoted_path.split("/")
            or "\\" in raw_split.path
            or "\\" in raw_unquoted_path
        ):
            return _truncate(allow_fallback, MAX_URL_CHARS)
        resolved = urllib.parse.urljoin(_BASE_ORIGIN, cleaned_href)
        parsed = urllib.parse.urlsplit(resolved)
    except ValueError:
        return _truncate(allow_fallback, MAX_URL_CHARS)
    if parsed.scheme != "https":
        return _truncate(allow_fallback, MAX_URL_CHARS)
    if not _is_allowed_https_host_port(parsed):
        return _truncate(allow_fallback, MAX_URL_CHARS)
    if ".." in parsed.path.split("/"):
        return _truncate(allow_fallback, MAX_URL_CHARS)
    if parsed.path:
        norm = posixpath.normpath(parsed.path)
        if ".." in norm.split("/") or not norm.startswith("/"):
            return _truncate(allow_fallback, MAX_URL_CHARS)
    return _truncate(_sanitize_text(resolved), MAX_URL_CHARS)


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that enforces the changelog URL allowlist on every hop."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_html(
    url: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> str:
    """Fetch changelog HTML using default TLS verification, timeout, and byte cap."""
    validated_url = validate_url(url)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout must be > 0: {timeout}")
    if max_bytes <= 0:
        raise ValueError(f"max_bytes must be > 0: {max_bytes}")

    ssl_context = ssl.create_default_context()
    opener = urllib.request.build_opener(
        _AllowlistedRedirectHandler(),
        urllib.request.HTTPSHandler(context=ssl_context),
    )
    request = urllib.request.Request(
        validated_url,
        headers={
            "User-Agent": "ai-harness-changelog-watch/1.0",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with cast(IO[bytes], opener.open(request, timeout=timeout)) as response:
        geturl = getattr(response, "geturl", None)
        if callable(geturl):
            final_url = str(geturl())
            if final_url:
                validate_url(final_url)
        payload = response.read(max_bytes + 1)

    if len(payload) > max_bytes:
        raise RuntimeError(f"Response exceeded maximum allowed size of {max_bytes} bytes")
    return payload.decode("utf-8", errors="replace")


class _ArticleState:
    """Mutable buffer used while parsing a single <article> release node."""

    def __init__(self, key: str, surface: str, article_id: str) -> None:
        self.key = key
        self.surface = surface
        self.article_id = article_id
        self.date_attr = ""
        self.version_href = ""
        self.blog_href = ""
        self.buffers: dict[str, list[str]] = {
            "version": [],
            "date": [],
            "title": [],
            "summary": [],
            "details": [],
        }

    def append_space(self, field: str | None) -> None:
        if field is None:
            return
        buf = self.buffers[field]
        if buf and not buf[-1].endswith((" ", "\n", "\t")):
            buf.append(" ")

    def to_entry(self) -> ReleaseEntry:
        key = _truncate(_sanitize_text(self.key), MAX_KEY_CHARS)
        surface = _truncate(_sanitize_text(self.surface), MAX_SURFACE_CHARS)
        version = _truncate(
            _sanitize_text("".join(self.buffers["version"])),
            MAX_VERSION_CHARS,
        )
        date_text = _truncate(
            _sanitize_text(self.date_attr if self.date_attr else "".join(self.buffers["date"])),
            MAX_DATE_CHARS,
        )
        title = _truncate(
            _sanitize_text("".join(self.buffers["title"])),
            MAX_TITLE_CHARS,
        )
        summary = _truncate(
            _sanitize_text("".join(self.buffers["summary"])),
            MAX_SUMMARY_CHARS,
        )
        details = _truncate(
            _sanitize_text("".join(self.buffers["details"])),
            MAX_DETAILS_CHARS,
        )
        safe_id = urllib.parse.quote(_sanitize_text(self.article_id), safe="")
        fallback_url = f"{_CHANGELOG_URL}#{safe_id}"
        url = _sanitize_extracted_url(self.version_href, allow_fallback=fallback_url)
        blog_url = _sanitize_extracted_url(self.blog_href, allow_fallback="")

        return ReleaseEntry(
            key=key,
            surface=surface,
            version=version,
            date=date_text,
            title=title,
            summary=summary,
            details=details,
            url=url,
            blog_url=blog_url,
        )


def _classify_article(article_id: str, release_key: str) -> tuple[str, str] | None:
    if release_key.startswith("models/") or article_id.startswith("rel-models-"):
        return ("models", release_key if release_key else article_id)
    if article_id.startswith("rel-cli-"):
        return ("cli", release_key if release_key else article_id)
    if article_id.startswith("rel-hub-"):
        return ("hub", release_key if release_key else article_id)
    return None


class _ChangelogParser(HTMLParser):
    """Streaming HTMLParser extracting allowlisted release entries."""

    def __init__(self, requested_surfaces: set[str]) -> None:
        super().__init__(convert_charrefs=True)
        self._requested_surfaces = requested_surfaces
        self._seen_keys: set[str] = set()
        self.entries: list[ReleaseEntry] = []
        self._current: _ArticleState | None = None
        self._element_stack: list[tuple[str, str | None]] = []
        self._ignored_counts: dict[str, int] = {tag: 0 for tag in _IGNORED_CONTAINER_TAGS}

    def _is_ignoring(self) -> bool:
        return any(self._ignored_counts.values())

    def _active_field(self) -> str | None:
        for _, field in reversed(self._element_stack):
            if field is not None:
                return field
        return None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_name = tag.lower()
        attrs_map = {name.lower(): (value or "") for name, value in attrs}

        if self._current is None:
            if tag_name == "article":
                article_id = attrs_map.get("id", "").strip()
                release_key = attrs_map.get("data-release-key", "").strip()
                classified = _classify_article(article_id, release_key)
                if classified is None:
                    return
                surface, key = classified
                if surface not in self._requested_surfaces or not key or key in self._seen_keys:
                    return
                self._current = _ArticleState(key=key, surface=surface, article_id=article_id)
                self._element_stack = []
                self._ignored_counts = {name: 0 for name in _IGNORED_CONTAINER_TAGS}
            return

        if tag_name in _IGNORED_CONTAINER_TAGS:
            self._ignored_counts[tag_name] += 1
            return
        if self._is_ignoring():
            return

        classes = set(attrs_map.get("class", "").split())
        if "rn-version-tag" in classes and tag_name == "a":
            href = attrs_map.get("href", "").strip()
            if href and not self._current.version_href:
                self._current.version_href = href
        if "rn-model-link" in classes and tag_name == "a":
            href = attrs_map.get("href", "").strip()
            if href and not self._current.blog_href:
                self._current.blog_href = href
        if tag_name == "time":
            dt_attr = attrs_map.get("datetime", "").strip()
            if dt_attr and not self._current.date_attr:
                self._current.date_attr = dt_attr

        target_field: str | None = None
        if "rn-version-tag" in classes:
            target_field = "version"
        elif tag_name == "time":
            target_field = "date"
        elif "rn-headline" in classes:
            target_field = "title"
        elif "rn-summary" in classes:
            target_field = "summary"
        elif tag_name == "details":
            target_field = "details"

        if tag_name in _VOID_TAGS:
            if tag_name in ("br", "hr"):
                self._current.append_space(self._active_field())
            return

        if tag_name in _BLOCK_TAGS:
            self._current.append_space(self._active_field())

        self._element_stack.append((tag_name, target_field))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_name = tag.lower()
        if self._current is None or self._is_ignoring():
            return
        if tag_name in ("br", "hr"):
            self._current.append_space(self._active_field())
        elif tag_name == "time":
            attrs_map = {name.lower(): (value or "") for name, value in attrs}
            dt_attr = attrs_map.get("datetime", "").strip()
            if dt_attr and not self._current.date_attr:
                self._current.date_attr = dt_attr

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.lower()
        if self._current is None:
            return

        if tag_name in _IGNORED_CONTAINER_TAGS:
            if self._ignored_counts[tag_name] > 0:
                self._ignored_counts[tag_name] -= 1
            return
        if self._is_ignoring():
            return

        if tag_name == "article":
            entry = self._current.to_entry()
            self._seen_keys.add(self._current.key)
            self.entries.append(entry)
            self._current = None
            self._element_stack.clear()
            return

        if tag_name in _BLOCK_TAGS:
            self._current.append_space(self._active_field())

        for idx in range(len(self._element_stack) - 1, -1, -1):
            if self._element_stack[idx][0] == tag_name:
                del self._element_stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._current is None or self._is_ignoring():
            return
        field = self._active_field()
        if field is not None:
            self._current.buffers[field].append(data)


def parse_changelog_html(
    html: str,
    surfaces: Sequence[str] = SUPPORTED_SURFACES,
) -> list[ReleaseEntry]:
    """Parse changelog HTML and return deduplicated entries for requested surfaces."""
    normalized_surfaces = _normalize_surfaces(surfaces)
    parser = _ChangelogParser(set(normalized_surfaces))
    parser.feed(html)
    parser.close()
    return parser.entries


def _normalize_surfaces(surfaces: Sequence[str]) -> list[str]:
    result: list[str] = []
    for item in surfaces:
        name = item.strip().lower()
        if not name:
            continue
        if name not in SUPPORTED_SURFACES:
            raise ValueError(f"Unsupported surface '{name}'; expected one of {SUPPORTED_SURFACES}")
        if name not in result:
            result.append(name)
    if not result:
        raise ValueError("At least one surface must be selected")
    return result


def run(
    *,
    url: str = DEFAULT_URL,
    surfaces: Sequence[str] = SUPPORTED_SURFACES,
    since: Mapping[str, str] | None = None,
    limit: int = DEFAULT_LIMIT,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    html_file: Path | None = None,
    fetcher: Callable[[str, float, int], str] | None = None,
    now_fn: Callable[[], str] | None = None,
) -> FetchResult:
    """Fetch, parse, deduplicate, and filter changelog entries."""
    validated_url = validate_url(url)
    normalized_surfaces = _normalize_surfaces(surfaces)
    if limit < 1:
        raise ValueError(f"limit must be >= 1: {limit}")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout must be > 0: {timeout}")
    if max_bytes <= 0:
        raise ValueError(f"max_bytes must be > 0: {max_bytes}")

    since_map: dict[str, str] = {}
    if since:
        for raw_surface, raw_cursor in since.items():
            surface_name = raw_surface.strip().lower()
            if surface_name not in SUPPORTED_SURFACES:
                raise ValueError(f"Unsupported surface in cursor map: {raw_surface}")
            cursor_value = raw_cursor.strip()
            if cursor_value:
                since_map[surface_name] = cursor_value

    if html_file is not None:
        with html_file.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise RuntimeError(f"HTML file exceeded maximum allowed size of {max_bytes} bytes")
        html = raw.decode("utf-8", errors="replace")
    else:
        active_fetcher = fetch_html if fetcher is None else fetcher
        html = active_fetcher(validated_url, timeout, max_bytes)

    all_entries = parse_changelog_html(html, surfaces=normalized_surfaces)

    entries_by_surface: dict[str, list[ReleaseEntry]] = {s: [] for s in normalized_surfaces}
    for entry in all_entries:
        entries_by_surface[entry.surface].append(entry)

    latest_cursors: dict[str, str] = {}
    cursor_not_found: list[str] = []
    kept_keys: set[str] = set()

    for surface_name in normalized_surfaces:
        surface_entries = entries_by_surface[surface_name]
        if surface_entries:
            latest_cursors[surface_name] = surface_entries[0].key

        cursor = since_map.get(surface_name)
        if cursor is not None:
            cursor_idx = next(
                (idx for idx, item in enumerate(surface_entries) if item.key == cursor),
                None,
            )
            if cursor_idx is None:
                cursor_not_found.append(surface_name)
                selected = surface_entries[:limit]
            else:
                selected = surface_entries[:cursor_idx]
        else:
            selected = surface_entries[:limit]

        for item in selected:
            kept_keys.add(item.key)

    filtered_entries = [entry for entry in all_entries if entry.key in kept_keys]
    timestamp = _default_now() if now_fn is None else now_fn()

    return FetchResult(
        fetched_at=timestamp,
        source_url=validated_url,
        surfaces=normalized_surfaces,
        latest_cursors=latest_cursors,
        cursor_not_found=cursor_not_found,
        entries=filtered_entries,
    )


def _parse_since_json(raw: str) -> dict[str, str]:
    stripped = raw.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        loaded: object = json.loads(stripped)
    else:
        content = Path(stripped).read_text(encoding="utf-8")
        loaded = json.loads(content)

    if not isinstance(loaded, dict):
        raise ValueError("--since-json must decode to a JSON object mapping surface to cursor")

    result: dict[str, str] = {}
    loaded_dict = cast(dict[object, object], loaded)
    for k, v in loaded_dict.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ValueError("--since-json keys and values must be strings")
        surface_name = k.strip().lower()
        if surface_name not in SUPPORTED_SURFACES:
            raise ValueError(f"Unsupported surface in --since-json: {k}")
        if v.strip():
            result[surface_name] = v.strip()
    return result


def _parse_since_pairs(pairs: Sequence[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"--since must follow SURFACE=KEY format: {pair}")
        raw_surface, raw_key = pair.split("=", maxsplit=1)
        surface_name = raw_surface.strip().lower()
        if surface_name not in SUPPORTED_SURFACES:
            raise ValueError(f"Unsupported surface in --since: {raw_surface}")
        cursor_key = raw_key.strip()
        if not cursor_key:
            raise ValueError(f"Empty cursor key in --since: {pair}")
        result[surface_name] = cursor_key
    return result


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch and extract Antigravity changelog entries into compact JSON.",
    )
    parser.add_argument(
        "--surfaces",
        default=",".join(SUPPORTED_SURFACES),
        help="Comma-separated surfaces to include (default: cli,models,hub).",
    )
    parser.add_argument(
        "--since",
        action="append",
        default=[],
        metavar="SURFACE=KEY",
        help="Repeatable cursor cutoff per surface (e.g. cli=rel-cli-1.5.12).",
    )
    parser.add_argument(
        "--since-json",
        default=None,
        metavar="JSON_OR_PATH",
        help="JSON object literal or path to JSON file mapping surface -> cursor key.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help="Max entries per surface when cursor is missing or not found (default: 10).",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help="Allowlisted changelog URL (default: https://antigravity.google/docs/changelog?tab=cli).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="HTTP timeout in seconds (> 0, default: 15.0).",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_BYTES,
        help="Maximum response size in bytes (> 0, default: 5242880).",
    )
    parser.add_argument(
        "--html-file",
        type=Path,
        default=None,
        help="Optional local HTML file for deterministic offline parsing.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    now_fn: Callable[[], str] | None = None,
) -> int:
    """CLI entrypoint returning 0 on success, 1 on fetch/IO error, 2 on invalid input/URL."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    parser = _build_arg_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2

    try:
        surfaces = [part for part in str(args.surfaces).split(",") if part.strip()]
        since_map: dict[str, str] = {}
        if args.since_json is not None:
            since_map.update(_parse_since_json(str(args.since_json)))
        if args.since:
            since_map.update(_parse_since_pairs(list(args.since)))

        result = run(
            url=str(args.url),
            surfaces=surfaces,
            since=since_map,
            limit=int(args.limit),
            timeout=float(args.timeout),
            max_bytes=int(args.max_bytes),
            html_file=cast(Path | None, args.html_file),
            now_fn=now_fn,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (
        urllib.error.HTTPError,
        urllib.error.URLError,
        TimeoutError,
        OSError,
        RuntimeError,
    ) as exc:
        print(f"FETCH ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
