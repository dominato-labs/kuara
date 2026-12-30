"""Shared stdlib-only shell command splitting, tokenization, and wrapper unwrapping."""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_REDIR_TOKEN_RE = re.compile(r"^(?:&|\d+|\*)?(>>|>\||<>|<<<|>|<)(.*)$")
_FD_DUP_RE = re.compile(r"^&(?:\d+|-)$")
_PWSH_COLON_PARAM_RE = re.compile(r"^(-[A-Za-z][A-Za-z0-9]*):(.+)$")
_TIMEOUT_DURATION_RE = re.compile(r"^\d+(?:\.\d+)?[smhdSMHD]?$")

_PS_DOTTED_INTERP_RE = re.compile(r"^\$[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
_PS_SIMPLE_INTERP_RE = re.compile(r"^\$[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")

_RUNNER_SHELLS = frozenset({"sh", "bash", "bash.exe", "zsh", "dash", "ksh"})
_RUNNER_PWSH = frozenset({"pwsh", "pwsh.exe", "powershell", "powershell.exe"})
_RUNNER_CMD = frozenset({"cmd", "cmd.exe"})
_EVAL_VERBS = frozenset({"eval", "iex", "invoke-expression"})
_START_PROCESS_VERBS = frozenset({"start-process", "saps", "start"})
_WRAPPER_PREFIXES = frozenset(
    {"timeout", "sudo", "env", "xargs", "nohup", "nice", "command", "builtin", "time"}
)
_UNWRAP_ALL_PREFIXES = _WRAPPER_PREFIXES | frozenset({"exec"})

_POSIX_INLINE_KEYWORDS = frozenset({"if", "elif", "then", "else", "do", "while", "until", "!"})
_PWSH_BLOCK_KEYWORDS = frozenset(
    {"if", "elseif", "else", "while", "for", "foreach", "switch", "try", "catch", "finally", "do"}
)
_CONDITIONAL_KEYWORDS = (_POSIX_INLINE_KEYWORDS | _PWSH_BLOCK_KEYWORDS) - {"!", "try", "finally"}
_SHELL_FLOW_KEYWORDS = frozenset({"if", "elif", "then", "else", "do", "while", "until"})

_START_PROCESS_VALUE_FLAGS = frozenset(
    {
        "-workingdirectory",
        "-verb",
        "-windowstyle",
        "-redirectstandardoutput",
        "-redirectstandarderror",
        "-redirectstandardinput",
        "-credential",
    }
)
_START_PROCESS_SWITCH_FLAGS = frozenset(
    {
        "-wait",
        "-nonewwindow",
        "-passthru",
        "-usenewenvironment",
        "-loaduserprofile",
        "-whatif",
        "-confirm",
    }
)
_PWSH_VALUE_EXACT = frozenset({"-ep", "-w", "-wd", "-of", "-if"})
_PWSH_VALUE_PREFIXES: tuple[tuple[int, str], ...] = (
    (3, "-executionpolicy"),
    (3, "-windowstyle"),
    (3, "-workingdirectory"),
    (3, "-outputformat"),
    (3, "-inputformat"),
    (5, "-configurationname"),
    (2, "-version"),
    (3, "-custompipename"),
    (3, "-settingsfile"),
)

_WRAPPER_VALUE_OPTS: dict[str, frozenset[str]] = {
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "time": frozenset({"-f", "--format", "-o", "--output"}),
    "sudo": frozenset(
        {
            "-u",
            "--user",
            "-g",
            "--group",
            "-h",
            "--host",
            "-p",
            "--prompt",
            "-r",
            "--role",
            "-t",
            "--type",
            "-U",
            "--other-user",
            "-C",
            "--close-from",
            "-T",
            "--command-timeout",
        }
    ),
    "env": frozenset({"-u", "--unset", "-C", "--chdir", "--argv0"}),
    "xargs": frozenset(
        {
            "-n",
            "--max-args",
            "-P",
            "--max-procs",
            "-L",
            "--max-lines",
            "-I",
            "--replace",
            "-d",
            "--delimiter",
            "-E",
            "--eof",
            "-a",
            "--arg-file",
            "-s",
            "--max-chars",
        }
    ),
    "nice": frozenset({"-n", "--adjustment"}),
    "exec": frozenset({"-a"}),
}


@dataclass(frozen=True, slots=True)
class Segment:
    """One top-level command segment produced by `split_top_level`."""

    text: str
    piped_in: bool
    conditional: bool = False
    piped_out: bool = False
    background: bool = False


def _effective_posix_mode(windows_syntax: bool, posix_mode: bool | None) -> bool:
    if posix_mode is not None:
        return posix_mode
    return os.name != "nt" and not windows_syntax


def strip_outer_quotes(token: str) -> str:
    """Strip one matching pair of outer single or double quotes if present."""
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token


def _has_short_flag(token: str, letter: str) -> bool:
    return token.startswith("-") and not token.startswith("--") and letter in token[1:]


def split_top_level(
    cmd: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
    respect_subshells: bool = True,
    strip_comments: bool = False,
) -> list[Segment]:
    """Split a shell command string on `;`, `&&`, `||`, `|`, `&`, and newlines."""
    use_posix = _effective_posix_mode(windows_syntax, posix_mode)
    segments: list[Segment] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    in_backtick = False
    subst_depth = 0
    prev_piped = False
    prev_conditional = False
    i = 0
    length = len(cmd)

    def _flush(
        piped_out: bool, *, next_conditional: bool = False, background: bool = False
    ) -> None:
        nonlocal prev_piped, prev_conditional
        text = "".join(buf).strip()
        buf.clear()
        if text:
            segments.append(
                Segment(
                    text=text,
                    piped_in=prev_piped,
                    conditional=prev_conditional,
                    piped_out=piped_out,
                    background=background,
                )
            )
        prev_piped = piped_out
        prev_conditional = next_conditional

    while i < length:
        ch = cmd[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single and (use_posix or (in_double and strip_comments)):
            buf.append(ch)
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double and (not respect_subshells or not in_backtick):
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single and (not respect_subshells or not in_backtick):
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue
        if respect_subshells and not in_single:
            if ch == "`":
                in_backtick = not in_backtick
                buf.append(ch)
                i += 1
                continue
            if not in_backtick:
                if ch == "$" and i + 1 < length and cmd[i + 1] == "(":
                    subst_depth += 1
                    buf.append("$(")
                    i += 2
                    continue
                if subst_depth > 0:
                    if ch == "(":
                        subst_depth += 1
                    elif ch == ")":
                        subst_depth -= 1
                    buf.append(ch)
                    i += 1
                    continue
        if not in_single and not in_double and not in_backtick and subst_depth == 0:
            if (
                strip_comments
                and ch == "#"
                and (not buf or buf[-1] in (" ", "\t", ";", "&", "|", "(", "{", "\n"))
            ):
                nl = cmd.find("\n", i)
                if nl == -1:
                    break
                _flush(False, next_conditional=False)
                i = nl + 1
                continue
            if ch in ("\n", ";"):
                _flush(False, next_conditional=False)
                i += 1
                continue
            if cmd.startswith(("&&", "||"), i):
                _flush(False, next_conditional=True)
                i += 2
                continue
            if ch == "|":
                if buf and buf[-1] == ">":
                    buf.append(ch)
                else:
                    _flush(True, next_conditional=False)
                i += 1
                continue
            if ch == "&":
                if (buf and buf[-1] in "<>") or cmd.startswith(">", i + 1):
                    buf.append(ch)
                    i += 1
                    continue
                _flush(False, next_conditional=False, background=True)
                i += 1
                continue
        buf.append(ch)
        i += 1

    _flush(False)
    return segments


def tokenize_with_raw(
    segment: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
) -> tuple[list[str], list[str]]:
    """Return `(clean_tokens, raw_tokens)`, surviving unbalanced quotes safely."""
    use_posix = _effective_posix_mode(windows_syntax, posix_mode)
    raw: list[str] = []
    clean: list[str] = []
    current_raw: list[str] = []
    current_clean: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    has_token = False

    def _finish() -> None:
        nonlocal has_token
        if has_token or current_raw:
            raw.append("".join(current_raw))
            clean.append("".join(current_clean))
            current_raw.clear()
            current_clean.clear()
            has_token = False

    for ch in segment:
        if escaped:
            current_raw.append(ch)
            current_clean.append(ch)
            escaped = False
            has_token = True
            continue
        if ch == "\\" and not in_single and use_posix:
            current_raw.append(ch)
            escaped = True
            has_token = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            current_raw.append(ch)
            has_token = True
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            current_raw.append(ch)
            has_token = True
            continue
        if ch.isspace() and not in_single and not in_double:
            _finish()
            continue
        if (
            ch in (">", "<")
            and not in_single
            and not in_double
            and current_raw
            and not re.fullmatch(r"(?:\d+|\*|&|>|<)+", "".join(current_raw))
        ):
            _finish()
        current_raw.append(ch)
        current_clean.append(ch)
        has_token = True

    _finish()
    if use_posix:
        try:
            lexer = shlex.shlex(segment, posix=True, punctuation_chars=False)
            lexer.whitespace_split = True
            lexer.commenters = ""
            parsed = list(lexer)
            if len(parsed) == len(raw):
                return parsed, raw
        except ValueError:
            pass
    return clean, raw


def tokenize(
    text: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
) -> list[str]:
    """Tokenize a shell segment into clean argument strings without raising on odd quotes."""
    clean, _raw = tokenize_with_raw(text, windows_syntax=windows_syntax, posix_mode=posix_mode)
    return clean


def tokenize_words(text: str) -> list[tuple[str, bool]]:
    """Tokenize a shell segment into `(word, was_quoted)` without crashing on odd quotes."""
    words: list[tuple[str, bool]] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i] in (" ", "\t", "\r", "\n"):
            i += 1
        if i >= n:
            break
        buf: list[str] = []
        was_quoted = False
        while i < n and text[i] not in (" ", "\t", "\r", "\n"):
            ch = text[i]
            if ch == "'":
                was_quoted = True
                i += 1
                while i < n and text[i] != "'":
                    buf.append(text[i])
                    i += 1
                if i < n and text[i] == "'":
                    i += 1
            elif ch == '"':
                was_quoted = True
                i += 1
                while i < n and text[i] != '"':
                    if text[i] == "\\" and i + 1 < n and text[i + 1] in ('"', "\\", "$", "`"):
                        buf.append(text[i + 1])
                        i += 2
                    else:
                        buf.append(text[i])
                        i += 1
                if i < n and text[i] == '"':
                    i += 1
            elif ch == "\\" and i + 1 < n:
                buf.append(text[i + 1])
                i += 2
            else:
                buf.append(ch)
                i += 1
        words.append(("".join(buf), was_quoted))
    return words


def has_unbalanced_quotes(
    text: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
) -> bool:
    """Return True when single or double quotes remain unclosed at end of `text`."""
    use_posix = _effective_posix_mode(windows_syntax, posix_mode)
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and not in_single and use_posix:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
    return in_single or in_double or escaped


def extract_redirections(tokens: Sequence[str]) -> tuple[list[str], list[str]]:
    """Separate redirection targets (`<file`, `3> file`, `*> file`, `&> file`) from args."""
    args: list[str] = []
    redirs: list[str] = []
    expect_target = False
    for tok in tokens:
        if expect_target:
            if not _FD_DUP_RE.match(tok):
                redirs.append(tok)
            expect_target = False
            continue
        match = _REDIR_TOKEN_RE.match(tok)
        if match:
            target = match.group(2)
            if not target:
                expect_target = True
            elif not _FD_DUP_RE.match(target):
                redirs.append(target)
            continue
        args.append(tok)
    return args, redirs


def _scan_matching_delim(
    text: str, start: int, open_ch: str, close_ch: str, *, respect_quotes: bool
) -> tuple[int, bool]:
    """Return `(end_index, closed)` for delimiter starting after `open_ch`."""
    depth = 1
    quote: str | None = None
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if respect_quotes:
            if quote == "'":
                if ch == "'":
                    quote = None
                i += 1
                continue
            if quote == '"':
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == '"':
                    quote = None
                i += 1
                continue
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch in ("'", '"'):
                quote = ch
                i += 1
                continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i, True
        i += 1
    return n, False


def _is_skipped_ps_interp(inner: str, mode: str) -> bool:
    if mode == "dotted":
        return bool(_PS_DOTTED_INTERP_RE.fullmatch(inner))
    if mode == "all":
        return bool(_PS_SIMPLE_INTERP_RE.fullmatch(inner.strip()))
    return False


def extract_subshells_with_mask(
    text: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
    include_groupings: bool = False,
    skip_ps_interp: str = "dotted",
    skip_arithmetic: bool = True,
    unescape_backticks: bool = False,
    strip_inner: bool = False,
) -> tuple[list[str], str]:
    """Extract `$(...)` and backticks outside single quotes and return `(subs, masked_text)`."""
    use_posix = _effective_posix_mode(windows_syntax, posix_mode)
    found: list[str] = []
    masked: list[str] = []
    in_single = False
    in_double = False
    i = 0
    length = len(text)

    while i < length:
        ch = text[i]
        if ch == "\\" and not in_single and (use_posix or unescape_backticks):
            if i + 1 < length:
                masked.append(ch)
                masked.append(text[i + 1])
                i += 2
                continue
            masked.append(ch)
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            masked.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            masked.append(ch)
            i += 1
            continue
        if not in_single:
            if ch == "`":
                j = i + 1
                inner_buf: list[str] = []
                closed = False
                while j < length:
                    if (
                        unescape_backticks
                        and text[j] == "\\"
                        and j + 1 < length
                        and text[j + 1] in ("`", "\\", "$")
                    ):
                        inner_buf.append(text[j + 1])
                        j += 2
                        continue
                    if text[j] == "`":
                        closed = True
                        break
                    inner_buf.append(text[j])
                    j += 1
                if closed or include_groupings:
                    raw_inner = "".join(inner_buf)
                    inner = raw_inner.strip() if strip_inner else raw_inner
                    if inner or not strip_inner:
                        found.append(inner)
                    masked.append("_SUB_")
                    i = j + 1 if closed else length
                    continue
            if text.startswith("$(", i):
                if skip_arithmetic and i + 2 < length and text[i + 2] == "(":
                    masked.append("$((")
                    i += 3
                    continue
                end, closed = _scan_matching_delim(
                    text,
                    i + 2,
                    "(",
                    ")",
                    respect_quotes=unescape_backticks or include_groupings,
                )
                if closed or include_groupings or unescape_backticks:
                    raw_inner = text[i + 2 : end]
                    inner = raw_inner.strip() if strip_inner else raw_inner
                    if (inner or not strip_inner) and not _is_skipped_ps_interp(
                        inner, skip_ps_interp
                    ):
                        found.append(inner)
                    masked.append("_SUB_")
                    i = end + 1 if closed else length
                    continue
            if include_groupings and not in_double:
                if ch == "(":
                    end, closed = _scan_matching_delim(text, i + 1, "(", ")", respect_quotes=True)
                    found.append(text[i + 1 : end])
                    masked.append("_SUB_")
                    i = end + 1 if closed else length
                    continue
                if ch == "{" and not (i > 0 and text[i - 1] == "$"):
                    end, closed = _scan_matching_delim(text, i + 1, "{", "}", respect_quotes=True)
                    found.append(text[i + 1 : end])
                    masked.append("_SUB_")
                    i = end + 1 if closed else length
                    continue
        masked.append(ch)
        i += 1
    return found, "".join(masked)


def extract_subshells(
    text: str,
    *,
    windows_syntax: bool = False,
    posix_mode: bool | None = None,
    include_groupings: bool = False,
    skip_ps_interp: str = "dotted",
) -> list[str]:
    """Extract commands embedded in `$(...)` or backticks outside single quotes."""
    subs, _masked = extract_subshells_with_mask(
        text,
        windows_syntax=windows_syntax,
        posix_mode=posix_mode,
        include_groupings=include_groupings,
        skip_ps_interp=skip_ps_interp,
    )
    return subs


def split_param_values(tokens: Sequence[str]) -> list[str]:
    """Split PowerShell `-Param:Value` into `-Param`, `Value`."""
    result: list[str] = []
    for tok in tokens:
        match = _PWSH_COLON_PARAM_RE.match(tok)
        if match:
            result.extend((match.group(1), match.group(2)))
        else:
            result.append(tok)
    return result


def ungroup_tokens(tokens: Sequence[str]) -> tuple[str, ...]:
    """Drop scriptblock/grouping delimiters around a command segment."""
    toks = list(tokens)
    if len(toks) >= 2 and toks[0] == "." and toks[1][:1] in ("{", "("):
        toks.pop(0)
    if toks and toks[0][:1] in ("{", "("):
        first = toks[0][1:]
        toks[0:1] = [first] if first else []
        if toks and toks[-1][-1:] in ("}", ")"):
            last = toks[-1][:-1]
            toks[-1:] = [last] if last else []
    if toks and "(" in toks[0]:
        verb, _, rest = toks[0].partition("(")
        if verb.lower() in _EVAL_VERBS:
            toks[0:1] = [verb, "(" + rest]
    return tuple(toks)


def _unescape_posix_split_arg(raw_val: str, *, posix_mode: bool) -> str:
    stripped = strip_outer_quotes(raw_val)
    if stripped != raw_val:
        return stripped
    return raw_val.replace("\\ ", " ") if posix_mode else raw_val


def _wrapper_opt_step(tok: str, value_opts: frozenset[str]) -> int:
    if tok in value_opts:
        return 2
    if tok.startswith("-") and not tok.startswith("--") and len(tok) > 2:
        short_vals = {opt[1] for opt in value_opts if len(opt) == 2 and opt.startswith("-")}
        for idx, ch in enumerate(tok[1:]):
            if ch in short_vals:
                return 2 if idx == len(tok) - 2 else 1
    return 1


def _unwrap_env_split_string(raw_tok: str, tail: Sequence[str], *, posix_mode: bool) -> str | None:
    tok = strip_outer_quotes(raw_tok)
    extracted: str | None = None
    rest_tail: Sequence[str] = tail
    if tok.startswith("--split-string="):
        extracted = _unescape_posix_split_arg(tok.partition("=")[2], posix_mode=posix_mode)
    elif tok == "--split-string":
        if not tail:
            return None
        extracted = _unescape_posix_split_arg(tail[0], posix_mode=posix_mode)
        rest_tail = tail[1:]
    elif tok.startswith("-") and not tok.startswith("--") and "S" in tok[1:]:
        before_s, _, rest_flag = tok[1:].partition("S")
        if set(before_s) <= {"i", "0", "v"}:
            if rest_flag.startswith("="):
                extracted = _unescape_posix_split_arg(rest_flag[1:], posix_mode=posix_mode)
            elif rest_flag:
                extracted = _unescape_posix_split_arg(rest_flag, posix_mode=posix_mode)
            elif tail:
                extracted = _unescape_posix_split_arg(tail[0], posix_mode=posix_mode)
                rest_tail = tail[1:]
            else:
                return None
    if extracted is None:
        return None
    tail_parts = [_unescape_posix_split_arg(p, posix_mode=posix_mode) for p in rest_tail]
    raw_inner = " ".join(part for part in (extracted, *tail_parts) if part)
    if not raw_inner:
        return None
    inner_clean, inner_raw = tokenize_with_raw(raw_inner, windows_syntax=True)
    start, _ = _scan_env_args(inner_clean, allow_split_string=False, posix_mode=posix_mode)
    return " ".join(inner_raw[start:]) or None


def _scan_env_args(
    tokens: Sequence[str], *, allow_split_string: bool, posix_mode: bool
) -> tuple[int, str | None]:
    value_opts = _WRAPPER_VALUE_OPTS["env"]
    pos = 0
    while pos < len(tokens):
        raw_tok = tokens[pos]
        tok = raw_tok.strip("\"'")
        if tok == "--":
            return pos + 1, None
        if allow_split_string:
            split_inner = _unwrap_env_split_string(
                raw_tok, tokens[pos + 1 :], posix_mode=posix_mode
            )
            if split_inner is not None:
                return pos, split_inner
        if tok.startswith("-"):
            pos += _wrapper_opt_step(tok, value_opts)
            continue
        if _ENV_ASSIGN_RE.match(tok):
            pos += 1
            continue
        break
    return pos, None


def raw_tail_args(raw_tokens: Sequence[str], *, split_params: bool = True) -> list[str]:
    """Return raw post-verb tokens without redirections, leading env assigns, or grouping."""
    prep = split_param_values(raw_tokens) if split_params else raw_tokens
    raw_args, _ = extract_redirections(ungroup_tokens(prep))
    raw_idx = 0
    while raw_idx < len(raw_args) and _ENV_ASSIGN_RE.match(raw_args[raw_idx]):
        raw_idx += 1
    return list(raw_args[raw_idx + 1 :])


def _is_pwsh_value_flag(tok: str) -> bool:
    return tok in _PWSH_VALUE_EXACT or any(
        len(tok) >= min_len and full.startswith(tok) for min_len, full in _PWSH_VALUE_PREFIXES
    )


def _is_encoded_flag(tok: str) -> bool:
    lowered = tok.lower()
    return lowered == "-ec" or (len(lowered) >= 2 and "-encodedcommand".startswith(lowered))


def pwsh_scan(rest: Sequence[str]) -> tuple[str | None, bool]:
    """Return `(inner_command, uses_encoded_command)` while respecting outer host flags only."""
    pos = 0
    while pos < len(rest):
        tok = rest[pos].lower()
        if tok == "-c" or (len(tok) >= 3 and "-command".startswith(tok)):
            return (" ".join(rest[pos + 1 :]) or None), False
        if tok == "-f" or (len(tok) >= 2 and "-file".startswith(tok)):
            return None, False
        if _is_pwsh_value_flag(tok):
            pos += 2
            continue
        if _is_encoded_flag(tok):
            return None, True
        if tok == "--":
            pos += 1
            return (" ".join(rest[pos:]) or None), False
        if tok.startswith("-"):
            pos += 1
            continue
        return (" ".join(rest[pos:]) or None), False
    return None, False


def _quote_cmd_arg(arg: str) -> str:
    lowered = arg.lower()
    if (
        not arg
        or not any(ch.isspace() for ch in arg)
        or arg.startswith("-")
        or lowered.startswith(("/c ", "/k "))
    ):
        return arg
    if "'" not in arg:
        return f"'{arg}'"
    if '"' not in arg:
        return f'"{arg}"'
    escaped = arg.replace("'", "'\"'\"'")
    return f"'{escaped}'"


def _split_win_arg(raw_tok: str, *, split_commas: bool) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    saw_quote = False
    i = 0
    length = len(raw_tok)
    while i < length:
        ch = raw_tok[i]
        if quote is None:
            if ch in ("'", '"'):
                quote = ch
                saw_quote = True
            elif split_commas and ch == ",":
                part = "".join(buf)
                if part:
                    items.append(part)
                buf.clear()
            else:
                buf.append(ch)
        elif ch == quote:
            if i + 1 < length and raw_tok[i + 1] == quote:
                buf.append(ch)
                i += 2
                continue
            quote = None
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf)
    if split_commas:
        if tail:
            items.append(tail)
    elif tail or saw_quote:
        items.append(tail)
    return items


