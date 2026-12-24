"""EXP-4: Shared Canonical Taxonomy Registry & Pluggable Storage Backend.

Decouples the logical taxonomy model (concepts, entity types, typed relationships,
contextual alias gates, clause-scoped extraction, and composite rules) from physical
storage (FileBackedTaxonomyBackend in EXP-4, RelationalDbTaxonomyBackend in EXP-2).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from app.core.constants import SkillCategory

TAXONOMY_DATA_PATH = Path(__file__).with_name("taxonomy_data.json")
CANONICAL_CATEGORIES: frozenset[str] = frozenset(c.value for c in SkillCategory)

RAW_CATEGORY_ALIASES: dict[str, str] = {
    "programming": SkillCategory.PROGRAMMING_LANGUAGE.value,
    "soft_skills": SkillCategory.SOFT_SKILL.value,
    "data": SkillCategory.DATA_SCIENCE.value,
    "engineering": SkillCategory.DOMAIN_KNOWLEDGE.value,
    "web_development": SkillCategory.FRAMEWORK.value,
    "cloud_devops": SkillCategory.DEVOPS.value,
    "business": SkillCategory.DOMAIN_KNOWLEDGE.value,
    "design": SkillCategory.DOMAIN_KNOWLEDGE.value,
    "security": SkillCategory.DOMAIN_KNOWLEDGE.value,
}


@dataclass(frozen=True)
class SkillConcept:
    name: str
    category: str
    description: str
    entity_type: str = "skill"
    is_composite: bool = False
    is_verified: bool = True
    provenance: str = "UNVERIFIED_MANUAL_CURATION"
    components: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkillAliasSpec:
    alias: str
    canonical: str
    rel_type: str
    context_rule: str
    auto_credit: bool = True


@dataclass(frozen=True)
class SkillRelationSpec:
    source: str
    target: str
    rel_type: str
    weight: float = 0.0
    auto_credit: bool = False


@dataclass(frozen=True)
class TaxonomySnapshot:
    version: str
    version_hash: str
    concepts: tuple[SkillConcept, ...]
    aliases: tuple[SkillAliasSpec, ...]
    relations: tuple[SkillRelationSpec, ...]
    career_rules: dict[str, dict[str, Any]]
    qualifications: tuple[dict[str, Any], ...] = field(default_factory=tuple)


class TaxonomyBackend(Protocol):
    """Physical storage abstraction for loading canonical taxonomy snapshots."""

    def load(self) -> TaxonomySnapshot: ...


class FileBackedTaxonomyBackend:
    """Loads versioned curated taxonomy data from declarative JSON."""

    def __init__(self, path: Path = TAXONOMY_DATA_PATH) -> None:
        self.path = path

    def load(self) -> TaxonomySnapshot:
        raw_bytes = self.path.read_bytes()
        data = json.loads(raw_bytes.decode("utf-8"))
        concepts = [
            SkillConcept(
                name=c["name"],
                category=c["category"],
                description=c.get("description", ""),
                entity_type=c.get("entity_type", "skill"),
                is_composite=bool(c.get("is_composite", False)),
                is_verified=bool(c.get("is_verified", True)),
                provenance=c.get("provenance", "UNVERIFIED_MANUAL_CURATION"),
            )
            for c in data["canonical_skills"]
        ]
        for sc in data.get("showcase_composites", []):
            comp_str = ", ".join(sc.get("components", []))
            concepts.append(
                SkillConcept(
                    name=sc["name"],
                    category=sc["category"],
                    description=f"Showcase composite concept ({comp_str})",
                    entity_type=sc.get("entity_type", "composite"),
                    is_composite=bool(sc.get("is_composite", False)),
                    is_verified=True,
                    provenance="UNVERIFIED_MANUAL_CURATION",
                    components=tuple(sc.get("components", [])),
                )
            )
        aliases = tuple(
            SkillAliasSpec(
                alias=a["alias"],
                canonical=a["canonical"],
                rel_type=a["rel_type"],
                context_rule=a["context_rule"],
                auto_credit=bool(a.get("auto_credit", True)),
            )
            for a in data.get("aliases", [])
        )
        relations = tuple(
            SkillRelationSpec(
                source=r["source"],
                target=r["target"],
                rel_type=r["rel_type"],
                weight=float(r.get("weight", 0.0)),
                auto_credit=bool(r.get("auto_credit", False)),
            )
            for r in data.get("relations", [])
        )
        return TaxonomySnapshot(
            version=data.get("taxonomy_version", "1.0.0"),
            version_hash=hashlib.sha256(raw_bytes).hexdigest(),
            concepts=tuple(concepts),
            aliases=aliases,
            relations=relations,
            career_rules=dict(data.get("career_requirement_rules", {})),
            qualifications=tuple(data.get("qualifications", [])),
        )


_CLAUSE_SPLIT_RE = re.compile(r"(?:\n+|(?<=[^0-9])\.(?=\s|$)(?!\s+[Ii][Nn]\b)|;)")
_EXCLUDED_CLAUSE_RE = re.compile(
    r"(?:"
    r"\bno\s+(?:prior\s+)?(?:hands[- ]on\s+)?experience\s+(?:with|in)\b"
    r"|\bnot\s+familiar\s+with\b"
    r"|\bno\s+knowledge\s+of\b"
    r"|\black(?:s|ing)?\s+(?:experience|knowledge)\s+(?:with|in)\b"
    r"|\bwithout\s+knowing\b"
    r"|\b(?:have\s+not|haven't|never)\s+used\b"
    r"|\bfamiliar\s+only\s+with\b"
    r"|\b(?:plan|planning|hope|hoping|aim|aiming|looking|eager|want|wish)\s+to\s+"
    r"(?:learn|study|explore|master)\b"
    r"|\b(?:learning\s+plan|future\s+(?:goals?|interests?)|target\s+(?:role|job\s+description)"
    r"|job\s+description(?:\s+keywords|\s+requirements)?|jd(?:\s+keywords|\s+requirements)?)\s*:"
    r")",
    re.IGNORECASE,
)


SKILLS_LINE_RE = re.compile(
    r"^\s*(?:core\s+|technical\s+|programming\s+|relevant\s+|other\s+)?"
    r"(?:skills|languages|technologies|tools(?:\s*&\s*databases)?|frameworks|"
    r"stack|tech\s+stack|core\s+cs|domains|databases|coursework(?:\s+topics)?|"
    r"relevant\s+coursework|courses|developer\s+tools|key\s+subjects|core\s+cs\s+concepts|ai\s*&\s*algorithms)\s*(?::\s*(.*))?$",
    re.IGNORECASE,
)


def allowed_skill_lines(text: str) -> list[str]:
    """Keep exclusion scope across wrapped lists until a new label or sentence."""
    result = []
    excluded = False
    for line in text.splitlines():
        line = line.strip()
        if (
            not line
            or SKILLS_LINE_RE.match(line)
            or ":" in line
            or re.match(
                r"^(?:skills|technical skills|projects|education|experience|"
                r"built|used|developed|implemented)\b",
                line,
                re.I,
            )
        ):
            excluded = False
        for clause in re.split(
            r"(?<=[a-z])\.\s+(?!in\b)|;(?=\s*(?:not |no |planning |used |built ))", line, flags=re.I
        ):
            exclusion = _EXCLUDED_CLAUSE_RE.search(clause)
            if exclusion:
                prefix = clause[: exclusion.start()].rstrip()
                if not excluded and prefix.endswith((",", ";", "|")):
                    result.append(prefix[:-1].strip())
                excluded = clause.rstrip().endswith((":", ",", "with", "learn"))
                continue
            if not excluded:
                result.append(clause.strip())
    return result


_ACADEMIC_TITLE = re.compile(
    r"\b(?:[bm]\.?(?:tech|e|sc|ba|ca)|ph\.?d|master|bachelor|doctor)\b", re.I
)


_CONTEXT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "data": (
        "python",
        "sql",
        "etl",
        "pipeline",
        "pipelines",
        "hadoop",
        "kafka",
        "airflow",
        "databricks",
        "pandas",
        "statistics",
        "analytics",
        "ml",
        "spark",
        "warehouse",
        "orchestrator",
    ),
    "web": (
        "html",
        "css",
        "javascript",
        "typescript",
        "react",
        "vue",
        "angular",
        "next.js",
        "node.js",
        "frontend",
        "backend",
        "api",
        "rest",
    ),
    "cloud": (
        "aws",
        "azure",
        "gcp",
        "google cloud",
        "kubernetes",
        "k8s",
        "docker",
        "terraform",
        "devops",
        "cluster",
        "chart",
    ),
    "ml": (
        "python",
        "pytorch",
        "tensorflow",
        "scikit",
        "deep learning",
        "nlp",
        "ml",
        "ai",
        "model",
        "neural",
        "flax",
        "jax",
        "rl",
    ),
    "security": (
        "security",
        "soc",
        "cybersecurity",
        "incident",
        "threat",
        "siem",
        "vulnerability",
        "pentest",
        "firewall",
        "vapt",
    ),
    "marketing": (
        "marketing",
        "seo",
        "sem",
        "ads",
        "analytics",
        "conversion",
        "campaign",
        "email",
        "content",
    ),
    "mobile": (
        "ios",
        "android",
        "flutter",
        "react native",
        "mobile",
        "app store",
        "swift",
        "kotlin",
    ),
    "design": (
        "ui",
        "ux",
        "figma",
        "wireframe",
        "prototype",
        "design",
        "wcag",
        "accessibility",
        "a11y",
    ),
    "network": ("tcp/ip", "dns", "vpc", "firewall", "cisco", "subnet", "routing", "osi", "cidr"),
    "finance": (
        "terminal",
        "equity",
        "fixed income",
        "trading",
        "quant",
        "portfolio",
        "financial",
        "valuation",
    ),
    "robotics": (
        "robotics",
        "ros",
        "lidar",
        "odometry",
        "sensor fusion",
        "physics",
        "gazebo",
        "mujoco",
        "control systems",
    ),
}

_AMBIGUOUS_CANONICAL_GATES: dict[str, str] = {
    "c": "c_guarded",
    "go": "go_guarded",
    "r": "r_guarded",
    "helm": "helm_guarded",
    "apache spark": "spark_guarded",
    "microsoft excel": "excel_guarded",
    "computer networking": "network_guarded",
    "bloomberg terminal": "bloomberg_guarded",
    "information security": "explicit_phrase_only",
    "technical editing": "explicit_phrase_only",
    "digital forensics": "explicit_phrase_only",
    "social media marketing": "explicit_phrase_only",
    "cloud cost optimization (finops)": "explicit_phrase_only",
    "web accessibility (wcag)": "explicit_phrase_only",
    "android development": "android_dev_context",
    "ios development": "ios_apple_context",
    "dbt": "uppercase_or_data",
    "jax": "uppercase_or_ml",
    "slam": "uppercase_or_robotics",
    "research methodology": "explicit_phrase_only",
    "research": "research_guarded",
}

_LIST_LINE_RE = re.compile(
    r"^(?:core\s+|technical\s+|programming\s+|relevant\s+|other\s+)?"
    r"(?:skills|languages|technologies|tools(?:\s*&\s*databases)?|frameworks|"
    r"stack|tech\s+stack|core\s+cs|domains|databases|coursework(?:\s+topics)?)\s*:",
    re.IGNORECASE,
)


_EXCEL_PREP_RE = re.compile(r"^\s+(?:at|in|on|with|within)\b", re.IGNORECASE)
_C_BAD_BEFORE_RE = re.compile(
    r"(?:vitamin|grade|section|class|type|usb|schedule|category|part|level|plan|block|"
    r"appendix|clause|figure|table|option|room|group|tier|series|d\.)\s+$"
    r"|(?:usb-)$"
    r"|(?:\b[A-Z]\.\s+)$",
    re.IGNORECASE,
)
_C_BAD_AFTER_RE = re.compile(
    r"^(?:\.\s*[A-Z]|\.[Vv]\.?|\.[Ee]\.[Oo]\.?|\.[Tt]\.[Oo]\.?|\.[Ff]\.[Oo]\.?|-suite|&[a-zA-Z])"
    r"|^\s+(?:section|level|vitamin|grade|suite|student|club|council|wellness|lab\s+review)\b",
    re.IGNORECASE,
)
_C_EXPLICIT_BEFORE_RE = re.compile(r"(?:\bansi|\bin|\busing|\blanguage)\s+$", re.IGNORECASE)
_C_EXPLICIT_AFTER_RE = re.compile(
    r"^\s+(?:language|programming|compiler|code|99|11|17)\b", re.IGNORECASE
)
_C_TECH_KEYWORDS: tuple[str, ...] = (
    "c++",
    "c#",
    "python",
    "java",
    "javascript",
    "rust",
    "golang",
    "linux",
    "posix",
    "gcc",
    "clang",
    "embedded",
    "pointers",
    "memory",
    "compiler",
    "kernel",
    "socket",
    "systems",
    "algorithms",
    "data structures",
    "programming",
    "microcontroller",
    "stm32",
    "arduino",
    "threads",
    "makefile",
    "firmware",
    "interrupt",
    "scheduler",
    "simulator",
    "operating systems",
    "sql",
)
_INITIAL_BEFORE_RE = re.compile(r"\b[A-Z]\.\s+$")
_INITIAL_AFTER_RE = re.compile(r"^\.\s+[A-Z]")
_GO_VERB_RE = re.compile(
    r"(?:let'?s|ready\s+to|want\s+to|plan\s+to|plans\s+to|have\s+to|need\s+to|going\s+to|can|will|to)\s+$",
    re.IGNORECASE,
)
_GO_AFTER_RE = re.compile(
    r"^\s+(?:far|ahead|beyond|into|through|over|on|up|down|out|for|build|create|work|team)\b",
    re.IGNORECASE,
)
_R_AND_D_RE = re.compile(r"^\s*&\s*d\b", re.IGNORECASE)
_R_GRADE_RE = re.compile(r"\b(?:grade|level|part|plan|option|section|vitamin)\s+$", re.IGNORECASE)
_RESEARCH_BAD_AFTER_RE = re.compile(r"^\s+(?:career|roles?|opportunities|goals?)\b", re.IGNORECASE)
_HELM_PREP_RE = re.compile(r"(?:at\s+the|taking\s+the|to\s+the|the)\s+$", re.IGNORECASE)
_NET_PREP_RE = re.compile(
    r"\b(?:social|professional|campus|student|business|annual|alumni|career)\s+$",
    re.IGNORECASE,
)
_BLOOMBERG_AFTER_RE = re.compile(r"^\s+(?:news|media|daily|article|tv|radio)\b", re.IGNORECASE)


@lru_cache(maxsize=64)
def _compile_keyword_patterns(keys: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(rf"(?<![\w+#.]){re.escape(kw)}(?![\w+#.])") for kw in keys)


def _has_any_keyword(text_cf: str, keys: tuple[str, ...]) -> bool:
    return any(pat.search(text_cf) is not None for pat in _compile_keyword_patterns(keys))


@lru_cache(maxsize=1024)
def _compile_surface_pattern(surface: str, rule: str) -> re.Pattern[str]:
    flags = (
        0
        if rule
        in {
            "c_guarded",
            "go_guarded",
            "r_guarded",
            "helm_guarded",
            "os_guarded",
            "dbms_guarded",
            "erd_guarded",
        }
        else re.IGNORECASE
    )
    extra = r"(?!\s*script)" if surface.casefold() == "java" else ""
    return re.compile(rf"(?<![\w+#.]){re.escape(surface)}(?![\w+#]){extra}", flags)


@lru_cache(maxsize=128)
def _compile_qual_pattern(pat: str) -> re.Pattern[str]:
    return re.compile(pat)


def _skill_context(token: str, clause: str, start: int, end: int) -> bool | None:
    """Return a local decision, or defer to the usual taxonomy rule."""
    before = clause[max(0, start - 80) : start]
    after = clause[end : end + 55]
    # A rejected long alias must not re-enter as a shorter match.
    prefix = re.sub(r"\b(?:ms|microsoft)\s+$", "", before, flags=re.I)
    if re.search(
        r"\b(?:no|without|lack of|interested in|learning|learn|course in|training in|"
        r"plan to study|want to study|course\s*:|degree in|introduction to|seeking a|"
        r"no (?:prior )?(?:experience|proficiency)(?: with| in)?|"
        r"(?:never|not|without|avoid|no (?:prior )?experience) "
        r"(?:using|used|utilized|utilised|worked with))\s*$",
        prefix,
        re.I,
    ) or re.match(r"\s+(?:certification pending|is required|is preferred|course\b)", after, re.I):
        return False
    if token == "project management":
        return None
    if re.match(r"\s+(?:academy|institute|university|school|college)\b", after, re.I):
        return False
    if re.search(r"\b(?:using|used|utilized|utilised|worked with)\s*$", prefix, re.I):
        return True
    if re.search(r"\b(?:us|we|i|to|they|can|will|you)\s*$", before, re.I):
        return False
    if token != "excel" or re.search(r"\b(?:ms|microsoft)\s*$", before, re.I):
        return True
    if _EXCEL_PREP_RE.match(after):
        return False
    if (
        re.search(
            r"\b(?:word|powerpoint|outlook|(?:ms|microsoft) office)\b",
            before[-55:] + " " + after,
            re.I,
        )
        or re.search(r"\b(?:advanced|proficient in)\s*$", before, re.I)
        or re.match(r"\s+(?:dashboards?|formulas?|macros?|spreadsheets?)\b", after, re.I)
        or re.search(r"^\s*(?:tools|skills)\s*:", before, re.I)
        or (before.rstrip().endswith("|") and (not after.strip() or after.lstrip().startswith("|")))
        or clause.strip().casefold() == "excel"
    ):
        return True
    return None


def _clause_passes_gate(
    term: str,
    rule_name: str,
    matched_token: str,
    clause_text: str,
    clause_end: int,
    clause_start: int,
    full_doc_cf: str,
) -> bool:
    clause_cf = clause_text.casefold()
    is_list_line = bool(_LIST_LINE_RE.match(clause_text.strip()))
    after = clause_text[clause_end : clause_end + 18]
    before = clause_text[max(0, clause_start - 20) : clause_start]

    token = matched_token.casefold()
    if token in {"excel", "ms excel", "microsoft excel", "project management"}:
        decision = _skill_context(token, clause_text, clause_start, clause_end)
        if decision is not None:
            return decision
    if rule_name == "unconditional":
        return True
    if rule_name == "explicit_phrase_only":
        return matched_token.casefold() == term.casefold()
    if rule_name == "excel_guarded":
        if "microsoft" in before.casefold():
            return True
        if matched_token != "Excel":
            return False
        if _EXCEL_PREP_RE.match(after):
            return False
        return is_list_line or _has_any_keyword(
            full_doc_cf,
            (
                "spreadsheet",
                "tableau",
                "power bi",
                "financial",
                "accounting",
                "vba",
                "pivot",
                "sql",
            ),
        )
    if rule_name == "c_guarded":
        if matched_token != "C":
            return False
        # Reject single-letter name initials ("A. C.", "C. Verma"), USB-C, Vitamin C, C.V., D.C.
        if _C_BAD_BEFORE_RE.search(before) or _C_BAD_AFTER_RE.search(after):
            return False
        if (
            after.startswith(".")
            and not _C_EXPLICIT_BEFORE_RE.search(before)
            and re.match(r"^\.\s+[A-Z]", after)
        ):
            # Reject "C. Something" initials unless preceded by an explicit programming phrase.
            return False
        if (
            is_list_line
            or _C_EXPLICIT_BEFORE_RE.search(before)
            or _C_EXPLICIT_AFTER_RE.search(after)
        ):
            return True
        return _has_any_keyword(clause_cf, _C_TECH_KEYWORDS)
    if rule_name == "os_guarded":
        if matched_token != "OS":
            return False
        return is_list_line or _has_any_keyword(
            clause_cf,
            (
                "linux",
                "windows",
                "unix",
                "kernel",
                "cpu",
                "scheduling",
                "process",
                "thread",
                "simulator",
                "memory",
                "systems",
            ),
        )
    if rule_name == "dbms_guarded":
        return matched_token == "DBMS"
    if rule_name == "erd_guarded":
        return matched_token == "ERD" and (
            is_list_line
            or _has_any_keyword(
                full_doc_cf,
                ("sql", "mysql", "postgresql", "database", "dbms", "schema", "normalization"),
            )
        )
    if rule_name == "research_guarded":
        return not _RESEARCH_BAD_AFTER_RE.match(after)
    if rule_name == "go_guarded":
        if matched_token.casefold() == "golang":
            return True
        if matched_token != "Go":
            return False
        if _GO_VERB_RE.search(before) or _INITIAL_BEFORE_RE.search(before):
            return False
        if _GO_AFTER_RE.match(after) or _INITIAL_AFTER_RE.match(after):
            return False
        return is_list_line or _has_any_keyword(
            clause_cf,
            _CONTEXT_KEYWORDS["cloud"]
            + ("python", "rust", "java", "c++", "sql", "api", "microservices"),
        )
    if rule_name == "r_guarded":
        if matched_token.casefold() == "rstudio":
            return True
        if matched_token != "R":
            return False
        if _R_AND_D_RE.match(after) or _INITIAL_AFTER_RE.match(after):
            return False
        if _R_GRADE_RE.search(before) or _INITIAL_BEFORE_RE.search(before):
            return False
        return is_list_line or _has_any_keyword(
            full_doc_cf,
            (
                "rstudio",
                "statistics",
                "statistical",
                "pandas",
                "numpy",
                "ggplot",
                "data science",
                "python",
            ),
        )
    if rule_name == "helm_guarded":
        if matched_token != "Helm":
            return False
        if _HELM_PREP_RE.search(before):
            return False
        return _has_any_keyword(
            full_doc_cf, ("kubernetes", "k8s", "chart", "charts", "docker", "terraform", "devops")
        )
    if rule_name == "spark_guarded":
        if matched_token.casefold() in {"apache spark", "pyspark"}:
            return True
        if matched_token != "Spark":
            return False
        return is_list_line or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS["data"])
    if rule_name == "airflow_or_data":
        if matched_token.casefold() == "apache airflow":
            return True
        return is_list_line or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS["data"])
    if rule_name == "kafka_or_data":
        if matched_token.casefold() == "apache kafka":
            return True
        return is_list_line or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS["data"])
    if rule_name == "network_guarded":
        if matched_token.casefold() in {"computer networking", "tcp/ip"}:
            return True
        if _NET_PREP_RE.search(before):
            return False
        return _has_any_keyword(clause_cf, _CONTEXT_KEYWORDS["network"])
    if rule_name == "bloomberg_guarded":
        if matched_token.casefold() == "bloomberg terminal":
            return True
        if _BLOOMBERG_AFTER_RE.match(after):
            return False
        return _has_any_keyword(clause_cf, _CONTEXT_KEYWORDS["finance"])
    if rule_name == "android_dev_context":
        return is_list_line or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS["mobile"])
    if rule_name == "ios_apple_context":
        return matched_token == "iOS" and (
            is_list_line
            or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS["mobile"] + ("xcode", "apple"))
        )
    if rule_name.startswith("uppercase_or_"):
        dom = rule_name.removeprefix("uppercase_or_")
        is_exact_case = matched_token == term or matched_token.isupper()
        return is_exact_case and (
            is_list_line or _has_any_keyword(full_doc_cf, _CONTEXT_KEYWORDS.get(dom, ()))
        )
    raise ValueError(f"Unsupported context gate rule: {rule_name}")


class TaxonomyRegistry:
    """Unified shared taxonomy resolver interface consumed across all application modules."""

    def __init__(self, backend: TaxonomyBackend) -> None:
        self.backend = backend
        self.snapshot = backend.load()
        self.version_hash = self.snapshot.version_hash

        self._concepts_by_cf: dict[str, SkillConcept] = {
            c.name.casefold(): c for c in self.snapshot.concepts
        }
        self._aliases_by_cf: dict[str, SkillAliasSpec] = {
            a.alias.casefold(): a for a in self.snapshot.aliases if a.auto_credit
        }
        self._composite_members: dict[str, tuple[str, ...]] = {}
        self._atomic_to_composites: dict[str, list[str]] = {}

        def _register_composite(comp_name: str, components: tuple[str, ...] | list[str]) -> None:
            scf = comp_name.casefold()
            prev = list(self._composite_members.get(scf, ()))
            for target in components:
                if target not in prev:
                    prev.append(target)
                self._atomic_to_composites.setdefault(target.casefold(), [])
                if scf not in self._atomic_to_composites[target.casefold()]:
                    self._atomic_to_composites[target.casefold()].append(scf)
            self._composite_members[scf] = tuple(prev)

        for concept in self.snapshot.concepts:
            if concept.components:
                _register_composite(concept.name, concept.components)
        for rel in self.snapshot.relations:
            if rel.rel_type == "composite_membership":
                _register_composite(rel.source, (rel.target,))
        for rule in self.snapshot.career_rules.values():
            if rule.get("status") == "composite" and rule.get("components"):
                _register_composite(rule["canonical"], rule["components"])

        # Precompile static alias candidates for zero-overhead per-resume extraction
        self._static_alias_candidates: list[tuple[str, str, str, re.Pattern[str]]] = []
        self._static_alias_surfaces_cf: set[str] = set()
        for spec in self._aliases_by_cf.values():
            acf = spec.alias.casefold()
            if acf not in self._static_alias_surfaces_cf:
                self._static_alias_surfaces_cf.add(acf)
                self._static_alias_candidates.append(
                    (
                        spec.alias,
                        spec.canonical,
                        spec.context_rule,
                        _compile_surface_pattern(spec.alias, spec.context_rule),
                    )
                )

    def is_globally_flagged_non_skill(self, skill_name: str | None) -> bool:
        """True only for concepts globally flagged under `any::` (never career-scoped terms)."""
        raw_cf = (skill_name or "").strip().casefold()
        if not raw_cf:
            return False
        canon_cf = self.canonical_name(skill_name).casefold()
        for key in (f"any::{raw_cf}", f"any::{canon_cf}"):
            rule = self.snapshot.career_rules.get(key)
            if rule and rule.get("status") == "flagged_ambiguous_or_non_skill":
                return True
        return any(
            rule.get("status") == "flagged_ambiguous_or_non_skill"
            and rule.get("canonical", "").casefold() in {raw_cf, canon_cf}
            for k, rule in self.snapshot.career_rules.items()
            if k.startswith("any::")
        )

    def composite_components(self, skill_name: str | None) -> tuple[str, ...]:
        """Return component display names when skill_name (or its canonical) is a composite."""
        canon_cf = self.canonical_name(skill_name).casefold()
        return self._composite_members.get(canon_cf, ())

    def owning_composites(self, skill_name: str | None) -> tuple[str, ...]:
        """Return composite display names that include atomic skill_name."""
        canon_cf = self.canonical_name(skill_name).casefold()
        return tuple(
            self._concepts_by_cf[oc].name if oc in self._concepts_by_cf else oc
            for oc in self._atomic_to_composites.get(canon_cf, [])
        )

    def seed_tuples(self) -> list[tuple[str, str, str]]:
        return [
            (c.name, c.category, c.description[:84])
            for c in self.snapshot.concepts
            if not c.components
        ]

    def is_catalog_skill(self, name: str) -> bool:
        return self.canonical_name(name).casefold() in self._concepts_by_cf

    def canonical_name(self, name: str | None) -> str:
        raw = (name or "").strip()
        if not raw:
            return ""
        cf = raw.casefold()
        if cf in self._aliases_by_cf:
            return self._aliases_by_cf[cf].canonical
        if cf in self._concepts_by_cf:
            return self._concepts_by_cf[cf].name
        return raw

    def resolve_category(self, skill_name: str | None, raw_category: str | None = None) -> str:
        canon_cf = self.canonical_name(skill_name).casefold()
        if canon_cf in self._concepts_by_cf:
            return self._concepts_by_cf[canon_cf].category
        raw_cf = (skill_name or "").strip().casefold()
        if raw_cf in self._concepts_by_cf:
            return self._concepts_by_cf[raw_cf].category
        cat_cf = (raw_category or "").strip().casefold()
        mapped = RAW_CATEGORY_ALIASES.get(cat_cf, cat_cf)
        if mapped in CANONICAL_CATEGORIES:
            return mapped
        return SkillCategory.OTHER.value

    @staticmethod
    def consensus_category(categories: set[str]) -> str:
        """Prefer one known category. Conflicting custom labels remain unclassified."""
        known = categories - {SkillCategory.OTHER.value}
        return next(iter(known)) if len(known) == 1 else SkillCategory.OTHER.value

    def resolve_career_requirement(self, career_title: str, req_name: str) -> dict[str, Any]:
        c_cf = (career_title or "").strip().casefold()
        r_cf = (req_name or "").strip().casefold()
        spec_key = f"{c_cf}::{r_cf}"
        any_key = f"any::{r_cf}"
        if spec_key in self.snapshot.career_rules:
            return self.snapshot.career_rules[spec_key]
        if any_key in self.snapshot.career_rules:
            return self.snapshot.career_rules[any_key]
        canon = self.canonical_name(req_name)
        if canon.casefold() in self._concepts_by_cf:
            return {
                "status": "resolved",
                "canonical": canon,
                "category": self.resolve_category(canon),
            }
        return {"status": "missing", "canonical": req_name, "category": SkillCategory.OTHER.value}

    def effective_user_level(
        self,
        req_name: str,
        career_title: str,
        user_skill_map: dict[str, int],
    ) -> tuple[int, str, str, list[str] | None]:
        rule = self.resolve_career_requirement(career_title, req_name)
        canon = rule["canonical"]
        canon_cf = canon.casefold()
        cat = rule.get("category") or self.resolve_category(canon)

        # Conservative policy: flagged concepts NEVER receive automatic proficiency credit.
        if rule.get("status") == "flagged_ambiguous_or_non_skill":
            return 0, cat, "flagged_review", None

        if rule.get("status") == "composite" and rule.get("components"):
            comps = list(rule["components"])
            levels = [user_skill_map.get(c.casefold(), 0) for c in comps]
            all_met = all(lv > 0 for lv in levels)
            # Option A (strict): confirmed effective proficiency requires all constituent
            # component skills. Redundant composite records NEVER inflate or replace min(levels).
            if all_met:
                return min(levels), cat, "all_components_met", None
            if any(lv > 0 for lv in levels):
                missing = [c for c, lv in zip(comps, levels, strict=True) if lv == 0]
                return 0, cat, "partial_composite_unconfirmed", missing
            if user_skill_map.get(canon_cf, 0) > 0:
                return 0, cat, "composite_confirmation_required", comps
            return 0, cat, "missing", comps

        direct = user_skill_map.get(canon_cf, 0)
        if direct > 0:
            return direct, cat, "exact", None

        owning_comps = [
            self._concepts_by_cf[oc].name if oc in self._concepts_by_cf else oc
            for oc in self._atomic_to_composites.get(canon_cf, [])
            if user_skill_map.get(oc, 0) > 0
        ]
        if owning_comps:
            # Option A: no composite // 2 proficiency inheritance; require explicit confirmation.
            return 0, cat, "composite_confirmation_required", owning_comps

        return 0, cat, "missing", None

    def matching_canonical_names_for_query(self, query: str) -> list[str]:
        q_cf = query.strip().casefold()
        if not q_cf:
            return []
        hits = []
        for alias_cf, spec in self._aliases_by_cf.items():
            if alias_cf == q_cf or (
                len(q_cf) >= 3
                and (
                    alias_cf.startswith(q_cf)
                    or any(tok == q_cf for tok in alias_cf.replace("-", " ").split())
                )
            ):
                hits.append(spec.canonical)
        return list(dict.fromkeys(hits))

    def extract_skills_and_qualifications(
        self,
        text: str,
        db_skills_by_name: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        clauses = [
            c.strip()
            for line in allowed_skill_lines(text)
            for c in _CLAUSE_SPLIT_RE.split(line)
            if c.strip()
        ]
        allowed_clauses = [c for c in clauses if not _EXCLUDED_CLAUSE_RE.search(c)]
        doc_cf = "\n".join(allowed_clauses).casefold()

        # Lossless substring prefilter: a regex containing re.escape(surface) can only match
        # if surface appears (case-folded or lowercased) somewhere inside the allowed document.
        doc_lower = "\n".join(allowed_clauses).lower()
        candidates: list[tuple[str, str, str, str, re.Pattern[str]]] = []
        seen_surface: set[str] = set()

        for surface, canonical, rule, pattern in self._static_alias_candidates:
            scf = surface.casefold()
            if scf in doc_cf or surface.lower() in doc_lower:
                candidates.append((surface, canonical, canonical.casefold(), rule, pattern))
            seen_surface.add(scf)

        for name_cf, skill_obj in db_skills_by_name.items():
            if name_cf not in seen_surface:
                if name_cf in doc_cf or skill_obj.name.lower() in doc_lower:
                    canon = self.canonical_name(skill_obj.name)
                    gate = _AMBIGUOUS_CANONICAL_GATES.get(canon.casefold(), "unconditional")
                    candidates.append(
                        (
                            skill_obj.name,
                            canon,
                            canon.casefold(),
                            gate,
                            _compile_surface_pattern(skill_obj.name, gate),
                        )
                    )
                seen_surface.add(name_cf)

        candidates.sort(key=lambda item: (-len(item[0]), item[0].casefold()))

        matched_canonicals: dict[str, tuple[str, str]] = {}
        for clause in allowed_clauses:
            clause_cf = clause.casefold()
            clause_lower = clause.lower()
            occupied: list[tuple[int, int]] = []
            for surface, canonical, canon_cf, rule, pattern in candidates:
                if canon_cf in matched_canonicals:
                    continue
                if surface.casefold() not in clause_cf and surface.lower() not in clause_lower:
                    continue
                for m in pattern.finditer(clause):
                    s_idx, e_idx = m.span()
                    if canon_cf in {"communication", "research", "project management"}:
                        prefix = clause[:s_idx].rsplit("|", 1)[-1]
                        if _ACADEMIC_TITLE.search(prefix) and not re.search(
                            r"skills?\s*:", prefix, re.I
                        ):
                            continue
                    if any(not (e_idx <= os or s_idx >= oe) for os, oe in occupied):
                        continue
                    if _clause_passes_gate(surface, rule, m.group(0), clause, e_idx, s_idx, doc_cf):
                        excerpt = clause
                        if len(excerpt) > 140:
                            left = max(0, s_idx - 55)
                            right = min(len(clause), e_idx + 65)
                            excerpt = (
                                ("..." if left > 0 else "")
                                + clause[left:right].strip()
                                + ("..." if right < len(clause) else "")
                            )
                        matched_canonicals[canon_cf] = (canonical, excerpt)
                        occupied.append((s_idx, e_idx))
                        break

        matched_skills: list[dict[str, Any]] = []
        for canon_cf, (canon, excerpt) in matched_canonicals.items():
            skill_obj = db_skills_by_name.get(canon_cf)
            if not skill_obj:
                for obj in db_skills_by_name.values():
                    if self.canonical_name(obj.name).casefold() == canon_cf:
                        skill_obj = obj
                        break
            if skill_obj:
                matched_skills.append(
                    {
                        "skill_id": str(skill_obj.id),
                        "name": canon,
                        "category": self.resolve_category(canon, skill_obj.category),
                        "proficiency_level": None,
                        "source": "Resume mention (unverified)",
                        "source_excerpt": excerpt,
                    }
                )

        matched_skills.sort(key=lambda s: s["name"])

        quals: list[dict[str, Any]] = []
        for q in self.snapshot.qualifications:
            for pat in q.get("patterns", []):
                if _compile_qual_pattern(pat).search(text):
                    quals.append(
                        {
                            "name": q["name"],
                            "short": q["short"],
                            "entity_type": q["entity_type"],
                            "verified": False,
                        }
                    )
                    break

        return matched_skills, quals


@lru_cache(maxsize=1)
def get_taxonomy_registry() -> TaxonomyRegistry:
    """Return cached file-backed TaxonomyRegistry singleton."""
    return TaxonomyRegistry(FileBackedTaxonomyBackend())
