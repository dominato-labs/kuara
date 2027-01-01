"""Stdlib-only JSON Schema Draft 2020-12 loader and validator for the public catalog contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

SCHEMA_VERSION = "1.0"
DEFAULT_LOCALE = "pt-BR"
FIXED_TRACK_ORDER: tuple[str, ...] = (
    "workflow-specs",
    "security-ai",
    "data-databricks",
    "web-apis",
    "cloud-iac",
    "quality-releases",
)
CATEGORY_ORDER: dict[str, int] = {"stack": 0, "domain": 1, "ci": 2}
MAX_SKILL_TAGS = 6
_LOCALE_RE = re.compile(r"\A[a-z]{2}(?:-[A-Z]{2})?\Z", flags=re.ASCII)
_PYTHON_MIN_RE = re.compile(r"(\d+\.\d+)")
_SIDECAR_LINE_RE = re.compile(r"\A([0-9a-f]{64})  (contracts/[A-Za-z0-9._-]+)\n\Z", flags=re.ASCII)


class CatalogInputError(ValueError):
    """Raised for invalid CLI args, invalid locale, missing editorial file, or symlink/escape."""


class CatalogValidationError(ValueError):
    """Raised when editorial coverage or generated catalog data violates the contract."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


_LOCAL_DEF_PREFIX = "#/$defs/"
_METADATA_KEYWORDS = frozenset({"$schema", "$id", "title", "description", "$comment", "$defs"})
_SUPPORTED_KEYWORDS = frozenset(
    {
        "$ref",
        "allOf",
        "type",
        "const",
        "enum",
        "pattern",
        "format",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "uniqueItems",
        "required",
        "properties",
        "additionalProperties",
        "unevaluatedProperties",
        "items",
    }
)
_CONTROL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")


def _is_str_dict(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    raw = cast(dict[object, object], value)
    return all(isinstance(k, str) for k in raw)


def _as_str_dict(value: object) -> dict[str, object] | None:
    if not _is_str_dict(value):
        return None
    return cast(dict[str, object], value)


def _is_json_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_json_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _json_equal(left: object, right: object) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if _is_json_number(left) and _is_json_number(right):
        return cast(int | float, left) == cast(int | float, right)
    if isinstance(left, list) and isinstance(right, list):
        left_list = cast(list[object], left)
        right_list = cast(list[object], right)
        if len(left_list) != len(right_list):
            return False
        return all(_json_equal(a, b) for a, b in zip(left_list, right_list, strict=True))
    if isinstance(left, dict) and isinstance(right, dict):
        left_dict = cast(dict[object, object], left)
        right_dict = cast(dict[object, object], right)
        if set(left_dict.keys()) != set(right_dict.keys()):
            return False
        return all(_json_equal(left_dict[k], right_dict[k]) for k in left_dict)
    if isinstance(left, (list, dict)) or isinstance(right, (list, dict)):
        return False
    return type(left) is type(right) and left == right


def _json_key(value: object) -> object:
    """Return a hashable, type-distinguishing key for JSON values (True != 1, 1 == 1.0)."""
    if value is None:
        return ("null", None)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, int):
        return ("num", value)
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return ("num", int(value))
        return ("num", value)
    if isinstance(value, str):
        return ("str", value)
    if isinstance(value, list):
        items = cast(list[object], value)
        return ("arr", tuple(_json_key(item) for item in items))
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        pairs = sorted(
            ((_json_key(k), _json_key(v)) for k, v in mapping.items()),
            key=lambda pair: repr(pair[0]),
        )
        return ("obj", tuple(pairs))
    return ("other", repr(value))