def _strip_paren_array_tok(tok: str, depth: int) -> tuple[str, int]:
    buf: list[str] = []
    quote: str | None = None
    for ch in tok:
        if quote is not None:
            if ch == quote:
                quote = None
            buf.append(ch)
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
            buf.append(ch)
        else:
            buf.append(ch)
    return "".join(buf), depth


def _consume_start_process_arg_list(rest: Sequence[str], start: int) -> tuple[list[str], int]:
    if start >= len(rest):
        return [], start
    first = rest[start]
    if first.startswith(("@(", "(")):
        items: list[str] = []
        depth = 1
        pos = start
        pending = first[2:] if first.startswith("@(") else first[1:]
        while pos < len(rest) and depth > 0:
            tok = pending if pos == start else rest[pos]
            cleaned, depth = _strip_paren_array_tok(tok, depth)
            if cleaned:
                items.extend(_split_win_arg(cleaned, split_commas=True))
            pos += 1
        return items, pos
    items = []
    pos = start
    while pos < len(rest):
        raw_item = rest[pos]
        items.extend(_split_win_arg(raw_item, split_commas=True))
        pos += 1
        if not raw_item.endswith(",") and not (pos < len(rest) and rest[pos].startswith(",")):
            break
    return items, pos


def _start_process_command(rest: Sequence[str]) -> str | None:
    file_path = ""
    arg_items: list[str] = []
    positional: list[str] = []
    pos = 0
    while pos < len(rest):
        tok = rest[pos]
        colon_match = _PWSH_COLON_PARAM_RE.match(tok)
        if colon_match:
            param, inline_val = colon_match.groups()
            param_lower = param.lower()
            if param_lower in ("-filepath", "-file", "-path"):
                val_parts = _split_win_arg(inline_val, split_commas=False)
                file_path = val_parts[0] if val_parts else ""
                pos += 1
                continue
            if param_lower in ("-argumentlist", "-args", "-arguments", "-arg"):
                parsed_args, rel_pos = _consume_start_process_arg_list(
                    [inline_val, *rest[pos + 1 :]], 0
                )
                arg_items.extend(parsed_args)
                pos += rel_pos
                continue
            pos += 1
            continue
        tok_parts = _split_win_arg(tok, split_commas=False)
        tok_clean = tok_parts[0] if tok_parts else ""
        lowered = tok_clean.lower()
        val_parts = _split_win_arg(rest[pos + 1], split_commas=False) if pos + 1 < len(rest) else []
        value = val_parts[0] if val_parts else ""
        if lowered in ("-filepath", "-file", "-path"):
            file_path, pos = value, pos + 2
        elif lowered in ("-argumentlist", "-args", "-arguments", "-arg"):
            parsed_args, pos = _consume_start_process_arg_list(rest, pos + 1)
            arg_items.extend(parsed_args)
        elif lowered in _START_PROCESS_VALUE_FLAGS:
            pos += 2
        elif lowered in _START_PROCESS_SWITCH_FLAGS or (
            lowered.startswith("-") and not file_path and not positional
        ):
            pos += 1
        elif file_path or positional:
            parsed_args, pos = _consume_start_process_arg_list(rest, pos)
            positional.extend(parsed_args)
        else:
            positional.append(tok_clean)
            pos += 1
    if not file_path:
        file_path = positional[0] if positional else ""
        extra_positional = positional[1:]
    else:
        extra_positional = positional
    all_args = [*arg_items, *extra_positional]
    rendered_args = " ".join(_quote_cmd_arg(arg) for arg in all_args if arg)
    return f"{file_path} {rendered_args}".strip() or None


