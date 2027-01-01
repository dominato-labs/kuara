"""Deterministic offline skill-trigger and rule-obedience evaluator (stdlib only)."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SKILLS_DIR = REPO_ROOT / "plugin" / "skills"
DEFAULT_CASES_PATH = Path(__file__).resolve().with_name("cases.json")

NEGATIVE_DESC_RE = re.compile(
    r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b",
    re.IGNORECASE,
)
NEGATIVE_BODY_HEADING_RE = re.compile(
    r"^##\s+.*(?:quando\s+n[aã]o\s+usar|n[aã]o\s+use\s+quando|fora\s+de\s+escopo|quando\s+n[aã]o\s+aplicar)",
    re.IGNORECASE,
)
MD_LINK_TARGET_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
TOKEN_RE = re.compile(r"[a-z0-9_@.-]{2,}")

STOPWORDS = frozenset(
    {
        "ao",
        "aos",
        "apenas",
        "aplica",
        "apos",
        "antes",
        "as",
        "ate",
        "com",
        "como",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "em",
        "entre",
        "escopo",
        "essa",
        "esse",
        "esta",
        "este",
        "evite",
        "exceto",
        "exclui",
        "fora",
        "isso",
        "isto",
        "mais",
        "md",
        "menos",
        "na",
        "nao",
        "nas",
        "nem",
        "no",
        "nos",
        "onde",
        "os",
        "ou",
        "para",
        "pela",
        "pelas",
        "pelo",
        "pelos",
        "por",
        "quando",
        "que",
        "sao",
        "se",
        "sem",
        "ser",
        "seu",
        "seus",
        "skill",
        "skill.md",
        "skills",
        "sobre",
        "somente",
        "sua",
        "suas",
        "ter",
        "um",
        "uma",
        "umas",
        "uns",
        "usar",
        "use",
        "via",
    }
)


@dataclass(frozen=True, slots=True)
class SkillDocument:
    slug: str
    name: str
    description: str
    positive_description: str
    negative_description: str
    positive_body: str
    negative_body: str


@dataclass(frozen=True, slots=True)
class SkillCase:
    slug: str
    positive_prompts: tuple[str, ...]
    negative_prompts: tuple[str, ...]
    expected_signals: tuple[str, ...]
    negative_signals: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuleObedienceCase:
    case_id: str
    rule_file: str
    required_markers: tuple[str, ...]
    forbidden_markers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EvalCatalog:
    version: str
    skills: dict[str, SkillCase]
    rule_obedience: tuple[RuleObedienceCase, ...]


@dataclass(frozen=True, slots=True)
class TriggerEvaluation:
    slug: str
    prompt: str
    triggered: bool
    score: float
    positive_score: float
    negative_penalty: float
    matched_positive: tuple[str, ...]
    matched_negative: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CaseEvaluation:
    slug: str
    prompt: str
    expected_trigger: bool
    evaluation: TriggerEvaluation
    passed: bool


@dataclass(frozen=True, slots=True)
class SuiteEvaluationResult:
    total_skills: int
    total_cases: int
    true_positives: int
    false_negatives: int
    true_negatives: int
    false_positives: int
    precision: float
    recall: float
    evaluations: tuple[CaseEvaluation, ...]
    failures: tuple[CaseEvaluation, ...]


def fold_text(text: str) -> str:
    """Lowercase and strip combining accents for deterministic PT-BR matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.lower().split())


def _stem_token(token: str) -> str:
    """Lightweight deterministic PT-BR/EN suffix normalizer for tokens >= 5 chars."""
    if len(token) < 5 or any(ch.isdigit() for ch in token):
        return token
    for suffix, repl in (
        ("acoes", "acao"),
        ("icoes", "icao"),
        ("ais", "al"),
        ("mente", ""),
        ("ando", ""),
        ("endo", ""),
        ("indo", ""),
        ("ados", ""),
        ("adas", ""),
        ("idos", ""),
        ("idas", ""),
        ("ado", ""),
        ("ada", ""),
        ("ido", ""),
        ("ida", ""),
        ("ar", ""),
        ("er", ""),
        ("ir", ""),
        ("es", ""),
        ("os", ""),
        ("as", ""),
    ):
        if token.endswith(suffix) and len(token) - len(suffix) + len(repl) >= 4:
            return token[: len(token) - len(suffix)] + repl
    if token.endswith(("a", "e", "o", "s")) and len(token) - 1 >= 4:
        return token[:-1]
    return token


