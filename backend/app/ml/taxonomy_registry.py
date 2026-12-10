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


_CLAUSE_SPLIT_RE = re.compile(r"(?:\n+|(?<=[^0-9])\.(?=\s|$)|;)")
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
}

_LIST_LINE_RE = re.compile(
    r"^(?:core\s+|technical\s+)?(?:skills|languages|technologies|tools|stack|tech\s+stack)\s*:",
    re.IGNORECASE,
)


def _has_any_keyword(text_cf: str, keys: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![\w+#.]){re.escape(kw)}(?![\w+#.])", text_cf) for kw in keys)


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

    if rule_name == "unconditional":
        return True
    if rule_name == "explicit_phrase_only":
        return matched_token.casefold() == term.casefold()
    if rule_name == "excel_guarded":
        if "microsoft" in before.casefold():
            return True
        if matched_token != "Excel":
            return False
        if re.match(r"^\s+(?:at|in|on|with|within)\b", after, re.IGNORECASE):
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
    if rule_name == "go_guarded":
        if matched_token.casefold() == "golang":
            return True
        if matched_token != "Go":
            return False
        if re.search(
            r"(?:let'?s|ready\s+to|want\s+to|plan\s+to|plans\s+to|have\s+to|need\s+to|going\s+to|can|will|to)\s+$",
            before,
            re.IGNORECASE,
        ):
            return False
        if re.match(
            r"^\s+(?:far|ahead|beyond|into|through|over|on|up|down|out|for)\b", after, re.IGNORECASE
        ):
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
        if re.match(r"^\s*&\s*d\b", after, re.IGNORECASE):
            return False
        if re.search(r"\b(?:grade|level|part|plan|option)\s+$", before, re.IGNORECASE):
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
        if re.search(r"(?:at\s+the|taking\s+the|to\s+the|the)\s+$", before, re.IGNORECASE):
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
        if re.search(
            r"\b(?:social|professional|campus|student|business|annual|alumni|career)\s+$",
            before,
            re.IGNORECASE,
        ):
            return False
        return _has_any_keyword(clause_cf, _CONTEXT_KEYWORDS["network"])
    if rule_name == "bloomberg_guarded":
        if matched_token.casefold() == "bloomberg terminal":
            return True
        if re.match(r"^\s+(?:news|media|daily|article|tv|radio)\b", after, re.IGNORECASE):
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
        for rel in self.snapshot.relations:
            if rel.rel_type == "composite_membership":
                scf = rel.source.casefold()
                prev = list(self._composite_members.get(scf, ()))
                if rel.target not in prev:
                    prev.append(rel.target)
                self._composite_members[scf] = tuple(prev)
                self._atomic_to_composites.setdefault(rel.target.casefold(), []).append(scf)

    def seed_tuples(self) -> list[tuple[str, str, str]]:
        return [
            (c.name, c.category, c.description[:84])
            for c in self.snapshot.concepts
            if not c.components
        ]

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

        if rule.get("status") == "flagged_ambiguous_or_non_skill":
            direct = user_skill_map.get(
                canon_cf, user_skill_map.get(req_name.strip().casefold(), 0)
            )
            return direct, cat, "flagged_review", None

        if rule.get("status") == "composite" and rule.get("components"):
            comps = list(rule["components"])
            direct_comp = user_skill_map.get(canon_cf, 0)
            if direct_comp > 0:
                return direct_comp, cat, "exact_composite", None
            levels = [user_skill_map.get(c.casefold(), 0) for c in comps]
            if all(lv > 0 for lv in levels):
                return min(levels), cat, "all_components_met", None
            if any(lv > 0 for lv in levels):
                avg_partial = sum(levels) // len(comps) // 2
                missing = [c for c, lv in zip(comps, levels, strict=True) if lv == 0]
                return max(1, min(4, avg_partial)), cat, "partial_composite", missing
            return 0, cat, "missing", comps

        direct = user_skill_map.get(canon_cf, 0)
        if direct > 0:
            return direct, cat, "exact", None

        owning_comps = self._atomic_to_composites.get(canon_cf, [])
        best_comp = max((user_skill_map.get(oc, 0) for oc in owning_comps), default=0)
        if best_comp > 0:
            return max(1, best_comp // 2), cat, "partial_from_composite", None

        return 0, cat, "missing", None

    def matching_canonical_names_for_query(self, query: str) -> list[str]:
        q_cf = query.strip().casefold()
        if not q_cf:
            return []
        hits = []
        for alias_cf, spec in self._aliases_by_cf.items():
            if q_cf in alias_cf:
                hits.append(spec.canonical)
        return list(dict.fromkeys(hits))

    def extract_skills_and_qualifications(
        self,
        text: str,
        db_skills_by_name: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]
        allowed_clauses = [c for c in clauses if not _EXCLUDED_CLAUSE_RE.search(c)]
        doc_cf = "\n".join(allowed_clauses).casefold()

        candidates: list[tuple[str, str, str]] = []
        seen_surface: set[str] = set()

        for spec in self._aliases_by_cf.values():
            if spec.alias.casefold() not in seen_surface:
                candidates.append((spec.alias, spec.canonical, spec.context_rule))
                seen_surface.add(spec.alias.casefold())

        for name_cf, skill_obj in db_skills_by_name.items():
            canon = self.canonical_name(skill_obj.name)
            gate = _AMBIGUOUS_CANONICAL_GATES.get(canon.casefold(), "unconditional")
            if name_cf not in seen_surface:
                candidates.append((skill_obj.name, canon, gate))
                seen_surface.add(name_cf)

        candidates.sort(key=lambda item: (-len(item[0]), item[0].casefold()))

        matched_canonicals: dict[str, str] = {}
        for clause in allowed_clauses:
            occupied: list[tuple[int, int]] = []
            for surface, canonical, rule in candidates:
                canon_cf = canonical.casefold()
                if canon_cf in matched_canonicals:
                    continue
                flags = 0 if rule in {"go_guarded", "r_guarded", "helm_guarded"} else re.IGNORECASE
                extra = r"(?!\s*script)" if surface.casefold() == "java" else ""
                pattern = re.compile(
                    rf"(?<![\w+#.]){re.escape(surface)}(?![\w+#]){extra}",
                    flags,
                )
                for m in pattern.finditer(clause):
                    s_idx, e_idx = m.span()
                    if any(not (e_idx <= os or s_idx >= oe) for os, oe in occupied):
                        continue
                    if _clause_passes_gate(surface, rule, m.group(0), clause, e_idx, s_idx, doc_cf):
                        matched_canonicals[canon_cf] = canonical
                        occupied.append((s_idx, e_idx))
                        break

        matched_skills: list[dict[str, Any]] = []
        for canon_cf, canon in matched_canonicals.items():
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
                    }
                )

        matched_skills.sort(key=lambda s: s["name"])

        quals: list[dict[str, Any]] = []
        for q in self.snapshot.qualifications:
            for pat in q.get("patterns", []):
                if re.search(pat, text):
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