def unwrap_wrapper_command(
    tokens: Sequence[str],
    raw_tokens: Sequence[str] | None = None,
    *,
    posix_mode: bool | None = None,
) -> str | None:
    """If `tokens` execute an inner command via a wrapper, return the inner command string."""
    use_posix = os.name != "nt" if posix_mode is None else posix_mode
    idx = 0
    while idx < len(tokens) and _ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return None
    verb = Path(tokens[idx].replace("\\", "/")).name.lower()
    rest = list(tokens[idx + 1 :])
    effective_raw = tokens if raw_tokens is None else raw_tokens

    if verb in _RUNNER_SHELLS:
        for pos, tok in enumerate(rest):
            if _has_short_flag(tok, "c") and pos + 1 < len(rest):
                return rest[pos + 1]
    if verb in _RUNNER_PWSH:
        inner, _ = pwsh_scan(rest)
        return inner
    if verb in _RUNNER_CMD:
        for pos, tok in enumerate(rest):
            if tok.lower() in ("/c", "/k") and pos + 1 < len(rest):
                return " ".join(rest[pos + 1 :])
    if verb in _EVAL_VERBS and rest:
        if rest[0].lower() in ("-command", "-c"):
            rest = rest[1:]
        inner = " ".join(rest).strip()
        if inner.startswith("(") and inner.endswith(")"):
            inner = inner[1:-1]
        return inner or None
    if verb in _START_PROCESS_VERBS:
        return _start_process_command(raw_tail_args(effective_raw, split_params=False))
    if verb in _WRAPPER_PREFIXES:
        raw_rest = raw_tail_args(effective_raw)
        if verb == "env":
            pos, split_inner = _scan_env_args(
                raw_rest, allow_split_string=True, posix_mode=use_posix
            )
            if split_inner is not None:
                return split_inner
            return " ".join(raw_rest[pos:]) if pos < len(raw_rest) else None
        value_opts = _WRAPPER_VALUE_OPTS.get(verb, frozenset())
        pos = 0
        while pos < len(raw_rest):
            tok = raw_rest[pos].strip("\"'")
            if tok == "--":
                pos += 1
                break
            if verb == "timeout" and _TIMEOUT_DURATION_RE.match(tok):
                pos += 1
                continue
            if tok.startswith("-"):
                pos += _wrapper_opt_step(tok, value_opts)
                continue
            break
        if pos < len(raw_rest):
            return " ".join(raw_rest[pos:])
    return None