def _matches_type(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return _is_json_integer(value)
    if expected == "number":
        return _is_json_number(value)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _compile_ecma_pattern(pattern: str) -> re.Pattern[str]:
    """Compile a JSON Schema ECMA-262-compatible regex without accepting trailing newline on '$'."""
    out: list[str] = []
    in_char_class = False
    index = 0
    length = len(pattern)
    while index < length:
        ch = pattern[index]
        if ch == "\\" and index + 1 < length:
            out.append(pattern[index : index + 2])
            index += 2
            continue
        if ch == "[" and not in_char_class:
            in_char_class = True
            out.append(ch)
            index += 1
            continue
        if ch == "]" and in_char_class:
            in_char_class = False
            out.append(ch)
            index += 1
            continue
        if not in_char_class and ch == "^":
            out.append(r"\A")
            index += 1
            continue
        if not in_char_class and ch == "$":
            out.append(r"\Z")
            index += 1
            continue
        out.append(ch)
        index += 1
    return re.compile("".join(out), flags=re.ASCII)


def _is_valid_https_uri(value: str) -> bool:
    if not value or _CONTROL_OR_SPACE_RE.search(value):
        return False
    parsed = urlsplit(value)
    if parsed.scheme != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    return bool(parsed.netloc and parsed.hostname)


def _resolve_local_ref(
    ref: object,
    defs: dict[str, object],
    path: str,
) -> tuple[dict[str, object] | None, str | None]:
    if not isinstance(ref, str):
        return None, f"{path}: invalid $ref (must be a string)"
    if not ref.startswith(_LOCAL_DEF_PREFIX):
        return None, f"{path}: disallowed or external $ref {ref!r} (only '#/$defs/...' is allowed)"
    def_name = ref[len(_LOCAL_DEF_PREFIX) :]
    if not def_name or "/" in def_name or def_name not in defs:
        return None, f"{path}: unresolved local $ref {ref!r}"
    target = _as_str_dict(defs[def_name])
    if target is None:
        return None, f"{path}: $ref target {ref!r} must be an object schema"
    return target, None


def _validate_node(
    instance: object,
    schema: dict[str, object],
    defs: dict[str, object],
    path: str,
    active_refs: frozenset[str],
) -> tuple[list[str], set[str]]:
    errors: list[str] = []
    evaluated_props: set[str] = set()

    for key in schema:
        if key not in _METADATA_KEYWORDS and key not in _SUPPORTED_KEYWORDS:
            errors.append(f"{path}: unsupported schema keyword {key!r}")

    if "$ref" in schema:
        ref = schema["$ref"]
        target, ref_err = _resolve_local_ref(ref, defs, path)
        if ref_err is not None:
            errors.append(ref_err)
        elif target is not None and isinstance(ref, str):
            if ref in active_refs:
                errors.append(f"{path}: cyclic $ref {ref!r}")
            else:
                sub_errors, sub_eval = _validate_node(
                    instance,
                    target,
                    defs,
                    path,
                    active_refs | {ref},
                )
                errors.extend(sub_errors)
                evaluated_props.update(sub_eval)

    if "allOf" in schema:
        all_of = schema["allOf"]
        if not isinstance(all_of, list):
            errors.append(f"{path}: schema keyword 'allOf' must be an array")
        else:
            for idx, branch in enumerate(cast(list[object], all_of)):
                branch_schema = _as_str_dict(branch)
                if branch_schema is None:
                    errors.append(f"{path}: 'allOf[{idx}]' must be an object schema")
                    continue
                sub_errors, sub_eval = _validate_node(
                    instance,
                    branch_schema,
                    defs,
                    path,
                    active_refs,
                )
                errors.extend(sub_errors)
                evaluated_props.update(sub_eval)

    if "type" in schema:
        expected_type = schema["type"]
        if isinstance(expected_type, str):
            if not _matches_type(instance, expected_type):
                errors.append(f"{path}: expected type {expected_type!r}")
        elif isinstance(expected_type, list):
            type_list = cast(list[object], expected_type)
            allowed = [item for item in type_list if isinstance(item, str)]
            if len(allowed) != len(type_list) or not any(
                _matches_type(instance, t) for t in allowed
            ):
                errors.append(f"{path}: expected one of types {allowed!r}")
        else:
            errors.append(f"{path}: schema keyword 'type' must be a string or array")

    if "const" in schema and not _json_equal(instance, schema["const"]):
        errors.append(f"{path}: must equal constant {schema['const']!r}")

    if "enum" in schema:
        enum_values = schema["enum"]
        if not isinstance(enum_values, list):
            errors.append(f"{path}: schema keyword 'enum' must be an array")
        else:
            options = cast(list[object], enum_values)
            if not any(_json_equal(instance, opt) for opt in options):
                errors.append(f"{path}: value must be one of {options!r}")

    if isinstance(instance, str):
        if "minLength" in schema:
            min_len = schema["minLength"]
            if _is_json_integer(min_len) and len(instance) < cast(int, min_len):
                errors.append(f"{path}: string length {len(instance)} is less than {min_len}")
        if "maxLength" in schema:
            max_len = schema["maxLength"]
            if _is_json_integer(max_len) and len(instance) > cast(int, max_len):
                errors.append(f"{path}: string length {len(instance)} exceeds maxLength {max_len}")
        if "pattern" in schema:
            pattern = schema["pattern"]
            if not isinstance(pattern, str):
                errors.append(f"{path}: schema keyword 'pattern' must be a string")
            else:
                try:
                    compiled = _compile_ecma_pattern(pattern)
                except re.error as exc:
                    errors.append(f"{path}: invalid regex pattern {pattern!r}: {exc}")
                else:
                    if compiled.search(instance) is None:
                        errors.append(f"{path}: string does not match pattern {pattern!r}")
        if "format" in schema:
            fmt = schema["format"]
            if fmt == "uri":
                if not _is_valid_https_uri(instance):
                    errors.append(f"{path}: invalid URI format (requires https:// with host)")
            else:
                errors.append(f"{path}: unsupported format {fmt!r}")
    elif "format" in schema and schema["format"] != "uri":
        errors.append(f"{path}: unsupported format {schema['format']!r}")

    if _is_json_number(instance):
        num = cast(int | float, instance)
        if "minimum" in schema and _is_json_number(schema["minimum"]):
            minimum = cast(int | float, schema["minimum"])
            if num < minimum:
                errors.append(f"{path}: value {num!r} is less than minimum {minimum!r}")
        if "maximum" in schema and _is_json_number(schema["maximum"]):
            maximum = cast(int | float, schema["maximum"])
            if num > maximum:
                errors.append(f"{path}: value {num!r} exceeds maximum {maximum!r}")

    if isinstance(instance, list):
        items_list = cast(list[object], instance)
        if "minItems" in schema and _is_json_integer(schema["minItems"]):
            min_items = cast(int, schema["minItems"])
            if len(items_list) < min_items:
                errors.append(f"{path}: array length {len(items_list)} is less than {min_items}")
        if "maxItems" in schema and _is_json_integer(schema["maxItems"]):
            max_items = cast(int, schema["maxItems"])
            if len(items_list) > max_items:
                errors.append(f"{path}: array length {len(items_list)} exceeds {max_items}")
        if schema.get("uniqueItems") is True:
            seen: set[object] = set()
            for idx, item in enumerate(items_list):
                item_key = _json_key(item)
                if item_key in seen:
                    errors.append(f"{path}[{idx}]: array items must be unique")
                else:
                    seen.add(item_key)
        if "items" in schema:
            item_schema = _as_str_dict(schema["items"])
            if item_schema is None:
                errors.append(f"{path}: schema keyword 'items' must be an object schema")
            else:
                for idx, item in enumerate(items_list):
                    sub_errors, _ = _validate_node(
                        item,
                        item_schema,
                        defs,
                        f"{path}[{idx}]",
                        active_refs,
                    )
                    errors.extend(sub_errors)

    if isinstance(instance, dict):
        obj = cast(dict[object, object], instance)
        local_props_schema: dict[str, object] = {}
        if "properties" in schema:
            parsed_props = _as_str_dict(schema["properties"])
            if parsed_props is None:
                errors.append(f"{path}: schema keyword 'properties' must be an object")
            else:
                local_props_schema = parsed_props

        if "required" in schema:
            required = schema["required"]
            if not isinstance(required, list):
                errors.append(f"{path}: schema keyword 'required' must be an array")
            else:
                for req_key in cast(list[object], required):
                    if not isinstance(req_key, str):
                        errors.append(f"{path}: 'required' entry must be a string")
                    elif req_key not in obj:
                        errors.append(f"{path}: missing required property {req_key!r}")

        for prop_name, prop_schema_raw in local_props_schema.items():
            if prop_name in obj:
                evaluated_props.add(prop_name)
                prop_schema = _as_str_dict(prop_schema_raw)
                if prop_schema is None:
                    errors.append(f"{path}.{prop_name}: property schema must be an object")
                    continue
                sub_errors, _ = _validate_node(
                    obj[prop_name],
                    prop_schema,
                    defs,
                    f"{path}.{prop_name}",
                    active_refs,
                )
                errors.extend(sub_errors)

        if "additionalProperties" in schema:
            additional = schema["additionalProperties"]
            extra_keys = [k for k in obj if k not in local_props_schema]
            if additional is False:
                for extra_key in extra_keys:
                    errors.append(f"{path}: unexpected additional property {extra_key!r}")
            elif additional is True:
                for extra_key in extra_keys:
                    if isinstance(extra_key, str):
                        evaluated_props.add(extra_key)
            else:
                add_schema = _as_str_dict(additional)
                if add_schema is None:
                    errors.append(
                        f"{path}: 'additionalProperties' must be a boolean or object schema"
                    )
                else:
                    for extra_key in extra_keys:
                        if isinstance(extra_key, str):
                            evaluated_props.add(extra_key)
                        sub_errors, _ = _validate_node(
                            obj[extra_key],
                            add_schema,
                            defs,
                            f"{path}.{extra_key}",
                            active_refs,
                        )
                        errors.extend(sub_errors)

        if "unevaluatedProperties" in schema:
            unevaluated = schema["unevaluatedProperties"]
            remaining_keys = [k for k in obj if k not in evaluated_props]
            if unevaluated is False:
                for rem_key in remaining_keys:
                    errors.append(f"{path}: unevaluated property {rem_key!r} is not allowed")
            elif unevaluated is True:
                for rem_key in remaining_keys:
                    if isinstance(rem_key, str):
                        evaluated_props.add(rem_key)
            else:
                uneval_schema = _as_str_dict(unevaluated)
                if uneval_schema is None:
                    errors.append(
                        f"{path}: 'unevaluatedProperties' must be a boolean or object schema"
                    )
                else:
                    for rem_key in remaining_keys:
                        if isinstance(rem_key, str):
                            evaluated_props.add(rem_key)
                        sub_errors, _ = _validate_node(
                            obj[rem_key],
                            uneval_schema,
                            defs,
                            f"{path}.{rem_key}",
                            active_refs,
                        )
                        errors.extend(sub_errors)

    return errors, evaluated_props


def load_schema(path: Path) -> dict[str, object]:
    """Load a JSON Schema file while refusing symlinks and non-object roots."""
    if path.is_symlink():
        raise ValueError(f"refusing symlink schema path: {path.name}")
    raw_text = path.read_text(encoding="utf-8")
    parsed = cast(object, json.loads(raw_text))
    schema = _as_str_dict(parsed)
    if schema is None:
        raise ValueError(f"schema root must be a JSON object: {path.name}")
    return schema


def validate_against_schema(instance: object, schema: dict[str, object]) -> list[str]:
    """Validate an instance against a Draft 2020-12 JSON Schema subset using stdlib only."""
    defs: dict[str, object] = {}
    if "$defs" in schema:
        parsed_defs = _as_str_dict(schema["$defs"])
        if parsed_defs is None:
            return ["$: schema keyword '$defs' must be an object"]
        defs = parsed_defs

    errors, _ = _validate_node(instance, schema, defs, "$", frozenset())
    return errors


def _validate_locale(locale: str) -> str:
    if not _LOCALE_RE.fullmatch(locale):
        raise CatalogInputError(
            f"invalid locale {locale!r} (expected pattern '^[a-z]{{2}}(-[A-Z]{{2}})?$')"
        )
    return locale


def _ensure_safe_path(root_resolved: Path, rel_path: Path) -> Path:
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise CatalogInputError(f"refusing symlink or path escape: {rel_path.as_posix()}")
    current = root_resolved
    for part in rel_path.parts:
        current = current / part
        if current.is_symlink() or os.path.islink(current):
            raise CatalogInputError(f"refusing symlink or path escape: {rel_path.as_posix()}")
    try:
        resolved = current.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError) as exc:
        raise CatalogInputError(f"refusing symlink or path escape: {rel_path.as_posix()}") from exc
    return resolved