def tokenize(text: str) -> frozenset[str]:
    """Extract normalized stemmed domain tokens, expanding hyphenated/underscored parts."""
    folded = fold_text(text)
    tokens: set[str] = set()
    for raw in TOKEN_RE.findall(folded):
        cleaned = raw.strip(".-_")
        if len(cleaned) < 2 or cleaned in STOPWORDS:
            continue
        tokens.add(_stem_token(cleaned))
        if "-" in cleaned or "_" in cleaned:
            for part in re.split(r"[-_]+", cleaned):
                part_clean = part.strip(".")
                if len(part_clean) >= 2 and part_clean not in STOPWORDS:
                    tokens.add(_stem_token(part_clean))
    return frozenset(tokens)


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        end = next(idx for idx in range(1, len(lines)) if lines[idx].strip() == "---")
    except StopIteration:
        return {}, text
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, val = line.split(":", 1)
            meta[key.strip()] = val.strip().strip("\"'")
    body = "\n".join(lines[end + 1 :])
    return meta, body


def _split_body_sections(body: str) -> tuple[str, str]:
    positive_lines: list[str] = []
    negative_lines: list[str] = []
    in_negative = False
    in_fence = False

    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and stripped.startswith("## "):
            in_negative = bool(NEGATIVE_BODY_HEADING_RE.match(stripped))
        if in_negative:
            cleaned = MD_LINK_TARGET_RE.sub(r"\1", line)
            negative_lines.append(cleaned)
        else:
            positive_lines.append(line)

    return "\n".join(positive_lines).strip(), "\n".join(negative_lines).strip()


def parse_skill_document(skill_md_path: Path) -> SkillDocument:
    """Parse a SKILL.md into positive and negative frontmatter/body clauses."""
    raw = skill_md_path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw)
    slug = skill_md_path.parent.name
    name = meta.get("name", slug)
    description = meta.get("description", "")

    neg_match = NEGATIVE_DESC_RE.search(description)
    if neg_match is not None:
        positive_description = description[: neg_match.start()].strip()
        negative_description = description[neg_match.start() :].strip()
    else:
        positive_description = description.strip()
        negative_description = ""

    positive_body, negative_body = _split_body_sections(body)
    return SkillDocument(
        slug=slug,
        name=name,
        description=description,
        positive_description=positive_description,
        negative_description=negative_description,
        positive_body=positive_body,
        negative_body=negative_body,
    )


def _as_str_tuple(raw: object, context: str) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise ValueError(f"{context} must be a list of strings")
    items = cast(list[object], raw)
    result: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{context} entries must be non-empty strings")
        result.append(item)
    return tuple(result)


