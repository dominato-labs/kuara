"""Outbound data egress and encoded URL exfiltration guards (stdlib only)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from urllib.parse import urlparse

from _guards_paths import (
    _DRIVE_LETTER_RE,
    _facade_attr,
    _parse_inline_python,
    _Segment,
)
from _guards_secrets import (
    _LOOPBACK_HOSTS,
    _exfil_url_write,
    _has_space_or_control,
    _is_loopback_url,
    _url_host,
    _url_payload_finding,
)
from _guards_shell import (
    _PWSH_COLON_PARAM_RE,
    _PWSH_WEB_CMDS,
    _command_verb,
    _parse_commands,
)
from payload import Event

_NODE_VERB_RE = re.compile(r"^node(?:\.exe)?$")
_NODE_INLINE_FLAG_RE = re.compile(r"^-[cip]*[ep](.*)$")
_NODE_VALUE_FLAGS = frozenset(
    {
        "-r",
        "--require",
        "--import",
        "--loader",
        "--conditions",
        "-C",
        "--env-file",
        "--experimental-loader",
        "--max-old-space-size",
        "--inspect-port",
        "--input-type",
    }
)
_INLINE_PYTHON_HTTP_RE = re.compile(
    r"\b(?:import|from)\s+(?:urllib\.request|http\.client|requests|httpx)\b"
    r"|\bfrom\s+urllib\s+import\s+[^;\n]*\brequest\b"
    r"|\bfrom\s+http\s+import\s+[^;\n]*\bclient\b"
    r"|\b(?:urllib\.request|http\.client|requests|httpx)\s*\.\s*[A-Za-z_]"
    r"|__import__\s*\(\s*[\"'](?:urllib\.request|http\.client|requests|httpx)[\"']\s*\)",
    re.IGNORECASE,
)
_INLINE_NODE_HTTP_RE = re.compile(
    r"\bfetch\s*\("
    r"|\b(?:http|https)\s*\.\s*(?:request|get)\s*\("
    r"|\brequire\s*\(\s*[\"'](?:node:)?(?:http|https)[\"']\s*\)"
    r"|\bfrom\s+[\"'](?:node:)?(?:http|https)[\"']"
    r"|\bimport\s*\(\s*[\"'](?:node:)?(?:http|https)[\"']\s*\)",
    re.IGNORECASE,
)
_NON_HTTP_SCHEME_RE = re.compile(
    r"\b(?:ftp|file|ws|wss|sftp|gopher|ldap)://[^\s\"'<>`)]+", re.IGNORECASE
)
_INLINE_HOST_ARG_RE = re.compile(
    r"\b(?:HTTPS?Connection\s*\(\s*[\"']([^\"']+)[\"']"
    r"|(?:hostname|host)\s*[:=]\s*[\"']([^\"']+)[\"'])",
    re.IGNORECASE,
)
_NETWORK_UPLOAD_CMDS = frozenset({"nc", "ncat", "netcat", "socat", "telnet"})
_PWSH_UPLOAD_PARAMS = ("-infile", "-body", "-form")

# curl short options are case-sensitive (-F form vs -f fail, -T upload vs -t telnet, -d data vs
# -D dump-header), so they are compared exactly; long options are compared case-insensitively.
_CURL_UPLOAD_SHORT_FLAGS = frozenset({"-d", "-F", "-T"})
_CURL_UPLOAD_FLAGS = frozenset(
    {
        "--data",
        "--data-raw",
        "--data-binary",
        "--data-urlencode",
        "--data-ascii",
        "--json",
        "--form",
        "--form-string",
        "--upload-file",
    }
)
_CURL_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CURL_SHORT_VALUE_CHARS = frozenset(
    {
        "X",
        "d",
        "F",
        "T",
        "H",
        "o",
        "u",
        "A",
        "e",
        "b",
        "c",
        "w",
        "m",
        "K",
        "x",
        "D",
        "E",
        "r",
        "t",
        "Y",
        "y",
        "z",
    }
)
_CURL_SHORT_VALUE_FLAGS = frozenset(f"-{ch}" for ch in _CURL_SHORT_VALUE_CHARS)
_CURL_LONG_VALUE_FLAGS = frozenset(
    {
        "--header",
        "--output",
        "--user",
        "--user-agent",
        "--referer",
        "--cookie",
        "--cookie-jar",
        "--write-out",
        "--data",
        "--data-raw",
        "--data-binary",
        "--data-urlencode",
        "--data-ascii",
        "--json",
        "--form",
        "--form-string",
        "--upload-file",
        "--request",
        "--connect-timeout",
        "--max-time",
        "--config",
        "--cacert",
        "--cert",
        "--key",
        "--proxy",
        "--resolve",
        "--connect-to",
        "--interface",
        "--retry",
        "--retry-delay",
        "--max-redirs",
        "--dump-header",
        "--oauth2-bearer",
    }
)
_CURL_VALUE_FLAGS = _CURL_SHORT_VALUE_FLAGS | _CURL_LONG_VALUE_FLAGS
_WGET_UPLOAD_FLAGS = ("--post-file", "--post-data", "--body-file", "--body-data")
_PWSH_WEB_VALUE_PARAMS = (
    "-method",
    "-body",
    "-infile",
    "-outfile",
    "-headers",
    "-contenttype",
    "-timeoutsec",
    "-useragent",
    "-form",
)
_ANY_HTTP_URL_RE = re.compile(r"https?://[^\s\"'<>`]+", re.IGNORECASE)


def _is_remote_rsync_or_scp(arg: str) -> bool:
    if ":" not in arg or _DRIVE_LETTER_RE.match(arg):
        return False
    host, _, rest = arg.partition(":")
    if not host or host.startswith(("/", ".", "\\")):
        return False
    return bool(rest or "@" in host)


def _is_loopback_host(host: str) -> bool:
    cleaned = host.strip().lower()
    if not cleaned:
        return False
    if _has_space_or_control(cleaned) or any(ch in cleaned for ch in ("\\", "/", "@", "?", "#")):
        return False
    if cleaned in _LOOPBACK_HOSTS:
        return True
    try:
        parsed = urlparse(f"http://{cleaned}")
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.path == ""
        and parsed.params == ""
        and parsed.query == ""
        and parsed.fragment == ""
        and "@" not in parsed.netloc
        and parsed.username is None
        and parsed.password is None
        and (parsed.hostname or "").lower() in _LOOPBACK_HOSTS
    )


def _collect_pwsh_targets(args: Sequence[str]) -> list[str]:
    targets: list[str] = []
    idx = 0
    after_dash_dash = False
    while idx < len(args):
        tok = args[idx]
        if not after_dash_dash and tok == "--":
            after_dash_dash = True
            idx += 1
            continue
        if after_dash_dash:
            targets.append(tok)
            idx += 1
            continue
        colon = _PWSH_COLON_PARAM_RE.match(tok)
        if colon is not None:
            name, val = colon.group(1), colon.group(2)
            if _pwsh_param(name, "-uri", prefixes=True):
                targets.append(val)
            idx += 1
            continue
        if _pwsh_param(tok, "-uri", prefixes=True):
            if idx + 1 < len(args):
                targets.append(args[idx + 1])
            idx += 2
            continue
        if any(_pwsh_param(tok, p, prefixes=True) for p in _PWSH_WEB_VALUE_PARAMS):
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        targets.append(tok)
        idx += 1
    return targets


def _parse_curl_short_value_opt(tok: str) -> tuple[str, str] | None:
    """Return `(flag_char, attached_value)` for the active value-taking short option in `tok`."""
    if not tok.startswith("-") or tok.startswith("--") or len(tok) <= 1:
        return None
    for pos, ch in enumerate(tok[1:]):
        if ch in _CURL_SHORT_VALUE_CHARS:
            return ch, tok[1 + pos + 1 :]
    return None


def _is_curl_routing_override_long_opt(opt_low: str) -> bool:
    return opt_low in ("--config", "--connect-to", "--resolve") or opt_low.startswith(
        ("--proxy", "--preproxy", "--socks")
    )


def _collect_curl_targets(args: Sequence[str]) -> list[str]:
    targets: list[str] = []
    idx = 0
    after_dash_dash = False
    while idx < len(args):
        tok = args[idx]
        if not after_dash_dash and tok == "--":
            after_dash_dash = True
            idx += 1
            continue
        if after_dash_dash:
            targets.append(tok)
            idx += 1
            continue
        short_opt = _parse_curl_short_value_opt(tok)
        if short_opt is not None:
            flag_char, attached = short_opt
            if flag_char in ("x", "K"):
                return []
            idx += 1 if attached else 2
            continue
        if tok.startswith("--"):
            opt_name, has_eq, opt_val = tok.partition("=")
            opt_low = opt_name.lower()
            if _is_curl_routing_override_long_opt(opt_low):
                return []
            if opt_low == "--url":
                if has_eq:
                    targets.append(opt_val)
                    idx += 1
                else:
                    if idx + 1 < len(args):
                        targets.append(args[idx + 1])
                    idx += 2
                continue
            if not has_eq and opt_low in _CURL_LONG_VALUE_FLAGS:
                idx += 2
                continue
            idx += 1
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        targets.append(tok)
        idx += 1
    return targets


def _is_loopback_only_target(args: Sequence[str], *, is_pwsh: bool = False) -> bool:
    targets = _collect_pwsh_targets(args) if is_pwsh else _collect_curl_targets(args)
    if not targets:
        return False
    if not all(_is_loopback_url(target) for target in targets):
        return False
    for tok in args:
        for match in _ANY_HTTP_URL_RE.finditer(tok):
            if not _is_loopback_url(match.group(0).rstrip("),;")):
                return False
    return True


def _curl_short_file_upload(short_opt: tuple[str, str], next_arg: str) -> tuple[bool, int]:
    flag_char, attached = short_opt
    if flag_char in ("F", "T"):
        return True, 0
    val = attached if attached else next_arg
    if flag_char == "d" and val.lstrip("\"'").startswith(("@", "=@")):
        return True, 0
    return False, (1 if attached else 2)


def _curl_long_file_upload(tok: str, next_arg: str) -> tuple[bool, int]:
    opt_name, has_eq, opt_val = tok.partition("=")
    opt_low = opt_name.lower()
    if opt_low in ("--form", "--form-string", "--upload-file"):
        return True, 0
    if opt_low in _CURL_UPLOAD_FLAGS:
        val = opt_val if has_eq else next_arg
        cleaned = val.lstrip("\"'")
        if cleaned.startswith(("@", "=@")) or (opt_low == "--data-urlencode" and "@" in cleaned):
            return True, 0
        return False, (1 if has_eq else 2)
    if not has_eq and opt_low in _CURL_LONG_VALUE_FLAGS:
        return False, 2
    return False, 1


def _curl_has_file_upload(args: Sequence[str]) -> bool:
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok == "--":
            break
        next_arg = args[idx + 1] if idx + 1 < len(args) else ""
        short_opt = _parse_curl_short_value_opt(tok)
        if short_opt is not None:
            is_upload, step = _curl_short_file_upload(short_opt, next_arg)
            if is_upload:
                return True
            idx += step
            continue
        if tok.startswith("--"):
            is_upload, step = _curl_long_file_upload(tok, next_arg)
            if is_upload:
                return True
            idx += step
            continue
        idx += 1
    return False


def _wget_upload(seg: _Segment, args: Sequence[str]) -> str | None:
    if seg.piped_in:
        return "`wget` upload/POST options are blocked; save or inspect a local file instead."
    for i, tok in enumerate(args):
        low = tok.lower()
        if low in _WGET_UPLOAD_FLAGS or any(low.startswith(f"{f}=") for f in _WGET_UPLOAD_FLAGS):
            return "`wget` upload/POST options are blocked; save or inspect a local file instead."
        method = ""
        if low == "--method" and i + 1 < len(args):
            method = args[i + 1]
        elif low.startswith("--method="):
            method = tok.split("=", 1)[1]
        if method.strip("\"'").upper() in _CURL_WRITE_METHODS:
            return "`wget` upload/POST options are blocked; save or inspect a local file instead."
    return None


def _is_node_verb(verb: str) -> bool:
    return bool(_NODE_VERB_RE.fullmatch(verb))


def _parse_inline_node(verb: str, args: Sequence[str]) -> tuple[bool, str, tuple[str, ...]] | None:
    """Return `(has_code, code, extra_args)` for `node [-flags] -e/--eval/-p/--print ...`."""
    if not _is_node_verb(verb):
        return None
    idx = 0
    while idx < len(args):
        tok = args[idx]
        low = tok.lower()
        if tok in ("--", "-") or not tok.startswith("-"):
            return None
        if low in ("--eval", "--print"):
            if idx + 1 < len(args):
                return True, args[idx + 1], tuple(args[idx + 2 :])
            return False, "", ()
        if low.startswith(("--eval=", "--print=")):
            return True, tok.split("=", 1)[1], tuple(args[idx + 1 :])
        if tok.startswith("--") and "=" in tok:
            idx += 1
            continue
        inline_match = _NODE_INLINE_FLAG_RE.fullmatch(tok)
        if inline_match is not None:
            attached = inline_match.group(1)
            if attached:
                return True, attached, tuple(args[idx + 1 :])
            if idx + 1 < len(args):
                return True, args[idx + 1], tuple(args[idx + 2 :])
            return False, "", ()
        if tok in _NODE_VALUE_FLAGS or low in _NODE_VALUE_FLAGS:
            idx += 2
            continue
        idx += 1
    return None


def _inline_targets_all_loopback(combined: str) -> bool:
    if _NON_HTTP_SCHEME_RE.search(combined):
        return False
    urls = [m.group(0).rstrip("),;'\"") for m in _ANY_HTTP_URL_RE.finditer(combined)]
    if not urls or not all(_is_loopback_url(url) for url in urls):
        return False
    for match in _INLINE_HOST_ARG_RE.finditer(combined):
        host = match.group(1) or match.group(2) or ""
        if not _is_loopback_host(host):
            return False
    return True


def _inline_http_egress(verb: str, args: Sequence[str]) -> str | None:
    py_parsed = _parse_inline_python(verb, args)
    if py_parsed is not None:
        has_code, code, extra_args = py_parsed
        if has_code and _INLINE_PYTHON_HTTP_RE.search(code):
            combined = f"{code} {' '.join(extra_args)}"
            if not _inline_targets_all_loopback(combined):
                return (
                    f"inline `{verb}` HTTP client targeting non-loopback or dynamic destination "
                    "is blocked; use local files or loopback endpoints."
                )
        return None
    node_parsed = _parse_inline_node(verb, args)
    if node_parsed is not None:
        has_code, code, extra_args = node_parsed
        if has_code and _INLINE_NODE_HTTP_RE.search(code):
            combined = f"{code} {' '.join(extra_args)}"
            if not _inline_targets_all_loopback(combined):
                return (
                    f"inline `{verb}` HTTP client targeting non-loopback or dynamic destination "
                    "is blocked; use local files or loopback endpoints."
                )
    return None


def _curl_write_method(args: Sequence[str]) -> str | None:
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok == "--":
            break
        method = ""
        short_opt = _parse_curl_short_value_opt(tok)
        if short_opt is not None:
            flag_char, attached = short_opt
            if flag_char == "X":
                method = attached if attached else (args[idx + 1] if idx + 1 < len(args) else "")
            idx += 1 if attached else 2
        elif tok.startswith("--"):
            opt_name, has_eq, opt_val = tok.partition("=")
            opt_low = opt_name.lower()
            if opt_low == "--request":
                method = opt_val if has_eq else (args[idx + 1] if idx + 1 < len(args) else "")
                idx += 1 if has_eq else 2
            elif not has_eq and opt_low in _CURL_LONG_VALUE_FLAGS:
                idx += 2
            else:
                idx += 1
        else:
            idx += 1
        if method.strip("\"'").upper() in _CURL_WRITE_METHODS:
            return method.strip("\"'")
    return None


def _curl_has_upload_flag(args: Sequence[str]) -> bool:
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok == "--":
            break
        short_opt = _parse_curl_short_value_opt(tok)
        if short_opt is not None:
            flag_char, attached = short_opt
            if f"-{flag_char}" in _CURL_UPLOAD_SHORT_FLAGS:
                return True
            idx += 1 if attached else 2
            continue
        if tok.startswith("--"):
            opt_name, has_eq, _ = tok.partition("=")
            opt_low = opt_name.lower()
            if opt_low in _CURL_UPLOAD_FLAGS:
                return True
            if not has_eq and opt_low in _CURL_LONG_VALUE_FLAGS:
                idx += 2
                continue
        idx += 1
    return False


def _curl_upload(seg: _Segment, args: tuple[str, ...]) -> str | None:
    if seg.piped_in:
        return "piping content into `curl` can exfiltrate data; write to a local file instead."
    if _curl_has_file_upload(args):
        return "`curl` upload flags are blocked; inspect or save to a local file instead."
    if _is_loopback_only_target(args):
        return None
    if _curl_has_upload_flag(args):
        return "`curl` upload flags are blocked; inspect or save to a local file instead."
    method = _curl_write_method(args)
    if method:
        return f"`curl -X {method}` outbound write is blocked; use local files instead."
    return None


def _pwsh_param(tok: str, full: str, *, prefixes: bool) -> bool:
    """`tok` names the PowerShell parameter `full`; cmdlets also accept unique prefixes."""
    lowered = tok.lower()
    if lowered == full:
        return True
    return prefixes and len(lowered) >= 2 and full.startswith(lowered)


def _pwsh_web_upload(verb: str, args: tuple[str, ...], *, piped_in: bool = False) -> str | None:
    # Real cmdlets accept `-Meth`/`-Bo`; the `curl`/`wget` names may be the native tools,
    # whose short flags (`-b` cookie, `-i` include) must not be read as PowerShell prefixes.
    prefixes = verb in _PWSH_WEB_CMDS
    lowered = [t.lower() for t in args]
    has_file_upload = any(
        _pwsh_param(tok, name, prefixes=prefixes)
        for tok in lowered
        for name in ("-infile", "-form")
    )
    if not piped_in and _is_loopback_only_target(args, is_pwsh=True) and not has_file_upload:
        return None
    for tok in lowered:
        if any(_pwsh_param(tok, name, prefixes=prefixes) for name in _PWSH_UPLOAD_PARAMS):
            return (
                f"`{verb}` upload parameters (`-InFile`/`-Body`/`-Form`) are blocked; write a "
                "local file instead."
            )
    for i, tok in enumerate(lowered):
        is_method = _pwsh_param(tok, "-method", prefixes=prefixes)
        method = lowered[i + 1].strip("\"'") if is_method and i + 1 < len(lowered) else ""
        if method in ("post", "put", "patch", "delete"):
            return f"`{verb} -Method {method}` is blocked; write a local file instead."
    return None


def _check_segment_egress(seg: _Segment) -> str | None:
    verb, args = _command_verb(seg.tokens)
    if not verb:
        return None
    if verb in _NETWORK_UPLOAD_CMDS:
        return (
            f"`{verb}` opens raw network channels; verify data handling or save to a local "
            "file instead."
        )
    if verb in ("curl", "curl.exe"):
        reason = _curl_upload(seg, args)
        if reason:
            return reason
    if verb in ("wget", "wget.exe"):
        reason = _wget_upload(seg, args)
        if reason:
            return reason
    # In Windows PowerShell `curl` and `wget` are aliases of Invoke-WebRequest.
    if verb in _PWSH_WEB_CMDS or verb in ("curl", "wget"):
        reason = _pwsh_web_upload(verb, args, piped_in=seg.piped_in)
        if reason:
            return reason
    if verb in ("scp", "rsync"):
        positional = [t for t in args if not t.startswith("-")]
        if len(positional) >= 2 and _is_remote_rsync_or_scp(positional[-1]):
            return (
                f"`{verb}` upload to remote target `{positional[-1]}` is blocked; keep "
                "artifacts in a local file."
            )
    return _inline_http_egress(verb, args)


def data_egress(event: Event) -> str | None:
    """Guard 5: block outbound file uploads, piped network sends, and raw sockets."""
    if event.kind != "shell" or not event.command:
        return None
    parse_fn = _facade_attr("_parse_commands", _parse_commands)
    for seg in parse_fn(event.command):
        reason = _check_segment_egress(seg)
        if reason:
            return reason
    return None


def exfil_url(event: Event) -> str | None:
    """Guard 6: block remote markdown/HTML resource embeds or curl calls carrying encoded blobs."""
    if event.kind == "write" and event.content:
        return _exfil_url_write(event.content)
    if event.kind == "shell" and event.command:
        for match in _ANY_HTTP_URL_RE.finditer(event.command):
            reason = _url_payload_finding(match.group(0))
            if reason:
                return reason
    return None


__all__ = [
    "_is_loopback_only_target",
    "_url_host",
    "_url_payload_finding",
    "data_egress",
    "exfil_url",
]
