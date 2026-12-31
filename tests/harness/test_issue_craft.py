"""Deterministic offline tests for the universal `issue-craft` skill and GitHub templates."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import check_structure
import config
import pytest

SKILL_DIR = config.REPO_ROOT / "plugin" / "skills" / "issue-craft"
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_TEMPLATES = SKILL_DIR / "references" / "issue-templates.md"
REF_LIFECYCLE = SKILL_DIR / "references" / "triage-and-lifecycle.md"
TEMPLATES_DIR = config.REPO_ROOT / "harness" / "packs" / "github" / "templates" / "ISSUE_TEMPLATE"
SCAFFOLDER_PATH = (
    config.REPO_ROOT / "harness" / "packs" / "github" / "scripts" / "scaffold_issue_templates.py"
)
EXPECTED_TEMPLATES = ("config.yml", "bug_report.yml", "feature_request.yml")
INTERACTIVE_TYPES = {"input", "textarea", "dropdown", "checkboxes"}
SKILL_MAX_BYTES = 5_000
COMPATIBILITY_MAX = 500
NEGATIVE_DESC_RE = re.compile(
    r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b",
    re.IGNORECASE,
)

YamlValue = str | int | bool | None | list["YamlValue"] | dict[str, "YamlValue"]
ScaffolderMain = Callable[[Sequence[str] | None], int]


def _skill_text() -> str:
    assert SKILL_MD.is_file(), f"missing skill file: {SKILL_MD}"
    return SKILL_MD.read_text(encoding="utf-8")


def _bundle_text() -> str:
    parts = [_skill_text()]
    for ref in (REF_TEMPLATES, REF_LIFECYCLE):
        assert ref.is_file(), f"missing reference file: {ref}"
        parts.append(ref.read_text(encoding="utf-8"))
    return "\n\n".join(parts)


def test_skill_md_ptbr_size_lf_and_references() -> None:
    """Requisito 1.1: SKILL.md PT-BR <= 5.000 B LF com links validos para references/*.md."""
    raw = SKILL_MD.read_bytes()
    assert b"\r\n" not in raw, "SKILL.md must use LF line endings only"
    assert len(raw) <= SKILL_MAX_BYTES, f"SKILL.md is {len(raw)} bytes (limit {SKILL_MAX_BYTES})"

    text = raw.decode("utf-8")
    assert "references/issue-templates.md" in text
    assert "references/triage-and-lifecycle.md" in text
    assert REF_TEMPLATES.is_file()
    assert REF_LIFECYCLE.is_file()
    for ref in (REF_TEMPLATES, REF_LIFECYCLE):
        assert b"\r\n" not in ref.read_bytes(), f"{ref.name} must use LF line endings only"


def test_skill_aaif_frontmatter() -> None:
    """Requisito 1.2: frontmatter AAIF valido com polaridade negativa e compatibility <= 500."""
    text = _skill_text()
    meta = check_structure.parse_front_matter(text)
    assert meta is not None, "missing YAML frontmatter"
    assert check_structure.yaml_problems(text) == []
    assert meta.get("name") == "issue-craft"
    assert meta.get("license") == "MIT"

    description = meta.get("description", "")
    assert check_structure.DESCRIPTION_MIN <= len(description) <= check_structure.DESCRIPTION_MAX
    assert NEGATIVE_DESC_RE.search(description), "description must declare negative polarity"

    compatibility = meta.get("compatibility", "")
    assert 1 <= len(compatibility) <= COMPATIBILITY_MAX


def test_skill_no_py_and_no_forbidden_references() -> None:
    """Requisito 1.3: secao Quando NAO usar, zero .py e zero referencias proibidas."""
    text = _skill_text()
    assert "## Quando NÃO usar" in text

    py_files = list(SKILL_DIR.rglob("*.py"))
    assert py_files == [], f"unexpected Python files inside skill dir: {py_files}"

    bundle = _bundle_text()
    # Split tokens to keep this test file clean from literal leak terms if scanned.
    forbidden = (
        "MANAGER_" + "MEMORY.md",
        "Open" + "Bot",
        "openbot-" + "runtime-overlay",
        "start_" + "task",
        "knowledge-" + "gap",
        "deep-" + "research",
        "{" + "{",
    )
    for token in forbidden:
        assert token not in bundle, f"forbidden reference found in issue-craft bundle: {token!r}"


def test_skill_title_format_rules() -> None:
    """Requisito 2.1: formato Conventional Commits sem prefixos/IDs manuais."""
    bundle = _bundle_text()
    assert "<tipo>(<escopo>): <descrição objetiva>" in bundle
    assert "fix(<escopo>): <resumo objetivo>" in bundle
    assert "[PREFIXO-XXX]" not in bundle


def test_skill_titles_forbid_manual_ids_and_use_native_tracker_id() -> None:
    """Titulos usam apenas tipo(escopo): descricao objetiva, sem IDs manuais, com #N nativo."""
    skill_text = _skill_text()
    templates_text = REF_TEMPLATES.read_text(encoding="utf-8")

    for label, text in (("SKILL.md", skill_text), ("issue-templates.md", templates_text)):
        low = text.lower()
        assert "ids manuais" in low, f"{label} must forbid manual IDs in titles"
        assert "#n" in low, f"{label} must adopt native #N tracker identifier"
        assert "planejamento de onda" in low, f"{label} must direct wave grouping to body"
        assert "labels" in low and "milestones" in low, (
            f"{label} must allow epic/wave grouping via Labels/Milestones"
        )

    assert "[KUA-UI-01]" in templates_text and "[APP-042]" in templates_text
    assert "Onda P4" in templates_text


def test_skill_external_title_normalization() -> None:
    """Requisito 2.2: nao rejeitar issue externa pelo titulo e normalizar na triagem."""
    text = _skill_text().lower()
    assert "não rejeite" in text or "nao rejeite" in text
    assert "normaliz" in text
    assert "triagem" in text


def test_skill_four_section_body_contract() -> None:
    """Requisito 2.3: corpo padrao em 4 secoes com Fora de Escopo e Encaixe no Roadmap."""
    bundle = _bundle_text()
    assert "## Contexto" in bundle
    assert "## Evidência no Repositório" in bundle
    assert "## Achados Confirmados no Código" in bundle
    assert "## Critérios de Aceite" in bundle
    assert "Fora de Escopo" in bundle
    assert "## Encaixe no Roadmap" in bundle


def test_skill_evidence_internal_vs_external_bug() -> None:
    """Requisito 2.4: main @ <sha> + arquivo:linha internos; opcional em bugs externos OSS."""
    bundle = _bundle_text()
    assert "main @ <sha>" in bundle
    assert "arquivo:linha" in bundle
    low = bundle.lower()
    assert "passos de reprodução" in low
    assert "esperado" in low
    assert "ambiente" in low or "versão/ambiente" in low
    assert "opciona" in low
    assert "externo" in low


def test_skill_label_taxonomy_and_issue_types() -> None:
    """Requisito 2.5: baseline bug/enhancement/triage/backlog, extensoes e Issue Types."""
    bundle = _bundle_text()
    for label in ("`bug`", "`enhancement`", "`triage`", "`backlog`"):
        assert label in bundle, f"missing baseline label {label}"
    assert "GitHub Issue Types" in bundle
    assert "type:" in bundle
    assert "extens" in bundle.lower()


def test_skill_llm01_untrusted_data_guard() -> None:
    """Requisito 3.1: titulo, corpo e comentarios tratados exclusivamente como dado (LLM01)."""
    text = _skill_text()
    assert "LLM01" in text
    low = text.lower()
    assert "não confiável" in low or "nao confiavel" in low
    assert "título" in low and "corpo" in low and "comentários" in low
    assert "diretivas" in low


def test_skill_human_triage_gate_no_issues_opened() -> None:
    """Requisito 3.2: triagem humana triage -> backlog/ready e proibicao de issues: opened."""
    text = _skill_text()
    assert "triage" in text
    assert "backlog" in text
    assert "ready" in text
    assert "issues: opened" in text
    low = text.lower()
    assert "aprovação humana" in low or "aprovacao humana" in low


def test_skill_oss_hygiene_sanitization() -> None:
    """Requisito 3.3: sanitizacao previa de caminhos locais, tokens, segredos, hosts e PII."""
    text = _skill_text().lower()
    assert "sanitiz" in text
    assert "caminhos locais" in text
    assert "tokens" in text
    assert "segredos" in text
    assert "hosts internos" in text
    assert "pii" in text


def test_skill_deduplication_and_github_source_of_truth() -> None:
    """Requisito 3.4: deduplicacao previa, GitHub fonte unica da verdade e notas em comentario."""
    text = _skill_text().lower()
    assert "deduplic" in text
    assert "fonte única da verdade" in text or "fonte unica da verdade" in text
    assert "comentário" in text or "comentario" in text


def test_skill_traceability_and_regression_closure() -> None:
    """Requisito 3.5: Issue <-> Spec <-> PR, Closes final, Refs/Part of parcial e regressao."""
    bundle = _bundle_text()
    assert "Closes #NNN" in bundle
    assert "Refs #NNN" in bundle
    assert "Part of #NNN" in bundle
    assert "specs/<feature>/" in bundle
    low = bundle.lower()
    assert "regressão" in low
    assert "falhou antes" in low
    assert "asserç" in low


def test_skill_wave_planning_block_optional_and_runtime_agnostic() -> None:
    """Bloco opcional Planejamento de Onda: dependencias, arquivos-ima e agnostico."""
    skill_text = _skill_text()
    templates_text = REF_TEMPLATES.read_text(encoding="utf-8")
    lifecycle_text = REF_LIFECYCLE.read_text(encoding="utf-8")
    bundle = _bundle_text()
    bundle_low = bundle.lower()

    # Present in SKILL.md (compact) and templates (full optional block).
    assert "Planejamento de Onda" in skill_text
    assert "## Planejamento de Onda" in templates_text
    assert "opcional" in skill_text.lower()
    assert "opcional" in templates_text.lower()

    # Required fields in the Wave Planning block.
    assert "Bloqueada por" in templates_text
    assert "Desbloqueia" in templates_text
    assert "arquivos-ímã" in bundle_low
    assert "CHANGELOG.md" in templates_text
    assert "critical_paths" in skill_text
    assert "critical_paths" in templates_text
    assert "1 PR" in bundle
    assert "Elegibilidade" in templates_text
    assert "Sim" in templates_text and "Não" in templates_text
    assert "restriç" in templates_text.lower()

    # Grouping guidance in triage-and-lifecycle.md.
    lifecycle_low = lifecycle_text.lower()
    assert "onda" in lifecycle_low
    assert "disjunt" in lifecycle_low
    assert "arquivos-ímã" in lifecycle_low
    assert "critical_paths" in lifecycle_text

    # Strictly runtime-agnostic (case-insensitive check for runtime-coupled terms).
    runtime_coupled = (
        "open" + "bot",
        "openbot-" + "runtime-overlay",
        "manager_" + "memory.md",
        "start_" + "task",
        "cgroup",
        "pids_limit",
    )
    for token in runtime_coupled:
        assert token not in bundle_low, (
            f"runtime-coupled term found in issue-craft bundle: {token!r}"
        )


def _strip_yaml_comment(line: str) -> str:
    """Strip inline YAML comments outside single or double quotes."""
    quote: str | None = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch in ("'", '"'):
            if quote == ch:
                quote = None
            elif quote is None:
                quote = ch
            continue
        if ch == "#" and quote is None and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
    return line.rstrip()


def _parse_yaml_scalar(raw: str) -> YamlValue:
    """Parse a YAML scalar or inline JSON-style string list without PyYAML."""
    value = raw.strip()
    if value == "" or value in ("null", "~"):
        return None
    if value == "true":
        return True
    if value == "false":
        return False
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_inline_list(inner)]
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return bytes(value[1:-1], "utf-8").decode("unicode_escape")
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def _split_inline_list(inner: str) -> list[str]:
    """Split comma-separated items inside `[...]` honoring quotes."""
    items: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for ch in inner:
        if ch in ("'", '"'):
            quote = None if quote == ch else (ch if quote is None else quote)
            buf.append(ch)
        elif ch == "," and quote is None:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        items.append("".join(buf).strip())
    return items


def _preprocess_yaml_lines(text: str) -> list[tuple[int, str]]:
    """Return `(indent, content)` pairs skipping blank and full-line comment entries."""
    result: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]:
            raise AssertionError(f"Tab indentation is not allowed in YAML: {raw_line!r}")
        stripped = _strip_yaml_comment(raw_line)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        result.append((indent, stripped.lstrip(" ")))
    return result


def _parse_block_scalar(raw_lines: list[str], start_idx: int, min_indent: int) -> tuple[str, int]:
    """Consume a YAML literal/folded block scalar (`|` or `>`) starting after header line."""
    collected: list[str] = []
    block_indent: int | None = None
    idx = start_idx
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if not line.strip():
            collected.append("")
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent < min_indent:
            break
        if block_indent is None:
            block_indent = indent
        if indent < block_indent:
            break
        collected.append(line[block_indent:])
        idx += 1
    while collected and collected[-1] == "":
        collected.pop()
    return "\n".join(collected), idx


def _parse_yaml_subset(text: str) -> dict[str, YamlValue]:
    """Deterministically parse the GitHub Issue Forms YAML subset using stdlib only."""
    raw_lines = text.splitlines()

    def next_nonempty(idx: int) -> int | None:
        while idx < len(raw_lines):
            cleaned = _strip_yaml_comment(raw_lines[idx])
            if cleaned.strip():
                return idx
            idx += 1
        return None

    def line_info(idx: int) -> tuple[int, str]:
        cleaned = _strip_yaml_comment(raw_lines[idx])
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        if "\t" in raw_lines[idx][:indent]:
            raise AssertionError(f"Tab indentation is not allowed in YAML: {raw_lines[idx]!r}")
        return indent, cleaned.lstrip(" ")

    def parse_mapping(idx: int, indent: int) -> tuple[dict[str, YamlValue], int]:
        mapping: dict[str, YamlValue] = {}
        while True:
            nxt = next_nonempty(idx)
            if nxt is None:
                return mapping, len(raw_lines)
            cur_indent, content = line_info(nxt)
            if cur_indent < indent or content.startswith("- "):
                return mapping, nxt
            if cur_indent > indent:
                raise AssertionError(
                    f"Unexpected indentation at line {nxt + 1}: {raw_lines[nxt]!r}"
                )
            if ":" not in content:
                raise AssertionError(f"Expected mapping key at line {nxt + 1}: {raw_lines[nxt]!r}")
            key, rest = content.split(":", 1)
            key = key.strip()
            rest = rest.strip()
            if rest in ("|", "|-", ">", ">-"):
                block_text, idx = _parse_block_scalar(raw_lines, nxt + 1, indent + 1)
                mapping[key] = block_text
                continue
            if rest == "":
                child_idx = next_nonempty(nxt + 1)
                if child_idx is None:
                    mapping[key] = None
                    idx = len(raw_lines)
                else:
                    child_indent, child_content = line_info(child_idx)
                    if child_indent <= indent:
                        mapping[key] = None
                        idx = child_idx
                    elif child_content.startswith("- "):
                        seq, idx = parse_sequence(child_idx, child_indent)
                        mapping[key] = seq
                    else:
                        sub, idx = parse_mapping(child_idx, child_indent)
                        mapping[key] = sub
                continue
            mapping[key] = _parse_yaml_scalar(rest)
            idx = nxt + 1

    def parse_sequence(idx: int, indent: int) -> tuple[list[YamlValue], int]:
        items: list[YamlValue] = []
        while True:
            nxt = next_nonempty(idx)
            if nxt is None:
                return items, len(raw_lines)
            cur_indent, content = line_info(nxt)
            if cur_indent < indent or not content.startswith("- "):
                return items, nxt
            if cur_indent > indent:
                raise AssertionError(f"Unexpected sequence indent at line {nxt + 1}")
            after_dash = content[2:].strip()
            if ":" in after_dash and not (after_dash.startswith('"') or after_dash.startswith("'")):
                key, rest = after_dash.split(":", 1)
                key = key.strip()
                rest = rest.strip()
                item_map: dict[str, YamlValue] = {}
                if rest in ("|", "|-", ">", ">-"):
                    block_text, next_i = _parse_block_scalar(raw_lines, nxt + 1, indent + 2)
                    item_map[key] = block_text
                elif rest == "":
                    child_idx = next_nonempty(nxt + 1)
                    if child_idx is None:
                        item_map[key] = None
                        next_i = len(raw_lines)
                    else:
                        child_indent, child_content = line_info(child_idx)
                        if child_indent <= indent + 1:
                            item_map[key] = None
                            next_i = child_idx
                        elif child_content.startswith("- "):
                            seq, next_i = parse_sequence(child_idx, child_indent)
                            item_map[key] = seq
                        else:
                            sub, next_i = parse_mapping(child_idx, child_indent)
                            item_map[key] = sub
                else:
                    item_map[key] = _parse_yaml_scalar(rest)
                    next_i = nxt + 1
                cont_idx = next_nonempty(next_i)
                if cont_idx is not None:
                    cont_indent, cont_content = line_info(cont_idx)
                    if cont_indent > indent and not cont_content.startswith("- "):
                        extra, next_i = parse_mapping(cont_idx, cont_indent)
                        item_map.update(extra)
                items.append(item_map)
                idx = next_i
            else:
                items.append(_parse_yaml_scalar(after_dash))
                idx = nxt + 1

    # Reject tab indentation across entire document early.
    _preprocess_yaml_lines(text)
    first = next_nonempty(0)
    if first is None:
        return {}
    root_indent, _ = line_info(first)
    parsed, _ = parse_mapping(first, root_indent)
    return parsed


def _load_yaml_template(name: str) -> dict[str, YamlValue]:
    path = TEMPLATES_DIR / name
    assert path.is_file(), f"missing GitHub issue template: {path}"
    raw = path.read_bytes()
    assert b"\r\n" not in raw, f"{name} must use LF line endings only"
    return _parse_yaml_subset(raw.decode("utf-8"))


def _load_scaffolder_main() -> ScaffolderMain:
    assert SCAFFOLDER_PATH.is_file(), f"missing scaffolder script: {SCAFFOLDER_PATH}"
    mod_name = "scaffold_issue_templates"
    module = sys.modules.get(mod_name)
    if module is None:
        spec = importlib.util.spec_from_file_location(mod_name, SCAFFOLDER_PATH)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(mod_name, None)
            raise
    entry = getattr(module, "main", None)
    assert callable(entry), "scaffold_issue_templates.py must expose callable main(argv)"

    def _runner(argv: Sequence[str] | None = None) -> int:
        result = entry(argv)
        assert isinstance(result, int)
        return result

    return _runner


def test_pack_github_exact_three_templates_no_braces() -> None:
    """Requisito 4.1: exatamente 3 templates opt-in, zero `{{` e zero URLs/repos fixos."""
    assert TEMPLATES_DIR.is_dir(), f"missing templates dir: {TEMPLATES_DIR}"
    entries = sorted(p.name for p in TEMPLATES_DIR.iterdir())
    assert entries == sorted(EXPECTED_TEMPLATES)

    braces = "{" + "{"
    forbidden_repo = "dominato-labs" + "/" + "kuara"
    for name in EXPECTED_TEMPLATES:
        path = TEMPLATES_DIR / name
        assert path.is_file(), f"template must be a regular file: {path}"
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"{name} must use LF line endings"
        text = raw.decode("utf-8")
        assert braces not in text, f"{name} must not contain template delimiter {braces!r}"
        assert forbidden_repo not in text, f"{name} must not hardcode {forbidden_repo}"
        if name != "config.yml":
            assert "https://github.com/" not in text, f"{name} must not hardcode GitHub URLs"


def test_config_yml_disables_blank_and_has_security_contact() -> None:
    """Requisito 4.3: blank_issues_enabled: false e contact_links para reporte privado."""
    data = _load_yaml_template("config.yml")
    assert data.get("blank_issues_enabled") is False

    links = data.get("contact_links")
    assert isinstance(links, list) and len(links) >= 1
    first = links[0]
    assert isinstance(first, dict)
    name = first.get("name")
    url = first.get("url")
    about = first.get("about")
    assert isinstance(name, str) and name.strip()
    assert url == "https://github.com/<owner>/<repo>/security/advisories/new"
    assert isinstance(about, str) and "SECURITY.md" in about
    assert "privad" in about.lower()


def test_issue_forms_yaml_schema_checkbox_and_llm01() -> None:
    """Requisito 4.4: esquema GitHub Issue Forms valido, checkbox obrigatorio e aviso LLM01."""
    for filename in ("bug_report.yml", "feature_request.yml"):
        data = _load_yaml_template(filename)
        assert isinstance(data.get("name"), str) and str(data["name"]).strip()
        assert isinstance(data.get("description"), str) and str(data["description"]).strip()
        labels = data.get("labels")
        assert isinstance(labels, list) and len(labels) >= 1
        assert all(isinstance(lbl, str) and lbl for lbl in labels)

        body = data.get("body")
        assert isinstance(body, list) and len(body) >= 3

        markdown_blocks: list[str] = []
        interactive_fields: list[dict[str, YamlValue]] = []
        checkbox_fields: list[dict[str, YamlValue]] = []

        for item in body:
            assert isinstance(item, dict)
            item_type = item.get("type")
            attributes = item.get("attributes")
            assert isinstance(item_type, str)
            assert isinstance(attributes, dict)
            if item_type == "markdown":
                val = attributes.get("value")
                assert isinstance(val, str) and val.strip()
                markdown_blocks.append(val)
            else:
                assert item_type in INTERACTIVE_TYPES, f"unexpected type {item_type!r}"
                field_id = item.get("id")
                assert isinstance(field_id, str) and field_id.strip()
                assert isinstance(attributes.get("label"), str)
                validations = item.get("validations")
                if item_type == "checkboxes":
                    checkbox_fields.append(item)
                else:
                    assert isinstance(validations, dict)
                    assert isinstance(validations.get("required"), bool)
                interactive_fields.append(item)

        assert markdown_blocks, f"{filename} needs a markdown advisory block"
        combined_md = "\n".join(markdown_blocks)
        assert "LLM01" in combined_md
        assert "não confiável" in combined_md.lower()
        assert "triagem" in combined_md.lower()

        assert interactive_fields, f"{filename} needs at least one interactive field"
        assert checkbox_fields, f"{filename} needs a checkboxes hygiene confirmation field"
        hygiene_confirmed = False
        for cb in checkbox_fields:
            attrs = cb.get("attributes")
            assert isinstance(attrs, dict)
            options = attrs.get("options")
            assert isinstance(options, list) and len(options) >= 1
            for opt in options:
                assert isinstance(opt, dict)
                label_text = str(opt.get("label", "")).lower()
                if opt.get("required") is True and "pii" in label_text and "segred" in label_text:
                    hygiene_confirmed = True
        assert hygiene_confirmed, f"{filename} must require OSS hygiene checkbox (PII/segredos)"


def test_bug_report_required_fields_and_optional_sha() -> None:
    """Requisito 4.5: bug_report obriga reproducao/atual-esperado/ambiente; SHA opcional."""
    data = _load_yaml_template("bug_report.yml")
    body = data.get("body")
    assert isinstance(body, list)

    fields_by_id: dict[str, dict[str, YamlValue]] = {}
    for item in body:
        assert isinstance(item, dict)
        field_id = item.get("id")
        if isinstance(field_id, str):
            fields_by_id[field_id] = item

    for required_id in ("reproduction_steps", "actual_vs_expected", "environment"):
        assert required_id in fields_by_id, f"missing field {required_id!r} in bug_report.yml"
        validations = fields_by_id[required_id].get("validations")
        assert isinstance(validations, dict) and validations.get("required") is True

    assert "code_evidence" in fields_by_id
    code_validations = fields_by_id["code_evidence"].get("validations")
    assert isinstance(code_validations, dict) and code_validations.get("required") is False
    code_attrs = fields_by_id["code_evidence"].get("attributes")
    assert isinstance(code_attrs, dict)
    combined = f"{code_attrs.get('label', '')} {code_attrs.get('description', '')}".lower()
    assert "sha" in combined
    assert "arquivo:linha" in combined


def test_scaffolder_preserves_existing_files_and_supports_dry_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Requisito 4.2: criacao inicial, --dry-run --json e preservacao sem sobrescrita."""
    main = _load_scaffolder_main()

    # Dry-run creates neither directory nor files.
    rc = main(["--target", str(tmp_path), "--dry-run", "--json"])
    assert rc == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["dry_run"] is True
    assert dry_payload["target_dir"] == ".github/ISSUE_TEMPLATE"
    assert dry_payload["created"] == []
    assert dry_payload["skipped"] == []
    assert sorted(dry_payload["would_create"]) == sorted(EXPECTED_TEMPLATES)
    assert not (tmp_path / ".github").exists()

    # First real run creates all 3 templates.
    rc = main(["--target", str(tmp_path), "--json"])
    assert rc == 0
    create_payload = json.loads(capsys.readouterr().out)
    assert create_payload["dry_run"] is False
    assert sorted(create_payload["created"]) == sorted(EXPECTED_TEMPLATES)
    assert create_payload["skipped"] == []
    assert create_payload["would_create"] == []

    dest_dir = tmp_path / ".github" / "ISSUE_TEMPLATE"
    for name in EXPECTED_TEMPLATES:
        dest = dest_dir / name
        assert dest.is_file()
        assert dest.read_bytes() == (TEMPLATES_DIR / name).read_bytes()

    # Custom config.yml must be preserved on re-run; missing files recreated.
    custom_content = "blank_issues_enabled: true\n# custom local config\n"
    (dest_dir / "config.yml").write_text(custom_content, encoding="utf-8")
    (dest_dir / "bug_report.yml").unlink()

    rc = main(["--target", str(tmp_path), "--json"])
    assert rc == 0
    rerun_payload = json.loads(capsys.readouterr().out)
    assert rerun_payload["created"] == ["bug_report.yml"]
    assert sorted(rerun_payload["skipped"]) == ["config.yml", "feature_request.yml"]
    assert (dest_dir / "config.yml").read_text(encoding="utf-8") == custom_content


def test_scaffolder_repo_substitution_and_validation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Requisito 4.1: --repo valido substitui apenas na copia; --repo invalido falha exit 2."""
    main = _load_scaffolder_main()

    for idx, bad_repo in enumerate(
        ("../evil", "no-slash", "a/b/c", "a/..", "./b", "owner/repo with space")
    ):
        target = tmp_path / f"bad_{idx}"
        target.mkdir()
        rc = main(["--target", str(target), "--repo", bad_repo])
        assert rc == 2, f"expected exit 2 for invalid repo {bad_repo!r}, got {rc}"
        assert not (target / ".github").exists()
    capsys.readouterr()

    canonical_before = (TEMPLATES_DIR / "config.yml").read_text(encoding="utf-8")
    valid_target = tmp_path / "valid"
    valid_target.mkdir()
    rc = main(["--target", str(valid_target), "--repo", "acme/widget", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["repo"] == "acme/widget"

    projected = (valid_target / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(
        encoding="utf-8"
    )
    assert "https://github.com/acme/widget/security/advisories/new" in projected
    assert "<owner>/<repo>" not in projected
    assert (TEMPLATES_DIR / "config.yml").read_text(encoding="utf-8") == canonical_before


def test_scaffolder_invalid_target_and_symlink_containment(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """LLM05 / Seguranca: --target invalido e symlink escape retornam exit 2 sem escrita."""
    main = _load_scaffolder_main()

    missing = tmp_path / "does_not_exist"
    assert main(["--target", str(missing)]) == 2

    regular_file = tmp_path / "plain.txt"
    regular_file.write_text("hi", encoding="utf-8")
    assert main(["--target", str(regular_file)]) == 2

    outside = tmp_path / "outside"
    outside.mkdir()

    # Symlink at .github pointing outside target root.
    repo_gh_link = tmp_path / "repo_gh_link"
    repo_gh_link.mkdir()
    (repo_gh_link / ".github").symlink_to(outside)
    assert main(["--target", str(repo_gh_link)]) == 2
    assert list(outside.iterdir()) == []

    # Symlink at .github/ISSUE_TEMPLATE pointing outside target root.
    repo_tpl_link = tmp_path / "repo_tpl_link"
    (repo_tpl_link / ".github").mkdir(parents=True)
    (repo_tpl_link / ".github" / "ISSUE_TEMPLATE").symlink_to(outside)
    assert main(["--target", str(repo_tpl_link)]) == 2
    assert list(outside.iterdir()) == []

    # Symlink at an individual target file pointing outside target root.
    repo_file_link = tmp_path / "repo_file_link"
    tpl_dir = repo_file_link / ".github" / "ISSUE_TEMPLATE"
    tpl_dir.mkdir(parents=True)
    outside_file = outside / "config.yml"
    outside_file.write_text("original", encoding="utf-8")
    (tpl_dir / "config.yml").symlink_to(outside_file)
    assert main(["--target", str(repo_file_link)]) == 2
    assert outside_file.read_text(encoding="utf-8") == "original"
    assert not (tpl_dir / "bug_report.yml").exists()

    # Symlink at target itself must also fail closed.
    target_link = tmp_path / "target_link"
    target_link.symlink_to(outside)
    assert main(["--target", str(target_link)]) == 2
    assert [p.name for p in outside.iterdir()] == ["config.yml"]
    capsys.readouterr()