def unwrap_wrapper(tokens: Sequence[str], *, posix_mode: bool | None = None) -> list[str]:
    """Strip wrapper prefixes or shell runners from `tokens` and return inner tokens."""
    current = list(tokens)
    for _ in range(8):
        idx = 0
        while idx < len(current) and _ENV_ASSIGN_RE.match(current[idx]):
            idx += 1
        if idx >= len(current):
            break
        verb = Path(current[idx].replace("\\", "/")).name.lower()
        if verb == "exec":
            pos = idx + 1
            value_opts = _WRAPPER_VALUE_OPTS["exec"]
            while pos < len(current) and current[pos].strip("\"'").startswith("-"):
                tok = current[pos].strip("\"'")
                if tok == "--":
                    pos += 1
                    break
                pos += _wrapper_opt_step(tok, value_opts)
            current = current[pos:]
            continue
        inner = unwrap_wrapper_command(current, current, posix_mode=posix_mode)
        if inner is None:
            break
        inner_tokens = tokenize(inner, posix_mode=posix_mode)
        if not inner_tokens:
            break
        current = inner_tokens
    return current


def extract_keyword_body(
    seg_text: str, verb: str, raw_tokens: Sequence[str]
) -> tuple[str | None, str]:
    """Extract inner body and kind (`plain`/`conditional`/`function`) from a compound segment."""
    first = raw_tokens[0] if raw_tokens else ""
    second = raw_tokens[1] if len(raw_tokens) > 1 else ""
    if verb == "function" or first.endswith("()") or second.startswith("()"):
        brace = seg_text.find("{")
        return (seg_text[brace:], "function") if brace != -1 else (None, "plain")
    if verb == "case" or (first.endswith(")") and "(" not in first):
        _, _, rest = seg_text.partition(")")
        return rest.strip() or None, "conditional"
    kind = "conditional" if verb in _CONDITIONAL_KEYWORDS else "plain"
    if verb in _PWSH_BLOCK_KEYWORDS and "{" in seg_text:
        return seg_text[seg_text.index("{") :], kind
    if verb in _POSIX_INLINE_KEYWORDS:
        _, _, rest = seg_text.strip().partition(" ")
        return rest.strip() or None, kind
    return None, "plain"


