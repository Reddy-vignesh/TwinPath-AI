"""Structured PDF Resume Parsing Helpers (Stage 4C).

Handles:
- Bounded safe extraction of embedded PDF /Link /URI annotations (never visits URLs)
- Contact/header line separation so name initials/emails/URLs cannot pollute skills
- Multi-entry education extraction (institution, degree, major, score/scale, dates, status)
- Uncataloged technical skill/topic review candidates from explicit skills/coursework lines
"""

from __future__ import annotations

import io
import re
import unicodedata
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import structlog
from email_validator import EmailNotValidError, validate_email
from pypdf import PdfReader

from app.ml.taxonomy_registry import SKILLS_LINE_RE, TaxonomyRegistry, allowed_skill_lines

logger = structlog.get_logger(__name__)

MAX_ANNOTATIONS = 500
MAX_URI_LEN = 2048

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
_URL_RE = re.compile(r"(?<![\w@=:/?&.%-])https?://[^\s<>\"']+", re.IGNORECASE)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:(?:\+?91[-. \t]?)?[6-9]\d{4}[-. \t]\d{5}"
    r"|(?:\+?\d{1,3}[-. \t]?)?\(?\d{3}\)?[-. \t]?\d{3}[-. \t]?\d{4})(?!\d)"
)
_GITHUB_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/([a-zA-Z0-9][a-zA-Z0-9_\-]{0,38})(?:[/?#]|$)",
    re.IGNORECASE,
)
_LINKEDIN_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/([a-zA-Z0-9_\-%]{1,100})(?:[/?#]|$)",
    re.IGNORECASE,
)
_RESERVED_GITHUB = frozenset(
    [
        "features",
        "about",
        "login",
        "join",
        "signup",
        "settings",
        "orgs",
        "organizations",
        "topics",
        "explore",
        "marketplace",
        "pricing",
        "enterprise",
        "security",
        "site",
        "sponsors",
        "search",
        "issues",
        "pulls",
        "notifications",
        "dashboard",
        "new",
        "codespaces",
        "actions",
        "collections",
        "trending",
        "events",
        "contact",
        "support",
        "apps",
        "teams",
        "team",
        "users",
        "repositories",
        "discussions",
        "account",
        "sessions",
        "logout",
        "education",
        "solutions",
        "resources",
        "customer-stories",
    ]
)
_BLOCKED_PORTFOLIO_HOSTS = frozenset(
    {"github.com", "linkedin.com", "google.com", "gmail.com", "outlook.com", "yahoo.com"}
)

_SECTION_HEADER_RE = re.compile(
    r"^\s*(?:education|academic(?:\s+background|\s+qualifications|\s+history)?|"
    r"experience|work\s+experience|professional\s+experience|employment|"
    r"projects|academic\s+projects|personal\s+projects|"
    r"skills|technical\s+skills|core\s+skills|core\s+cs|"
    r"summary|professional\s+summary|profile|objective|"
    r"certifications|achievements|awards|publications|interests|languages|tools|"
    r"leadership(?:\s*&\s*collaboration)?|volunteer(?:ing)?|activities|coursework|"
    r"references)\s*:?\s*$",
    re.IGNORECASE,
)
_EDUCATION_HEADER_RE = re.compile(
    r"^\s*(?:education|academic(?:\s+background|\s+qualifications|\s+history)?)\s*:?\s*$",
    re.IGNORECASE,
)
_INSTITUTION_HINT_RE = re.compile(
    r"\b(?:university|institute\s+of\s+science\s+and\s+technology|institute\s+of\s+technology|"
    r"institute\s+of\s+engineering|institute\s+of\s+management|institute|college|school|"
    r"vidyalaya|convent|vidyapeeth|academy|polytechnic|iit|nit|iiit|bits|vit|srm|nsit|dtu|mit|stanford)\b",
    re.IGNORECASE,
)
_DEGREE_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\b(ph\.?d|doctor of philosophy)\b", "Ph.D", "PhD"),
    (r"\b(m\.?tech(?:nology)?|master of technology)\b", "M.Tech", "Postgraduate"),
    (r"\b(m\.e\.?|(?-i:ME)|master of engineering)\b", "M.E.", "Postgraduate"),
    (r"\b(m\.?sc|master of science)\b", "M.Sc", "Postgraduate"),
    (r"\b(mca|master of computer applications)\b", "MCA", "Postgraduate"),
    (r"\b(mba|master of business administration)\b", "MBA", "Postgraduate"),
    (r"\b(b\.?tech(?:nology)?|bachelor of technology)\b", "B.Tech", "Undergraduate"),
    (r"\b(b\.e\.?|(?-i:BE)|bachelor of engineering)\b", "B.E.", "Undergraduate"),
    (r"\b(b\.?sc|bachelor of science)\b", "B.Sc", "Undergraduate"),
    (r"\b(bca|bachelor of computer applications)\b", "BCA", "Undergraduate"),
    (r"\b(bba|bachelor of business administration)\b", "BBA", "Undergraduate"),
    (r"\b(b\.?com|bachelor of commerce)\b", "B.Com", "Undergraduate"),
    (r"\b(b\.?a\.?|bachelor of arts)\b", "B.A.", "Undergraduate"),
    (r"\b(polytechnic\s+diploma|diploma)\b", "Polytechnic Diploma", "Diploma"),
    (
        r"\b(class\s+xii|12th|higher\s+secondary|hsc|senior\s+secondary|intermediate)\b",
        "Class XII",
        "High School",
    ),
    (r"\b(class\s+x\b|10th|secondary\s+school|sslc|ssc|matriculation)\b", "Class X", "High School"),
)
_LEVEL_RANK = {"High School": 1, "Diploma": 2, "Undergraduate": 3, "Postgraduate": 4, "PhD": 5}

_MAJOR_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bcomputer science(?:\s+and\s+engineering)?\b|\bcse\b", "Computer Science and Engineering"),
    (r"\bdata science(?:\s*&\s*analytics)?\b", "Data Science & Analytics"),
    (
        r"\bartificial intelligence(?:\s*(?:and|&)\s*machine learning)?\b",
        "Artificial Intelligence & Machine Learning",
    ),
    (r"\binformation technology\b", "Information Technology"),
    (
        r"\belectronics(?:\s*(?:and|&)\s*communication(?:\s+engineering)?)?\b",
        "Electronics & Communication Engineering",
    ),
    (
        r"\belectrical(?:\s*(?:and|&)\s*electronics(?:\s+engineering)?)?\b",
        "Electrical & Electronics Engineering",
    ),
    (r"\bmechanical engineering\b", "Mechanical Engineering"),
    (r"\bcivil engineering\b", "Civil Engineering"),
)
_CGPA_WITH_SCALE_RE = re.compile(
    r"\b(?:cgpa|gpa)[:\s]*([0-9]+(?:\.[0-9]+)?)\s*/\s*(10|4)(?![\d.])",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(
    r"(?:percentage|score|marks)?[:\s]*([0-9]{1,3}(?:\.[0-9]+)?)\s*%",
    re.IGNORECASE,
)
_DATE_RANGE_RE = re.compile(
    r"\b((?:19|20)\d{2})\s*(?:[-\u2013\u2014]|to)\s*"
    r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?,?\s+)?((?:19|20)\d{2}|present|current|ongoing|expected)\b",
    re.IGNORECASE,
)
_GRAD_YEAR_RE = re.compile(
    r"\b(?:expected\s+graduation|expected|graduation|graduated)\s*[:\-]?\s*((?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_SINGLE_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
_STATUS_PURSUING_RE = re.compile(
    r"\b(?:pursuing|present|current|ongoing|expected)\b", re.IGNORECASE
)
_STATUS_COMPLETED_RE = re.compile(r"\b(?:completed|graduated|passed)\b", re.IGNORECASE)

_UNMATCHED_STOPWORDS = frozenset(
    {
        "and",
        "or",
        "with",
        "using",
        "strong",
        "basic",
        "advanced",
        "intermediate",
        "beginner",
        "expert",
        "languages",
        "tools",
        "databases",
        "domains",
        "frameworks",
        "technologies",
        "skills",
        "core cs",
        "coursework",
        "topics",
        "concepts",
        "etc",
        "other",
        "none",
        "general",
        "programming",
        "coding",
        "software",
        "computer",
    }
)


def validate_safe_link_url(raw: str | None) -> str | None:
    """Validate an absolute http/https URL without credentials. Never fetches the URL."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_URI_LEN:
        return None
    try:
        parsed = urlsplit(cleaned)
        _ = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or "@" in parsed.netloc
        or "\\" in cleaned
        or any(c.isspace() or ord(c) < 32 for c in cleaned)
    ):
        return None
    return cleaned


def extract_pdf_links(contents: bytes) -> list[str]:
    """Safely extract embedded /Link /URI annotations from PDF pages (never raises)."""
    found: list[str] = []
    seen: set[str] = set()
    try:
        reader = PdfReader(io.BytesIO(contents))
        if reader.is_encrypted:
            return []
        inspected = 0
        for page in reader.pages:
            annots = page.get("/Annots")
            if not annots:
                continue
            try:
                annot_list = annots.get_object()
            except Exception as err:
                logger.debug("pdf_annots_list_skipped", error_type=type(err).__name__)
                continue
            if not isinstance(annot_list, (list, tuple)):
                continue
            for ref in annot_list:
                inspected += 1
                if inspected > MAX_ANNOTATIONS:
                    return found
                try:
                    annot = ref.get_object()
                except Exception as err:
                    logger.debug("pdf_annot_skipped", error_type=type(err).__name__)
                    continue
                if not hasattr(annot, "get") or annot.get("/Subtype") != "/Link":
                    continue
                action = annot.get("/A")
                if not action:
                    continue
                try:
                    action_obj = action.get_object()
                except Exception as err:
                    logger.debug("pdf_action_skipped", error_type=type(err).__name__)
                    continue
                if not hasattr(action_obj, "get") or action_obj.get("/S") != "/URI":
                    continue
                uri_raw = action_obj.get("/URI")
                safe = validate_safe_link_url(str(uri_raw) if uri_raw is not None else None)
                if safe and safe.casefold() not in seen:
                    seen.add(safe.casefold())
                    found.append(safe)
    except Exception:
        return found
    return found


def _extract_links(
    text: str, pdf_links: list[str]
) -> tuple[str | None, str | None, str | None, dict[str, str]]:
    """Combine embedded PDF annotations and visible URLs without visiting any link."""
    github_url: str | None = None
    linkedin_url: str | None = None
    portfolio_url: str | None = None
    sources: dict[str, str] = {}

    candidates: list[tuple[str, str]] = []
    for u in pdf_links:
        safe = validate_safe_link_url(u)
        if safe:
            candidates.append((safe, "pdf_annotation"))
    for raw in _URL_RE.findall(text):
        safe = validate_safe_link_url(raw.rstrip(".,;)>]"))
        if safe:
            candidates.append((safe, "text"))

    for match in re.finditer(
        r"""(?:^|[\s(<])((?:www\.)?(?:github|linkedin)\.com/[^\s<>"']+)""", text, re.I
    ):
        safe = validate_safe_link_url("https://" + match[1].rstrip(".,;)>]"))
        if safe:
            candidates.append((safe, "text"))

    for url, origin in candidates:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().removeprefix("www.")
        if parsed.netloc.lower().removeprefix("www.") != host:
            continue
        if host == "github.com":
            gm = re.fullmatch(r"/([a-zA-Z0-9](?:-?[a-zA-Z0-9])*)/?", parsed.path)
            if gm and len(gm[1]) <= 39 and gm[1].lower() not in _RESERVED_GITHUB and not github_url:
                github_url = f"https://github.com/{gm[1]}"
                sources["github_url"] = origin
            continue
        if host == "linkedin.com":
            lm = re.fullmatch(r"/in/([a-zA-Z0-9_-]{1,100})/?", parsed.path)
            if lm and not linkedin_url:
                linkedin_url = f"https://linkedin.com/in/{lm[1]}"
                sources["linkedin_url"] = origin
            continue
        if re.search(r"(?:github|linkedin)\.com", url, re.I):
            continue
        if (
            host
            and not portfolio_url
            and not any(host == b or host.endswith("." + b) for b in _BLOCKED_PORTFOLIO_HOSTS)
        ):
            portfolio_url = url
            sources["portfolio_url"] = origin

    return github_url, linkedin_url, portfolio_url, sources


def _looks_like_person_name_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or ":" in stripped or "|" in stripped or "@" in stripped:
        return False
    if _SECTION_HEADER_RE.match(stripped) or _INSTITUTION_HINT_RE.search(stripped):
        return False
    if re.search(r"\d", stripped):
        return False
    words = stripped.split()
    if not (1 <= len(words) <= 5):
        return False
    low = stripped.lower()
    if any(
        bad in low
        for bad in (
            "resume",
            "curriculum",
            "vitae",
            "page",
            "email",
            "phone",
            "http",
            "skills",
            "python",
            "java",
            "c++",
            "c#",
            "sql",
        )
    ):
        return False
    # Typical person name tokens: capitalized words or single-letter initials like "A." / "C."
    return all(re.match(r"^[A-Z](?:\.|[a-zA-Z'\-]{1,})$", w) for w in words)


def separate_contact_and_content_lines(text: str) -> tuple[list[str], str]:
    """Identify header/contact lines so name initials, emails, and URLs do not leak into skills."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    header_lines: list[str] = []
    content_lines: list[str] = []
    in_header = True

    for idx, line in enumerate(lines):
        if _SECTION_HEADER_RE.match(line) or SKILLS_LINE_RE.match(line):
            in_header = False
            content_lines.append(line)
            continue

        if "|" in line and _EMAIL_RE.search(line):
            # Keep standalone skill columns even on otherwise contact-only rows.
            columns = [part.strip() for part in line.split("|")]
            if any(re.fullmatch(r"(?:excel|project management)", v, re.I) for v in columns):
                line = " | ".join(v for v in columns if not _EMAIL_RE.fullmatch(v))
        is_pure_contact = bool(
            _EMAIL_RE.search(line)
            and len(re.sub(r"[\s|•,;·\-/()0-9+]", "", _EMAIL_RE.sub("", _URL_RE.sub("", line))))
            < 24
        )
        if re.fullmatch(
            r"(?:(?:advanced )?(?:ms |microsoft )?excel|project management)", line, re.I
        ):
            content_lines.append(line)
            continue
        if idx == 0 and _looks_like_person_name_line(line):
            header_lines.append(line)
            continue
        if in_header and idx <= 3 and (_looks_like_person_name_line(line) or is_pure_contact):
            header_lines.append(line)
            continue
        if (
            in_header
            and idx <= 3
            and (
                _PHONE_RE.search(line)
                or _URL_RE.search(line)
                or _GITHUB_RE.search(line)
                or _LINKEDIN_RE.search(line)
            )
            and not any(
                kw in line.lower()
                for kw in (
                    "built",
                    "developed",
                    "implemented",
                    "skills",
                    "cgpa",
                    "b.tech",
                    "m.tech",
                )
            )
        ):
            header_lines.append(line)
            continue

        in_header = False
        # Mask emails and URLs inside remaining lines so handles never trigger false skills
        cleaned = _EMAIL_RE.sub(" ", line)
        cleaned = _URL_RE.sub(" ", cleaned)
        cleaned = _GITHUB_RE.sub(" ", cleaned)
        cleaned = _LINKEDIN_RE.sub(" ", cleaned)
        if cleaned.strip():
            content_lines.append(cleaned.strip())

    # Some PDF readers flatten the entire resume into a single contact line.
    # Recover only explicit skill mentions, never the unmasked contact block.
    if not content_lines:
        for line in header_lines:
            if len(line) < 500:
                continue
            cleaned = _EMAIL_RE.sub(" ", _URL_RE.sub(" ", line))
            cleaned = _LINKEDIN_RE.sub(" ", _GITHUB_RE.sub(" ", cleaned))
            cleaned = _PHONE_CANDIDATE.sub(" ", cleaned)
            for match in re.finditer(r"\b(?:excel|project management)\b", cleaned, re.I):
                snippet = cleaned[max(0, match.start() - 55) : match.end() + 55]
                if match.group().casefold() == "excel" and not re.search(
                    r"\b(?:word|powerpoint|outlook|microsoft|ms office)\b", snippet, re.I
                ):
                    continue
                content_lines.append(snippet)
    return header_lines, "\n".join(content_lines)


def _clean_institution_name(raw_line: str) -> str:
    # Split off trailing pipe-separated metadata (dates/scores/location)
    part = next(
        piece.strip() for piece in raw_line.split("|") if _INSTITUTION_HINT_RE.search(piece)
    )
    # Require a recognizable geographic suffix. Keep ambiguous campuses intact.
    part = re.sub(
        r"(?:,\s*|\s+[-\u2013\u2014]\s+)(?:Chennai,\s*Tamil Nadu|Bengaluru,\s*India|"
        r"Hyderabad|Mumbai|Delhi|Pune|Chennai|Bengaluru|Kolkata|India)$",
        "",
        part,
        flags=re.I,
    )
    part = re.sub(r"\s*(?:[-\u2013\u2014,]?\s*(?:19|20)\d{2}.*)$", "", part).strip(
        " ,;|-\u2013\u2014"
    )
    # Strip leading bullet markers
    part = re.sub(r"^[\-\*•·]+\s*", "", part).strip()
    return part[:160]


def _extract_degree_info(block: str) -> tuple[str | None, str | None]:
    for pat, deg_name, level in _DEGREE_PATTERNS:
        if re.search(pat, block, re.IGNORECASE):
            return deg_name, level
    return None, None


def _extract_major(block: str) -> str | None:
    for pat, maj_name in _MAJOR_PATTERNS:
        if re.search(pat, block, re.IGNORECASE):
            return maj_name
    return None


def _parse_education_entry(block_lines: list[str], current_year: int) -> dict[str, Any] | None:
    text = " | ".join(block_lines)
    degree, level = _extract_degree_info(text)
    institution: str | None = None
    for line in block_lines:
        if _INSTITUTION_HINT_RE.search(line):
            cleaned = _clean_institution_name(line)
            if cleaned and len(cleaned.split()) <= 14:
                institution = cleaned
                break
    if not degree and not institution:
        return None

    major = _extract_major(text)

    score_raw: str | None = None
    score_value: float | None = None
    score_scale: float | None = None
    normalized_cgpa_10: float | None = None

    cm = _CGPA_WITH_SCALE_RE.search(text)
    if cm:
        val, scale = float(cm.group(1)), float(cm.group(2))
        if 0 <= val <= scale:
            score_raw = cm.group(0).strip()
            score_value = round(val, 2)
            score_scale = scale
            normalized_cgpa_10 = round(val / scale * 10.0, 2)
    else:
        pm = _PERCENT_RE.search(text)
        if pm:
            val = float(pm.group(1))
            if 0 <= val <= 100:
                score_raw = pm.group(0).strip()
                score_value = round(val, 2)
                score_scale = 100.0
                # Do NOT fabricate a CGPA conversion from percentage.
                normalized_cgpa_10 = None

    start_year: int | None = None
    end_year: int | None = None
    status = "unknown"

    dr = _DATE_RANGE_RE.search(text)
    if dr:
        start_year = int(dr.group(1))
        end_tok = dr.group(2)
        if end_tok.isdigit():
            end_year = int(end_tok)
            if end_year < start_year:
                start_year = end_year = None
        else:
            status = "pursuing"
    else:
        gy = _GRAD_YEAR_RE.search(text)
        if gy:
            end_year = int(gy.group(1))
        else:
            years = [int(y) for y in _SINGLE_YEAR_RE.findall(text)]
            if len(years) == 1:
                if re.search(r"\b(?:enrolled|since|started|admitted|joined)\b", text, re.I):
                    start_year = years[0]
                elif _STATUS_COMPLETED_RE.search(text) or (
                    level == "High School" and score_value is not None
                ):
                    end_year = years[0]

    if _STATUS_PURSUING_RE.search(text) or (end_year is not None and end_year > current_year):
        status = "pursuing"
    elif _STATUS_COMPLETED_RE.search(text) or (end_year is not None and end_year <= current_year):
        status = "completed"

    return {
        "institution": institution,
        "degree": degree,
        "level": level,
        "major": major,
        "score_raw": score_raw,
        "score_value": score_value,
        "score_scale": score_scale,
        "normalized_cgpa_10": normalized_cgpa_10,
        "start_year": start_year,
        "end_year": end_year,
        "status": status,
    }


def extract_education_entries(text: str) -> list[dict[str, Any]]:
    """Extract one or more structured education entries with institution/degree/score pairing."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    current_year = datetime.now(UTC).year

    edu_lines: list[str] = []
    in_edu = False
    for line in lines:
        if _EDUCATION_HEADER_RE.match(line):
            in_edu = True
            continue
        if in_edu and (_SECTION_HEADER_RE.match(line) or SKILLS_LINE_RE.match(line)):
            break
        if in_edu:
            edu_lines.append(line)

    # Fallback when no explicit EDUCATION header exists (scan degree-bearing lines only,
    # never turning arbitrary work-history lines into graduation dates).
    if not edu_lines:
        fallback_entries: list[dict[str, Any]] = []
        used_institutions: set[int] = set()
        for idx, line in enumerate(lines):
            deg, _lvl = _extract_degree_info(line)
            if deg:
                bundle = [line]
                for following in lines[idx + 1 :]:
                    if not re.match(
                        r"^(?:c?gpa|graduat(?:ion|ed)|expected graduation)\b", following, re.I
                    ):
                        break
                    bundle.append(following)
                for adjacent in (idx - 1, idx + len(bundle)):
                    if not 0 <= adjacent < len(lines) or adjacent in used_institutions:
                        continue
                    candidate = lines[adjacent]
                    if (
                        _INSTITUTION_HINT_RE.search(candidate)
                        and not _extract_degree_info(candidate)[0]
                    ):
                        bundle.append(candidate)
                        used_institutions.add(adjacent)
                        break
                parsed = _parse_education_entry(bundle, current_year)
                if parsed:
                    fallback_entries.append(parsed)
        return fallback_entries

    # Group lines inside EDUCATION section into distinct entries.
    blocks: list[list[str]] = []
    current_block: list[str] = []

    def _starts_new_entry(line: str, buf: list[str]) -> bool:
        if not buf:
            return False
        has_inst = any(_INSTITUTION_HINT_RE.search(x) for x in buf)
        has_deg = any(_extract_degree_info(x)[0] for x in buf)
        line_is_inst = bool(_INSTITUTION_HINT_RE.search(line))
        line_has_deg = bool(_extract_degree_info(line)[0])
        if line_is_inst and has_inst:
            return True
        return bool(line_has_deg and has_deg)

    for line in edu_lines:
        if _starts_new_entry(line, current_block):
            blocks.append(current_block)
            current_block = [line]
        else:
            current_block.append(line)
    if current_block:
        blocks.append(current_block)

    entries: list[dict[str, Any]] = []
    for block in blocks:
        parsed = _parse_education_entry(block, current_year)
        if parsed:
            entries.append(parsed)
    return entries


_PHONE_SEPARATORS = str.maketrans(
    {"\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2010": "-", "\u2011": "-", "\u2013": "-"}
)
_PHONE_LABEL = re.compile(
    r"\b(?:phone|mobile|cell|tel(?:ephone)?|contact|whatsapp)"
    r"(?:\s+(?:number|no\.?))?\s*[:\uff1a#-]?\s*$",
    re.IGNORECASE,
)
_ID_LABEL = re.compile(
    r"\b(?:id|roll|registration|reg|enrollment|enrolment|passport|invoice|order|account|aadhaar)"
    r"(?:\s*(?:id|number|no\.?))?\s*[:\uff1a#-]?\s*$",
    re.IGNORECASE,
)
_PHONE_CANDIDATE = re.compile(
    r"(?:(?<![\w@+/])|(?<=[\u4e00-\u9fff])(?=1[3-9]\d{9}))(?<!\d[-.])(?:"
    r"(?:\+?86[-. \t]?)?1[3-9]\d[- \t]\d{4}[- \t]?\d{4}"
    r"|\+86[-. \t]?1[3-9]\d{9}"
    r"|\+44[- \t]?7\d{3}[- \t]\d{6}"
    r"|" + _PHONE_RE.pattern + r")(?![\w@]|[-.]\d)"
)


def _extract_phone(text: str) -> str | None:
    """Prefer explicit contact labels without joining numbers across lines."""
    fallback = None
    for line in text.translate(_PHONE_SEPARATORS).splitlines():
        if not any(c.isdigit() for c in line):
            continue
        line = _URL_RE.sub(" ", line)
        if "@" in line:
            line = _EMAIL_RE.sub(" ", line)
        for match in _PHONE_CANDIDATE.finditer(line):
            before = line[max(0, match.start() - 64) : match.start()]
            if _ID_LABEL.search(before):
                continue
            if _PHONE_LABEL.search(before):
                return match.group()
            if fallback is None:
                fallback = match.group()
    return fallback


_NAME_PREFIX = re.compile(r"^(?:full\s+name|name|姓\s*名|नाम|పేరు|பெயர்|ಹೆಸರು)\s*[:\uff1a]\s*", re.I)
_NON_NAME = re.compile(
    r"\b(?:engineer|developer|designer|manager|analyst|scientist|consultant|specialist|"
    r"intern|student|architect|director|executive|profile|summary|objective|details|"
    r"contact|experience|education|projects?|career|qualifications?|certifications?|"
    r"technology|university|college|institute|school|science|engineering|learning|"
    r"personal|adobe|photoshop|certified|marketing|finance|software|technical|product|business|development|"
    r"support|research|assistant|management|resources|service|teacher|computing|"
    r"intelligence|stack|about|front|writer|lead|skills?|resume|curriculum|vitae|email|phone|python|java|sql|"
    r"professional|statement|highlights?|publications?|competencies|languages?|tools?|"
    r"technologies|methodologies|interests?|objectives?|assessment|design|patterns?|"
    r"training|awards?|certificates?|references?|activities|hobbies|employment|"
    r"india|delhi|mumbai|chennai|kolkata|hyderabad|bangalore|bengaluru|pune|address|"
    r"tamil nadu|andhra pradesh|uttar pradesh|west bengal|"
    r"madhya pradesh|maharashtra|telangana|karnataka|kerala|gujarat|rajasthan)\b",
    re.I,
)
_HAN_FIELD = re.compile(
    r"(?:^|[\s|])姓[ \t]*名[ \t]*[:\uff1a][ \t]*([\u4e00-\u9fff]{2,4})(?=$|[\s|,\uff0c])"
)
_HAN_NAME = re.compile(r"[\u4e00-\u9fff]{2,4}")
_HAN_HEADING = re.compile(
    r"简历|资料|个人|信息|教育|工作|经验|经历|评价|技能|项目|联系|意向|求职|简介|基本|工程师|专业|背景|实习|电话|姓名|自我|证书|履历|"
    r"优势|能力|应聘|岗位|大学|学校|邮箱|地址|性别|年龄|出生|学历|应届|毕业|培训|旅游|管理|研究生|爱好|特长|课程|优秀|获奖|设计|北京|上海|深圳|荣誉"
)


# Restrict review suggestions separately from skill/contact line separation.
_CONTACT_EMAIL = re.compile(
    r"(?<![\w@.+'%-])[\w.+'%-]{1,64}@[\w.-]{1,253}\.[a-zA-Z]{2,63}"
    # PDF columns sometimes concatenate an age or phone with the address.
    r"(?:(?![a-zA-Z0-9_@-]|\.[a-zA-Z0-9_-])"
    r"|(?=\d{1,3}\s*(?:岁|years?\b)|(?:\d-?){8,14}\d(?![a-zA-Z0-9_@-])))"
)
_THIRD_PARTY = re.compile(
    r"^\s*[-•*]?\s*(?:(?:(?:professional|personal|work|character|academic)\s+)?"
    r"(?:references?(?!\s+(?:id|number|no)\b)|referees?)\b|emergency\s+contacts?\b|推荐人|紧急联系人)",
    re.I,
)


def _contact_email(text: str) -> str | None:
    """Return the first plausible applicant address without performing DNS lookups."""
    for line in text.splitlines():
        if _THIRD_PARTY.match(line):
            if re.fullmatch(r"\s*references? available (?:on|upon) request[.!]?\s*", line, re.I):
                continue
            break
        if "@" not in line:
            continue
        line = _URL_RE.sub(" ", line)
        for match in _CONTACT_EMAIL.finditer(line):
            before = line[max(0, match.start() - 256) : match.start()]
            if re.search(r"\b[\w.-]+\.[a-zA-Z]{2,}/\S*$", before):
                continue
            if re.search(
                r"\b(?:referee|reference|emergency contact|recruiter|hr|supervisor|mentor)"
                r"(?:\s+(?:e-?mail|contact)(?:\s+address)?)?\s*[:\uff1a\-]?\s*$",
                before,
                re.I,
            ):
                continue
            try:
                validate_email(match.group(), check_deliverability=False)
            except EmailNotValidError:
                continue
            return match.group()
    return None


def _name_from_header(text: str, email: str | None) -> tuple[str | None, str | None]:
    """Suggest a name from an explicit label or the first nonempty line."""
    # Both the header and PDF sidebar search must stop before third-party details.
    prefix = re.split(
        r"(?im)^[ \t]*(?:(?:(?:professional|personal|work|character)\s+)?"
        r"(?:references?|referees?)\b|emergency\s+contact\b|推荐人|紧急联系人)",
        text[:1500],
        maxsplit=1,
    )[0]
    lines = [line.strip() for line in prefix.splitlines() if line.strip()][:12]
    if not lines:
        return None, None
    # A PDF sidebar can put contact fields before the name. Keep labels
    # inside the header and never borrow a name from a reference section.
    name = lines[0]
    labeled = False
    for line in lines:
        if _SECTION_HEADER_RE.fullmatch(line) or re.match(
            r"^(?:work experience|projects?|education|experience)\b",
            line,
            re.I,
        ):
            break
        if _NAME_PREFIX.match(line):
            name = _NAME_PREFIX.sub("", line, count=1).split("|", 1)[0].strip()
            labeled = True
        han_field = _HAN_FIELD.search(line)
        if han_field:
            name = han_field.group(1)
            labeled = True
        if labeled:
            break
    # PDF columns can put the applicant's contact card after the body.
    # Accept a late label only beside the extracted email, before references.
    if not labeled and email:
        pos = prefix.find(email)
        if pos >= 0:
            card = prefix[max(0, pos - 250) : pos + len(email) + 250]
            field = _HAN_FIELD.search(card)
            if field:
                name = field.group(1)
                labeled = True
    name = " ".join(name.split())
    if (
        not name
        or len(name) > 100
        or name.casefold() in {"candidate", "person", "unknown"}
        or _NON_NAME.search(name)
    ):
        return None, None
    if not labeled and (
        name.casefold() in {"new york", "san francisco"}
        or all(len(word) <= 2 and word.isupper() for word in name.split())
    ):
        return None, None
    has_contact = any(_EMAIL_RE.search(line) for line in lines[:5])
    if _HAN_NAME.fullmatch(name):
        # Two short unlabelled lines may be a sidebar item and an applicant.
        # Do not guess which one is the name.
        if (
            not labeled
            and len(lines) > 1
            and _HAN_NAME.fullmatch(lines[1])
            and not _HAN_HEADING.search(lines[1])
        ):
            return None, None
        if _HAN_HEADING.search(name) or (not labeled and not email):
            return None, None
        return name, ""
    if re.search(r"[\u4e00-\u9fff]", name):
        return None, None
    name = re.sub(r"^(?:Dr|Mr|Mrs|Ms|Prof)\.?\s+", "", name, flags=re.I)
    compact = re.sub(r"^([BM])\s+(?=Tech|Sc|Com|Ed)", r"\1.", name, flags=re.I)
    if _extract_degree_info(compact)[0] or _extract_major(name):
        return None, None
    if not labeled and re.search(
        r"\b(?:academic|portfolio|history|achievements?|job|applications?|analyst|analytics|"
        r"trainee|administrator|leader|graduate|social|media|computer|database|team)\b",
        name,
        re.I,
    ):
        return None, None
    words = name.split()
    if len(words) > 5 or _SECTION_HEADER_RE.match(name) or _INSTITUTION_HINT_RE.search(name):
        return None, None
    if not words or not any(len(w.rstrip(".")) > 1 for w in words):
        return None, None
    for word in words:
        if re.fullmatch(r"[A-Z]\.?", word):
            continue
        if not word[0].isalpha() or word[0].islower():
            return None, None
        if len(words) == 1 and not labeled:
            if word.isupper() and len(word) <= 4:
                return None, None
            if not word[0].isupper() and (
                not has_contact or word in {"शिक्षा", "कौशल", "अनुभव", "संपर्क", "परिचय"}
            ):
                return None, None
        if re.search(r"['\u2019-](?:['\u2019-]|$)", word):
            return None, None
        if not all(
            c.isalpha() or unicodedata.category(c).startswith("M") or c in "'\u2019-" for c in word
        ):
            return None, None
    return words[0], " ".join(words[1:])


def extract_profile_fields(
    text: str,
    pdf_links: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, str]]:
    """Extract unverified reviewable profile suggestions and structured education entries."""
    github_url, linkedin_url, portfolio_url, link_sources = _extract_links(text, pdf_links)

    extracted_email = _contact_email(text)

    extracted_phone = _extract_phone(text)

    extracted_first_name, extracted_last_name = _name_from_header(text, extracted_email)

    education_entries = extract_education_entries(text)

    # Pick highest-ranked entry for summary convenience fields (without mixing entries!)
    primary_entry: dict[str, Any] | None = None
    if education_entries:
        primary_entry = max(
            education_entries,
            key=lambda e: (
                _LEVEL_RANK.get(e.get("level") or "", 0),
                1 if e.get("normalized_cgpa_10") is not None else 0,
                e.get("end_year") or 0,
            ),
        )

    grad_year = primary_entry["end_year"] if primary_entry else None
    current_cgpa = primary_entry["normalized_cgpa_10"] if primary_entry else None
    if primary_entry is None:
        explicit_grad_match = _GRAD_YEAR_RE.search(text)
        if explicit_grad_match:
            grad_year = int(explicit_grad_match.group(1))
        cgpa_match = _CGPA_WITH_SCALE_RE.search(text)
        if cgpa_match:
            val, scale = float(cgpa_match.group(1)), float(cgpa_match.group(2))
            if 0 <= val <= scale:
                current_cgpa = round(val / scale * 10.0, 2)

    fields = {
        "first_name": extracted_first_name,
        "last_name": extracted_last_name,
        "email": extracted_email,
        "phone": extracted_phone,
        "github_url": github_url,
        "linkedin_url": linkedin_url,
        "portfolio_url": portfolio_url,
        "current_university": primary_entry.get("institution") if primary_entry else None,
        "education_level": primary_entry.get("level") if primary_entry else None,
        "highest_degree": primary_entry.get("degree") if primary_entry else None,
        "current_major": primary_entry.get("major") if primary_entry else None,
        "current_cgpa": current_cgpa,
        "graduation_year": grad_year,
    }
    return fields, education_entries, link_sources


def extract_unmatched_skill_suggestions(
    text: str,
    matched_skills: list[dict[str, Any]],
    qualifications: list[dict[str, Any]],
    registry: TaxonomyRegistry,
) -> list[dict[str, Any]]:
    """Surface explicit tokens from labeled Skills/Coursework lines not in the catalog."""
    matched_cf = {m["name"].casefold() for m in matched_skills}
    for m in matched_skills:
        matched_cf.add(registry.canonical_name(m["name"]).casefold())
    qual_cf = {q["short"].casefold() for q in qualifications} | {
        q["name"].casefold() for q in qualifications
    }

    suggestions: list[dict[str, Any]] = []
    seen: set[str] = set()
    in_section = False
    for line in allowed_skill_lines(text):
        line_match = SKILLS_LINE_RE.match(line)
        if line_match:
            payload = line_match.group(1) or ""
            in_section = not payload or payload.endswith((",", ";", "|"))
        elif not line or _SECTION_HEADER_RE.match(line) or ":" in line:
            in_section = False
            continue
        elif in_section and not line.endswith("."):
            payload = line.lstrip("-•* ")
        else:
            continue
        for token in re.split(r"[,;|•·]", payload):
            clean = token.strip().strip(".").strip()
            if not clean or len(clean) < 2 or len(clean) > 48:
                continue
            if len(clean.split()) > 5:
                continue
            low = clean.casefold()
            if low in _UNMATCHED_STOPWORDS or low in seen or low in qual_cf:
                continue
            if re.match(r"^\d+(?:\.\d+)?%?$", clean):
                continue
            canon_cf = registry.canonical_name(clean).casefold()
            if registry.is_catalog_skill(clean) or low in matched_cf or canon_cf in matched_cf:
                continue
            seen.add(low)
            suggestions.append(
                {
                    "name": clean,
                    "source_excerpt": line[:140],
                    "kind": "uncataloged_skill_or_topic",
                    "requires_review": True,
                }
            )
            if len(suggestions) >= 25:
                return suggestions
    return suggestions
