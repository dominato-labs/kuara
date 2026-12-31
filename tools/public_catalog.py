"""Stdlib-only JSON Schema Draft 2020-12 loader and validator for the public catalog contract."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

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