def keyword_body(tokens: Sequence[str]) -> list[str]:
    """Return inner command tokens when `tokens` starts with a shell flow keyword or function."""
    if not tokens:
        return []
    first = tokens[0]
    verb = first.lower()
    second = tokens[1] if len(tokens) > 1 else ""
    if verb == "function" or first.endswith("()") or second.startswith("()"):
        try:
            brace_idx = list(tokens).index("{")
        except ValueError:
            return []
        end_idx = len(tokens) - 1 if tokens[-1] == "}" else len(tokens)
        return list(tokens[brace_idx + 1 : end_idx])
    if verb in _POSIX_INLINE_KEYWORDS:
        return list(tokens[1:])
    return []


def split_command_verb(tokens: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    """Return `(lowercase_verb_basename, remaining_args)` skipping leading env assignments."""
    idx = 0
    while idx < len(tokens) and _ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return "", ()
    return Path(tokens[idx].replace("\\", "/")).name.lower(), tuple(tokens[idx + 1 :])


def command_verb(tokens: Sequence[str]) -> str:
    """Return the lowercase executable basename for `tokens`, or `""`."""
    verb, _args = split_command_verb(tokens)
    return verb


def _has_trailing_unescaped_backslash(line: str) -> bool:
    count = 0
    idx = len(line) - 1
    while idx >= 0 and line[idx] == "\\":
        count += 1
        idx -= 1
    return (count % 2) == 1


def split_shell_lines_with_spans(
    run_entries: Sequence[tuple[int, str]],
) -> list[tuple[int, tuple[int, ...], str]]:
    """Join backslash-continued shell lines while preserving 1-based line spans."""
    logical: list[tuple[int, tuple[int, ...], str]] = []
    buf: list[str] = []
    span: list[int] = []
    for lineno, raw in run_entries:
        cleaned = raw.rstrip("\r")
        if not buf:
            stripped = cleaned.lstrip(" \t")
            if stripped.startswith("#"):
                logical.append((lineno, (lineno,), cleaned))
                continue
        if _has_trailing_unescaped_backslash(cleaned.rstrip(" \t")):
            without_bs = cleaned.rstrip(" \t")[:-1]
            buf.append(without_bs)
            span.append(lineno)
            continue
        buf.append(cleaned)
        span.append(lineno)
        logical.append((span[0], tuple(span), " ".join(buf)))
        buf.clear()
        span.clear()
    if buf:
        logical.append((span[0], tuple(span), " ".join(buf)))
    return logical


def split_shell_lines(script: str) -> list[str]:
    """Join backslash-continued lines in a shell script into logical lines."""
    entries = [(idx, line) for idx, line in enumerate(script.splitlines(), start=1)]
    return [line_text for _start, _span, line_text in split_shell_lines_with_spans(entries)]


def _unquoted_delimiter_balance(text: str, open_ch: str, close_ch: str) -> tuple[int, bool]:
    balance = 0
    quote: str | None = None
    last_unquoted_close = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        is_last = i == n - 1
        if quote == "'":
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == open_ch:
            balance += 1
        elif ch == close_ch:
            balance -= 1
            if is_last:
                last_unquoted_close = True
        i += 1
    return balance, last_unquoted_close


def strip_shell_grouping_and_flow(segment: str) -> str:
    """Unwrap leading grouping/control-flow prefixes and trailing unmatched `)` / `}`."""
    s = segment.strip()
    while s:
        changed = False
        if s.startswith(("(", "{")) or (
            s.startswith("!") and (len(s) == 1 or s[1] in (" ", "\t", "(", "{"))
        ):
            s = s[1:].lstrip()
            changed = True
        else:
            parts = s.split(None, 1)
            if parts and parts[0] in _SHELL_FLOW_KEYWORDS:
                s = parts[1].lstrip() if len(parts) == 2 else ""
                changed = True

        if s.endswith(")"):
            bal, unquoted = _unquoted_delimiter_balance(s, "(", ")")
            if unquoted and bal < 0:
                s = s[:-1].rstrip()
                changed = True
        if s.endswith("}"):
            bal, unquoted = _unquoted_delimiter_balance(s, "{", "}")
            if unquoted and bal < 0:
                s = s[:-1].rstrip()
                changed = True

        if not changed:
            break
    return s