def _read_toml_safe(root_resolved: Path, rel_path: Path) -> dict[str, object]:
    safe_path = _ensure_safe_path(root_resolved, rel_path)
    if not safe_path.is_file():
        raise CatalogInputError(f"missing required TOML file: {rel_path.as_posix()}")
    try:
        raw = safe_path.read_text(encoding="utf-8")
    except OSError as exc:
        detail = exc.strerror or "I/O error"
        raise CatalogInputError(f"failed to read {rel_path.as_posix()}: {detail}") from exc
    except UnicodeDecodeError as exc:
        raise CatalogInputError(f"failed to decode {rel_path.as_posix()}: {exc.reason}") from exc
    try:
        data = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as exc:
        raise CatalogInputError(f"failed to parse {rel_path.as_posix()}: {exc}") from exc
    return data


def _require_str(mapping: dict[str, object], key: str, context: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise CatalogValidationError([f"{context}.{key}: expected non-empty string"])
    return value


def _require_str_list(mapping: dict[str, object], key: str, context: str) -> list[str]:
    value = mapping.get(key)
    if not isinstance(value, list):
        raise CatalogValidationError([f"{context}.{key}: expected list of strings"])
    items: list[str] = []
    for idx, entry in enumerate(cast(list[object], value)):
        if not isinstance(entry, str) or not entry:
            raise CatalogValidationError([f"{context}.{key}[{idx}]: expected non-empty string"])
        items.append(entry)
    return items


def _require_dict_section(data: dict[str, object], section: str, context: str) -> dict[str, object]:
    raw = data.get(section)
    parsed = _as_str_dict(raw)
    if parsed is None:
        raise CatalogValidationError([f"{context}.{section}: expected TOML table"])
    return parsed


def _check_bidirectional_coverage(
    section_name: str,
    canonical_ids: Sequence[str],
    editorial_map: dict[str, object],
) -> list[str]:
    canonical_set = set(canonical_ids)
    editorial_set = set(editorial_map.keys())
    errors: list[str] = []
    missing = sorted(canonical_set - editorial_set)
    orphans = sorted(editorial_set - canonical_set)
    if missing:
        errors.append(f"editorial.{section_name}: missing entries for {', '.join(missing)}")
    if orphans:
        errors.append(f"editorial.{section_name}: orphan entries for {', '.join(orphans)}")
    return errors


def _build_base_item(item_id: str, entry_raw: object, context: str) -> dict[str, object]:
    entry = _as_str_dict(entry_raw)
    if entry is None:
        raise CatalogValidationError([f"{context}: expected TOML table"])
    return {
        "id": item_id,
        "name": _require_str(entry, "name", context),
        "summary": _require_str(entry, "summary", context),
        "problem_solved": _require_str(entry, "problem_solved", context),
        "when_to_use": _require_str(entry, "when_to_use", context),
    }


def _normalize_tags(raw_tags: Sequence[str], skill_id: str) -> list[str]:
    deduped = list(dict.fromkeys(raw_tags))
    trimmed = deduped[:MAX_SKILL_TAGS]
    if not trimmed:
        raise CatalogValidationError(
            [f"catalog.skills.{skill_id}.tags: must contain at least 1 tag"]
        )
    for tag in trimmed:
        if not (1 <= len(tag) <= 32):
            raise CatalogValidationError(
                [f"catalog.skills.{skill_id}.tags: tag {tag!r} length must be 1..32"]
            )
    return trimmed


def _scan_stem_ids(
    root_resolved: Path,
    rel_dir: Path,
    pattern: str,
    *,
    lowercase: bool = False,
) -> list[str]:
    safe_dir = _ensure_safe_path(root_resolved, rel_dir)
    if not safe_dir.is_dir():
        raise CatalogInputError(f"missing required directory: {rel_dir.as_posix()}")
    ids: list[str] = []
    for entry in sorted(safe_dir.glob(pattern)):
        rel_entry = entry.relative_to(root_resolved)
        _ensure_safe_path(root_resolved, rel_entry)
        if entry.is_file():
            ids.append(entry.stem.lower() if lowercase else entry.stem)
    return sorted(ids)


def _scan_skill_ids(root_resolved: Path) -> list[str]:
    rel_skills_dir = Path("plugin") / "skills"
    safe_dir = _ensure_safe_path(root_resolved, rel_skills_dir)
    if not safe_dir.is_dir():
        raise CatalogInputError("missing required directory: plugin/skills")
    ids: list[str] = []
    for child in sorted(safe_dir.iterdir()):
        rel_child = child.relative_to(root_resolved)
        _ensure_safe_path(root_resolved, rel_child)
        if not child.is_dir():
            continue
        skill_md = rel_child / "SKILL.md"
        safe_skill_md = _ensure_safe_path(root_resolved, skill_md)
        if safe_skill_md.is_file():
            ids.append(child.name)
    return sorted(ids)


def _scan_pack_tomls(root_resolved: Path) -> dict[str, dict[str, object]]:
    rel_packs_dir = Path("harness") / "packs"
    safe_dir = _ensure_safe_path(root_resolved, rel_packs_dir)
    if not safe_dir.is_dir():
        raise CatalogInputError("missing required directory: harness/packs")
    packs: dict[str, dict[str, object]] = {}
    for child in sorted(safe_dir.iterdir()):
        rel_child = child.relative_to(root_resolved)
        _ensure_safe_path(root_resolved, rel_child)
        if not child.is_dir():
            continue
        pack_toml_rel = rel_child / "pack.toml"
        safe_pack_toml = _ensure_safe_path(root_resolved, pack_toml_rel)
        if safe_pack_toml.is_file():
            packs[child.name] = _read_toml_safe(root_resolved, pack_toml_rel)
    return packs


def _extract_python_min_version(requires_python: str) -> str:
    match = _PYTHON_MIN_RE.search(requires_python)
    if match is None:
        raise CatalogValidationError(
            [f"pyproject.project.requires-python: cannot extract X.Y from {requires_python!r}"]
        )
    return match.group(1)


def _lf_sha256_bytes(data: bytes) -> str:
    normalized = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def render_catalog_json(payload: dict[str, object]) -> str:
    """Serialize the catalog payload deterministically as UTF-8 LF JSON."""
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def build_catalog(root: Path, *, locale: str = DEFAULT_LOCALE) -> dict[str, object]:
    """Derive the public catalog payload from canonical repo sources and editorial TOML."""
    _validate_locale(locale)
    root_resolved = root.resolve()

    editorial_rel = Path("tools") / f"public_catalog_editorial.{locale}.toml"
    editorial = _read_toml_safe(root_resolved, editorial_rel)
    pyproject = _read_toml_safe(root_resolved, Path("pyproject.toml"))
    core_toml = _read_toml_safe(root_resolved, Path("harness") / "core.toml")
    catalog_toml = _read_toml_safe(root_resolved, Path("harness") / "catalog.toml")

    project_src = _require_dict_section(pyproject, "project", "pyproject")
    urls_src = _require_dict_section(project_src, "urls", "pyproject.project")
    editorial_project = _require_dict_section(editorial, "project", "editorial")
    raw_deps = project_src.get("dependencies", [])
    if not isinstance(raw_deps, list):
        raise CatalogValidationError(["pyproject.project.dependencies: expected list"])

    project_payload: dict[str, object] = {
        "name": _require_str(project_src, "name", "pyproject.project"),
        "display_name": _require_str(editorial_project, "display_name", "editorial.project"),
        "version": _require_str(project_src, "version", "pyproject.project"),
        "license": _require_str(project_src, "license", "pyproject.project"),
        "repository_url": _require_str(urls_src, "Repository", "pyproject.project.urls"),
        "providers": _require_str_list(editorial_project, "providers", "editorial.project"),
        "install": {
            "quick_command": _require_str(editorial_project, "quick_command", "editorial.project"),
            "python_min_version": _extract_python_min_version(
                _require_str(project_src, "requires-python", "pyproject.project")
            ),
            "runtime_dependencies": len(cast(list[object], raw_deps)),
        },
    }

    controls = _require_dict_section(core_toml, "controls", "core")
    gate_ids = _require_str_list(controls, "required_gates", "core.controls")
    guard_ids = _require_str_list(controls, "required_guards", "core.controls")
    rule_stems = _scan_stem_ids(root_resolved, Path("plugin") / "rules", "*.md", lowercase=True)
    # Keep the published ID when the source is renamed to avoid native AGENTS.md discovery.
    rule_ids = sorted("agents" if stem == "global-contract" else stem for stem in rule_stems)
    subagent_ids = _scan_stem_ids(root_resolved, Path("plugin") / "agents", "*.md")
    tier_ids = ["tier-0", "tier-1", "tier-2"]
    pack_tomls = _scan_pack_tomls(root_resolved)
    catalog_packs = _require_dict_section(catalog_toml, "packs", "catalog")
    catalog_skills = _require_dict_section(catalog_toml, "skills", "catalog")
    skill_ids = _scan_skill_ids(root_resolved)

    editorial_gates = _require_dict_section(editorial, "gates", "editorial")
    editorial_guards = _require_dict_section(editorial, "guards", "editorial")
    editorial_rules = _require_dict_section(editorial, "rules", "editorial")
    editorial_subagents = _require_dict_section(editorial, "subagents", "editorial")
    editorial_tiers = _require_dict_section(editorial, "tiers", "editorial")
    editorial_packs = _require_dict_section(editorial, "packs", "editorial")
    editorial_tracks = _require_dict_section(editorial, "tracks", "editorial")
    editorial_skills = _require_dict_section(editorial, "skills", "editorial")

    coverage_errors: list[str] = []
    coverage_errors.extend(_check_bidirectional_coverage("gates", gate_ids, editorial_gates))
    coverage_errors.extend(_check_bidirectional_coverage("guards", guard_ids, editorial_guards))
    coverage_errors.extend(_check_bidirectional_coverage("rules", rule_ids, editorial_rules))
    coverage_errors.extend(
        _check_bidirectional_coverage("subagents", subagent_ids, editorial_subagents)
    )
    coverage_errors.extend(_check_bidirectional_coverage("tiers", tier_ids, editorial_tiers))
    coverage_errors.extend(
        _check_bidirectional_coverage("packs", sorted(pack_tomls.keys()), editorial_packs)
    )
    coverage_errors.extend(
        _check_bidirectional_coverage("tracks", FIXED_TRACK_ORDER, editorial_tracks)
    )
    coverage_errors.extend(_check_bidirectional_coverage("skills", skill_ids, editorial_skills))
    if coverage_errors:
        raise CatalogValidationError(coverage_errors)

    gates = [
        _build_base_item(gid, editorial_gates[gid], f"editorial.gates.{gid}") for gid in gate_ids
    ]
    guards = [
        _build_base_item(gid, editorial_guards[gid], f"editorial.guards.{gid}") for gid in guard_ids
    ]
    rules = [
        _build_base_item(rid, editorial_rules[rid], f"editorial.rules.{rid}") for rid in rule_ids
    ]
    subagents = [
        _build_base_item(sid, editorial_subagents[sid], f"editorial.subagents.{sid}")
        for sid in subagent_ids
    ]

    tiers_with_level: list[tuple[int, dict[str, object]]] = []
    for tid in tier_ids:
        item = _build_base_item(tid, editorial_tiers[tid], f"editorial.tiers.{tid}")
        entry = _as_str_dict(editorial_tiers[tid])
        assert entry is not None
        level = entry.get("level")
        if not _is_json_integer(level):
            raise CatalogValidationError([f"editorial.tiers.{tid}.level: expected integer"])
        level_int = cast(int, level)
        item["level"] = level_int
        tiers_with_level.append((level_int, item))
    tiers_with_level.sort(key=lambda pair: pair[0])
    tiers = [item for _, item in tiers_with_level]

    packs_with_key: list[tuple[tuple[int, str], dict[str, object]]] = []
    for pack_id in sorted(pack_tomls.keys()):
        cat_entry = _as_str_dict(catalog_packs.get(pack_id))
        if cat_entry is None:
            raise CatalogValidationError(
                [f"catalog.packs.{pack_id}: missing pack category declaration"]
            )
        category = _require_str(cat_entry, "category", f"catalog.packs.{pack_id}")
        if category not in CATEGORY_ORDER:
            raise CatalogValidationError(
                [f"catalog.packs.{pack_id}.category: unexpected core pack category {category!r}"]
            )
        pack_data = pack_tomls[pack_id]
        pack_meta = _as_str_dict(pack_data.get("pack"))
        if pack_meta is None:
            raise CatalogValidationError([f"harness/packs/{pack_id}/pack.toml: missing [pack]"])
        rules_raw = pack_meta.get("rules", [])
        gates_raw = pack_data.get("gates", [])
        hooks_raw = pack_data.get("hooks", [])
        if not isinstance(rules_raw, list):
            raise CatalogValidationError([f"pack.{pack_id}.rules: expected list"])
        if not isinstance(gates_raw, list):
            raise CatalogValidationError([f"pack.{pack_id}.gates: expected list"])
        if not isinstance(hooks_raw, list):
            raise CatalogValidationError([f"pack.{pack_id}.hooks: expected list"])

        ed_entry = _as_str_dict(editorial_packs[pack_id])
        assert ed_entry is not None
        item = _build_base_item(pack_id, ed_entry, f"editorial.packs.{pack_id}")
        item["category"] = category
        item["init_flag"] = f"--packs {pack_id}"
        item["activates"] = {
            "rules_count": len(cast(list[object], rules_raw)),
            "gates_count": len(cast(list[object], gates_raw)),
            "hooks_count": len(cast(list[object], hooks_raw)),
            "highlights": _require_str_list(ed_entry, "highlights", f"editorial.packs.{pack_id}"),
        }
        packs_with_key.append(((CATEGORY_ORDER[category], pack_id), item))
    packs_with_key.sort(key=lambda pair: pair[0])
    packs = [item for _, item in packs_with_key]

    tracks = [
        _build_base_item(tid, editorial_tracks[tid], f"editorial.tracks.{tid}")
        for tid in FIXED_TRACK_ORDER
    ]

    skills: list[dict[str, object]] = []
    for skill_id in skill_ids:
        cat_entry = _as_str_dict(catalog_skills.get(skill_id))
        if cat_entry is None:
            raise CatalogValidationError(
                [f"catalog.skills.{skill_id}: missing declaration in harness/catalog.toml"]
            )
        regime = _require_str(cat_entry, "regime", f"catalog.skills.{skill_id}")
        raw_tags = _require_str_list(cat_entry, "tags", f"catalog.skills.{skill_id}")
        ed_entry = _as_str_dict(editorial_skills[skill_id])
        assert ed_entry is not None
        item = _build_base_item(skill_id, ed_entry, f"editorial.skills.{skill_id}")
        item["track_id"] = _require_str(ed_entry, "track_id", f"editorial.skills.{skill_id}")
        item["regime"] = regime
        item["tags"] = _normalize_tags(raw_tags, skill_id)
        skills.append(item)

    counts: dict[str, object] = {
        "gates": len(gates),
        "guards": len(guards),
        "rules": len(rules),
        "subagents": len(subagents),
        "tiers": len(tiers),
        "packs": len(packs),
        "tracks": len(tracks),
        "skills": len(skills),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "locale": locale,
        "project": project_payload,
        "counts": counts,
        "core": {
            "gates": gates,
            "guards": guards,
            "rules": rules,
            "subagents": subagents,
            "tiers": tiers,
        },
        "playbook": {
            "packs": packs,
            "tracks": tracks,
            "skills": skills,
        },
    }


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-catalog-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _load_contract_schema_safe(root_resolved: Path) -> dict[str, object]:
    schema_rel = Path("contracts") / "catalog.v1.schema.json"
    schema_path = _ensure_safe_path(root_resolved, schema_rel)
    if not schema_path.is_file():
        raise CatalogInputError(f"missing schema file: {schema_rel.as_posix()}")
    return load_schema(schema_path)


def write_catalog(root: Path, *, locale: str = DEFAULT_LOCALE) -> list[str]:
    """Generate catalog.<locale>.json and LF-normalized SHA-256 sidecars atomically."""
    _validate_locale(locale)
    root_resolved = root.resolve()

    schema_rel = Path("contracts") / "catalog.v1.schema.json"
    schema_sidecar_rel = Path("contracts") / "catalog.v1.schema.sha256"
    catalog_rel = Path("contracts") / f"catalog.{locale}.json"
    catalog_sidecar_rel = Path("contracts") / f"catalog.{locale}.sha256"

    _ensure_safe_path(root_resolved, Path("contracts"))
    schema_path = _ensure_safe_path(root_resolved, schema_rel)
    schema_sidecar_path = _ensure_safe_path(root_resolved, schema_sidecar_rel)
    catalog_path = _ensure_safe_path(root_resolved, catalog_rel)
    catalog_sidecar_path = _ensure_safe_path(root_resolved, catalog_sidecar_rel)

    schema = _load_contract_schema_safe(root_resolved)
    payload = build_catalog(root_resolved, locale=locale)
    schema_errors = validate_against_schema(payload, schema)
    if schema_errors:
        raise CatalogValidationError(schema_errors)

    rendered_json = render_catalog_json(payload)
    schema_digest = _lf_sha256_bytes(schema_path.read_bytes())
    catalog_digest = _lf_sha256_bytes(rendered_json.encode("utf-8"))

    schema_sidecar_content = f"{schema_digest}  {schema_rel.as_posix()}\n"
    catalog_sidecar_content = f"{catalog_digest}  {catalog_rel.as_posix()}\n"

    _atomic_write_text(catalog_path, rendered_json)
    _atomic_write_text(schema_sidecar_path, schema_sidecar_content)
    _atomic_write_text(catalog_sidecar_path, catalog_sidecar_content)

    return [
        catalog_rel.as_posix(),
        schema_sidecar_rel.as_posix(),
        catalog_sidecar_rel.as_posix(),
    ]


def _verify_sidecar(root_resolved: Path, sidecar_rel: Path, target_rel: Path) -> list[str]:
    sidecar_path = _ensure_safe_path(root_resolved, sidecar_rel)
    target_path = _ensure_safe_path(root_resolved, target_rel)
    if not sidecar_path.is_file():
        return [f"{sidecar_rel.as_posix()}: missing sidecar file"]
    if not target_path.is_file():
        return [f"{sidecar_rel.as_posix()}: missing target file {target_rel.as_posix()}"]
    raw_sidecar = sidecar_path.read_bytes()
    if b"\r" in raw_sidecar:
        return [f"{sidecar_rel.as_posix()}: sidecar must use LF line endings"]
    try:
        sidecar_text = raw_sidecar.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [f"{sidecar_rel.as_posix()}: invalid UTF-8 ({exc})"]
    match = _SIDECAR_LINE_RE.fullmatch(sidecar_text)
    if match is None:
        return [f"{sidecar_rel.as_posix()}: invalid sha256 sidecar format"]
    expected_digest, declared_target = match.group(1), match.group(2)
    if declared_target != target_rel.as_posix():
        return [
            f"{sidecar_rel.as_posix()}: target mismatch "
            f"(expected {target_rel.as_posix()}, got {declared_target})"
        ]
    actual_digest = _lf_sha256_bytes(target_path.read_bytes())
    if actual_digest != expected_digest:
        return [
            f"{sidecar_rel.as_posix()}: SHA-256 mismatch for {target_rel.as_posix()} "
            f"(expected {expected_digest[:12]}, got {actual_digest[:12]})"
        ]
    return []


def _check_counts_consistency(payload: dict[str, object]) -> list[str]:
    counts = _as_str_dict(payload.get("counts"))
    core = _as_str_dict(payload.get("core"))
    playbook = _as_str_dict(payload.get("playbook"))
    if counts is None or core is None or playbook is None:
        return []
    expected: dict[str, int] = {}
    for key in ("gates", "guards", "rules", "subagents", "tiers"):
        section = core.get(key)
        if isinstance(section, list):
            expected[key] = len(cast(list[object], section))
    for key in ("packs", "tracks", "skills"):
        section = playbook.get(key)
        if isinstance(section, list):
            expected[key] = len(cast(list[object], section))
    errors: list[str] = []
    for key, actual_len in expected.items():
        declared = counts.get(key)
        if not _is_json_integer(declared) or cast(int, declared) != actual_len:
            errors.append(
                f"$.counts.{key}: expected {actual_len} to match array length, got {declared!r}"
            )
    return errors


def check_catalog(root: Path, *, locale: str = DEFAULT_LOCALE) -> list[str]:
    """Validate schema, editorial parity, counts, byte-for-byte drift, and SHA-256 sidecars."""
    _validate_locale(locale)
    root_resolved = root.resolve()

    schema_rel = Path("contracts") / "catalog.v1.schema.json"
    schema_sidecar_rel = Path("contracts") / "catalog.v1.schema.sha256"
    catalog_rel = Path("contracts") / f"catalog.{locale}.json"
    catalog_sidecar_rel = Path("contracts") / f"catalog.{locale}.sha256"

    _ensure_safe_path(root_resolved, Path("contracts"))
    _ensure_safe_path(root_resolved, schema_rel)
    _ensure_safe_path(root_resolved, schema_sidecar_rel)
    catalog_path = _ensure_safe_path(root_resolved, catalog_rel)
    _ensure_safe_path(root_resolved, catalog_sidecar_rel)

    schema = _load_contract_schema_safe(root_resolved)
    errors: list[str] = []

    expected_text: str | None = None
    try:
        expected_payload = build_catalog(root_resolved, locale=locale)
    except CatalogValidationError as exc:
        errors.extend(exc.errors)
    else:
        schema_errors = validate_against_schema(expected_payload, schema)
        errors.extend(schema_errors)
        errors.extend(_check_counts_consistency(expected_payload))
        expected_text = render_catalog_json(expected_payload)

    if not catalog_path.is_file():
        errors.append(
            f"{catalog_rel.as_posix()}: missing file "
            "(run: uv run python tools/public_catalog.py --write)"
        )
    else:
        raw_bytes = catalog_path.read_bytes()
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            errors.append(f"{catalog_rel.as_posix()}: UTF-8 BOM is not allowed")
        if b"\r" in raw_bytes:
            errors.append(f"{catalog_rel.as_posix()}: must use LF line endings")
        try:
            actual_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{catalog_rel.as_posix()}: invalid UTF-8 ({exc})")
        else:
            try:
                actual_payload = cast(object, json.loads(actual_text))
            except json.JSONDecodeError as exc:
                errors.append(f"{catalog_rel.as_posix()}: invalid JSON ({exc})")
            else:
                errors.extend(validate_against_schema(actual_payload, schema))
                actual_dict = _as_str_dict(actual_payload)
                if actual_dict is not None:
                    errors.extend(_check_counts_consistency(actual_dict))
            if expected_text is not None and actual_text != expected_text:
                errors.append(
                    f"{catalog_rel.as_posix()}: drift detected "
                    "(run: uv run python tools/public_catalog.py --write)"
                )

    errors.extend(_verify_sidecar(root_resolved, schema_sidecar_rel, schema_rel))
    errors.extend(_verify_sidecar(root_resolved, catalog_sidecar_rel, catalog_rel))
    return errors


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for generating or verifying the public catalog contract."""
    _configure_stdio()
    parser = argparse.ArgumentParser(prog="public_catalog.py")
    parser.add_argument("--check", action="store_true", help="Validate contract, drift, and hashes")
    parser.add_argument(
        "--write", action="store_true", help="Generate catalog and SHA-256 sidecars"
    )
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root directory")
    parser.add_argument("--locale", default=DEFAULT_LOCALE, help="Catalog locale (default: pt-BR)")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")

    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    if bool(args.check) == bool(args.write):
        msg = "specify exactly one of --check or --write"
        if args.json:
            print(json.dumps({"ok": False, "errors": [msg]}, ensure_ascii=False))
        else:
            print(f"[public-catalog] {msg}", file=sys.stderr)
        return 2

    try:
        _validate_locale(str(args.locale))
        if args.write:
            written = write_catalog(args.root, locale=str(args.locale))
            if args.json:
                print(json.dumps({"ok": True, "written": written}, ensure_ascii=False))
            else:
                print(f"PUBLIC CATALOG WRITTEN ({len(written)} file(s))")
            return 0

        errors = check_catalog(args.root, locale=str(args.locale))
    except CatalogInputError as exc:
        if args.json:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, ensure_ascii=False))
        else:
            print(f"[public-catalog] {exc}", file=sys.stderr)
        return 2
    except CatalogValidationError as exc:
        if args.json:
            print(json.dumps({"ok": False, "errors": exc.errors}, ensure_ascii=False))
        else:
            for err in exc.errors:
                print(f"[public-catalog] {err}", file=sys.stderr)
        return 1

    if errors:
        if args.json:
            print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False))
        else:
            for err in errors:
                print(f"[public-catalog] {err}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"ok": True, "errors": []}, ensure_ascii=False))
    else:
        print("PUBLIC CATALOG CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