def load_cases(cases_path: Path = DEFAULT_CASES_PATH) -> EvalCatalog:
    """Load and validate the offline skill evaluation catalog."""
    raw_obj = cast(object, json.loads(cases_path.read_text(encoding="utf-8")))
    if not isinstance(raw_obj, dict):
        raise ValueError("cases.json root must be a JSON object")
    root = cast(dict[str, object], raw_obj)
    version = root.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError("cases.json must declare string `version`")

    raw_skills = root.get("skills")
    if not isinstance(raw_skills, dict):
        raise ValueError("cases.json must declare object `skills`")
    skills: dict[str, SkillCase] = {}
    for slug, entry in cast(dict[str, object], raw_skills).items():
        if not isinstance(entry, dict):
            raise ValueError(f"skills.{slug} must be an object")
        entry_dict = cast(dict[str, object], entry)
        skills[slug] = SkillCase(
            slug=slug,
            positive_prompts=_as_str_tuple(
                entry_dict.get("positive_prompts"), f"skills.{slug}.positive_prompts"
            ),
            negative_prompts=_as_str_tuple(
                entry_dict.get("negative_prompts"), f"skills.{slug}.negative_prompts"
            ),
            expected_signals=_as_str_tuple(
                entry_dict.get("expected_signals"), f"skills.{slug}.expected_signals"
            ),
            negative_signals=_as_str_tuple(
                entry_dict.get("negative_signals"), f"skills.{slug}.negative_signals"
            ),
        )

    raw_obed = root.get("rule_obedience")
    if not isinstance(raw_obed, list):
        raise ValueError("cases.json must declare list `rule_obedience`")
    obedience: list[RuleObedienceCase] = []
    for idx, item in enumerate(cast(list[object], raw_obed)):
        if not isinstance(item, dict):
            raise ValueError(f"rule_obedience[{idx}] must be an object")
        item_dict = cast(dict[str, object], item)
        case_id = item_dict.get("id")
        rule_file = item_dict.get("rule_file")
        if not isinstance(case_id, str) or not isinstance(rule_file, str):
            raise ValueError(f"rule_obedience[{idx}] requires string `id` and `rule_file`")
        obedience.append(
            RuleObedienceCase(
                case_id=case_id,
                rule_file=rule_file,
                required_markers=_as_str_tuple(
                    item_dict.get("required_markers"),
                    f"rule_obedience[{idx}].required_markers",
                ),
                forbidden_markers=_as_str_tuple(
                    item_dict.get("forbidden_markers"),
                    f"rule_obedience[{idx}].forbidden_markers",
                ),
            )
        )

    return EvalCatalog(version=version, skills=skills, rule_obedience=tuple(obedience))


def _signal_matches(signal: str, prompt_folded: str, prompt_tokens: frozenset[str]) -> bool:
    sig_folded = fold_text(signal)
    if not sig_folded:
        return False
    if sig_folded in prompt_folded:
        return True
    sig_tokens = tokenize(signal)
    return bool(sig_tokens) and sig_tokens.issubset(prompt_tokens)


def evaluate_skill_trigger(
    prompt: str,
    skill: SkillDocument,
    *,
    expected_signals: Sequence[str] = (),
    negative_signals: Sequence[str] = (),
    threshold: float = 0.25,
) -> TriggerEvaluation:
    """Evaluate deterministically whether `prompt` triggers `skill` vs. its negative boundary."""
    prompt_folded = fold_text(prompt)
    prompt_tokens = tokenize(prompt)

    slug_tokens = tokenize(skill.slug)
    pos_desc_tokens = tokenize(skill.positive_description)
    pos_body_tokens = tokenize(skill.positive_body) - pos_desc_tokens
    neg_desc_tokens = tokenize(skill.negative_description) - pos_desc_tokens - slug_tokens
    neg_body_tokens = (
        tokenize(skill.negative_body) - pos_desc_tokens - slug_tokens - neg_desc_tokens
    )

    matched_pos: list[str] = []
    matched_neg: list[str] = []
    pos_score = 0.0
    neg_penalty = 0.0

    for tok in sorted(prompt_tokens & slug_tokens):
        pos_score += 0.25
        matched_pos.append(f"slug:{tok}")
    for tok in sorted(prompt_tokens & pos_desc_tokens):
        pos_score += 0.22
        matched_pos.append(f"desc:{tok}")
    for tok in sorted(prompt_tokens & pos_body_tokens):
        pos_score += 0.08
        matched_pos.append(f"body:{tok}")

    for sig in expected_signals:
        if _signal_matches(sig, prompt_folded, prompt_tokens):
            pos_score += 0.30
            matched_pos.append(f"signal:{sig}")

    for tok in sorted(prompt_tokens & neg_desc_tokens):
        neg_penalty += 0.30
        matched_neg.append(f"neg_desc:{tok}")
    for tok in sorted(prompt_tokens & neg_body_tokens):
        neg_penalty += 0.18
        matched_neg.append(f"neg_body:{tok}")

    for nsig in negative_signals:
        if _signal_matches(nsig, prompt_folded, prompt_tokens):
            neg_penalty += 0.40
            matched_neg.append(f"neg_signal:{nsig}")

    pos_rounded = round(pos_score, 4)
    neg_rounded = round(neg_penalty, 4)
    net_score = round(pos_rounded - neg_rounded, 4)
    triggered = net_score >= threshold and pos_rounded > neg_rounded

    return TriggerEvaluation(
        slug=skill.slug,
        prompt=prompt,
        triggered=triggered,
        score=net_score,
        positive_score=pos_rounded,
        negative_penalty=neg_rounded,
        matched_positive=tuple(matched_pos),
        matched_negative=tuple(matched_neg),
    )


def evaluate_all_skills(
    cases_path: Path = DEFAULT_CASES_PATH,
    skills_dir: Path = DEFAULT_SKILLS_DIR,
) -> SuiteEvaluationResult:
    """Evaluate all positive and negative trigger cases across all skills offline."""
    catalog = load_cases(cases_path)
    evaluations: list[CaseEvaluation] = []
    tp = 0
    fn = 0
    tn = 0
    fp = 0

    for slug in sorted(catalog.skills):
        case = catalog.skills[slug]
        doc = parse_skill_document(skills_dir / slug / "SKILL.md")

        for prompt in case.positive_prompts:
            res = evaluate_skill_trigger(
                prompt,
                doc,
                expected_signals=case.expected_signals,
                negative_signals=case.negative_signals,
            )
            passed = res.triggered is True
            if passed:
                tp += 1
            else:
                fn += 1
            evaluations.append(
                CaseEvaluation(
                    slug=slug,
                    prompt=prompt,
                    expected_trigger=True,
                    evaluation=res,
                    passed=passed,
                )
            )

        for prompt in case.negative_prompts:
            res = evaluate_skill_trigger(
                prompt,
                doc,
                expected_signals=case.expected_signals,
                negative_signals=case.negative_signals,
            )
            passed = res.triggered is False
            if passed:
                tn += 1
            else:
                fp += 1
            evaluations.append(
                CaseEvaluation(
                    slug=slug,
                    prompt=prompt,
                    expected_trigger=False,
                    evaluation=res,
                    passed=passed,
                )
            )

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    failures = tuple(item for item in evaluations if not item.passed)

    return SuiteEvaluationResult(
        total_skills=len(catalog.skills),
        total_cases=len(evaluations),
        true_positives=tp,
        false_negatives=fn,
        true_negatives=tn,
        false_positives=fp,
        precision=round(precision, 4),
        recall=round(recall, 4),
        evaluations=tuple(evaluations),
        failures=failures,
    )


def export_promptfoo_config(cases_path: Path = DEFAULT_CASES_PATH) -> dict[str, object]:
    """Export cases.json into a promptfoo / agent-skills-eval compatible dictionary."""
    catalog = load_cases(cases_path)
    tests: list[dict[str, object]] = []

    for slug in sorted(catalog.skills):
        case = catalog.skills[slug]
        for idx, prompt in enumerate(case.positive_prompts, start=1):
            tests.append(
                {
                    "description": f"{slug} [positive #{idx}]",
                    "vars": {
                        "skill": slug,
                        "prompt": prompt,
                        "expected_trigger": True,
                        "expected_signals": list(case.expected_signals),
                    },
                    "assert": [
                        {
                            "type": "llm-rubric",
                            "value": (
                                f"The assistant SHOULD activate skill '{slug}' for this prompt. "
                                f"Expected signals: {', '.join(case.expected_signals)}."
                            ),
                        }
                    ],
                }
            )
        for idx, prompt in enumerate(case.negative_prompts, start=1):
            tests.append(
                {
                    "description": f"{slug} [negative #{idx}]",
                    "vars": {
                        "skill": slug,
                        "prompt": prompt,
                        "expected_trigger": False,
                        "negative_signals": list(case.negative_signals),
                    },
                    "assert": [
                        {
                            "type": "llm-rubric",
                            "value": (
                                f"The assistant MUST NOT activate skill '{slug}' "
                                "(respecting CTX-02 negative boundary: "
                                f"{', '.join(case.negative_signals)})."
                            ),
                        }
                    ],
                }
            )

    return {
        "description": "Kuara deterministic & empirical skill trigger suite (55 skills, CTX-04)",
        "prompts": [
            "Decide whether Kuara skill '{{skill}}' applies to the user request: {{prompt}}"
        ],
        "tests": tests,
    }
