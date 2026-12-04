"""Deterministic job-fit, keyword matching and resume evidence extraction.

Pure functions only: no database, no provider access, no AI calls. Every value comes
from the passed-in text or from the user-confirmed skill lists.

Scoring rules are documented in docs/M2_APPLICATION_INTELLIGENCE.md. This module is
the single implementation of those rules.
"""

from __future__ import annotations

import re
from datetime import date

from app.schemas.intelligence import (
    CategoryScore,
    EligibilityConcern,
    JobFit,
    RequirementExtraction,
    ResumeMatch,
    SectionSuggestion,
    SkillMatch,
    SkillRef,
)

# Canonical skill -> aliases. The first alias is only used for matching; the canonical
# name is what the UI displays. Ambiguous one-letter names (R, C) are deliberately absent.
SKILL_LEXICON: dict[str, tuple[str, ...]] = {
    "Python": ("python",),
    "JavaScript": ("javascript",),
    "TypeScript": ("typescript",),
    "Java": ("java",),
    "Kotlin": ("kotlin",),
    "Swift": ("swift",),
    "C++": ("c++",),
    "C#": ("c#", "c sharp"),
    "PHP": ("php",),
    "Ruby": ("ruby",),
    "Scala": ("scala",),
    "Rust": ("rust",),
    "Go": ("golang",),
    "SQL": ("sql",),
    "NoSQL": ("nosql", "no-sql"),
    "PostgreSQL": ("postgresql", "postgres"),
    "MySQL": ("mysql",),
    "SQLite": ("sqlite",),
    "MongoDB": ("mongodb",),
    "Redis": ("redis",),
    "Elasticsearch": ("elasticsearch", "elastic search"),
    "Kafka": ("kafka",),
    "RabbitMQ": ("rabbitmq",),
    "GraphQL": ("graphql",),
    "gRPC": ("grpc",),
    "REST APIs": ("rest api", "rest apis", "restful"),
    "Microservices": ("microservices", "microservice"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure",),
    "Google Cloud": ("google cloud", "gcp"),
    "Linux": ("linux",),
    "Git": ("git", "github", "gitlab"),
    "GitHub Actions": ("github actions",),
    "GitLab CI": ("gitlab ci",),
    "Jenkins": ("jenkins",),
    "CI/CD": ("ci/cd", "cicd", "continuous integration", "continuous delivery"),
    "Django": ("django",),
    "Flask": ("flask",),
    "FastAPI": ("fastapi",),
    "Spring Boot": ("spring boot",),
    "Node.js": ("node.js", "nodejs"),
    "React": ("react", "react.js", "reactjs"),
    "Vue": ("vue", "vue.js", "vuejs"),
    "Angular": ("angular",),
    "Next.js": ("next.js", "nextjs"),
    "HTML": ("html",),
    "CSS": ("css",),
    "Tailwind CSS": ("tailwind", "tailwind css"),
    "Jest": ("jest",),
    "Pytest": ("pytest",),
    "Selenium": ("selenium",),
    "Playwright": ("playwright",),
    "Cypress": ("cypress",),
    "Pandas": ("pandas",),
    "NumPy": ("numpy",),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
    "scikit-learn": ("scikit-learn", "sklearn"),
    "Spark": ("apache spark", "pyspark"),
    "Airflow": ("airflow",),
    "dbt": ("dbt",),
    "Snowflake": ("snowflake",),
    "BigQuery": ("bigquery", "big query"),
    "Redshift": ("redshift",),
    "ETL": ("etl",),
    "Data Pipelines": ("data pipeline", "data pipelines"),
    "Machine Learning": ("machine learning",),
    "Deep Learning": ("deep learning",),
    "NLP": ("nlp", "natural language processing"),
    "LLMs": ("llm", "llms", "large language model", "large language models"),
    "RAG": ("rag", "retrieval augmented generation", "retrieval-augmented generation"),
    "Prompt Engineering": ("prompt engineering",),
    "Vector Databases": ("vector database", "vector databases", "pgvector"),
    "Observability": ("observability",),
    "Prometheus": ("prometheus",),
    "Grafana": ("grafana",),
    "Datadog": ("datadog",),
    "Figma": ("figma",),
    "Jira": ("jira",),
    "Confluence": ("confluence",),
    "Agile": ("agile",),
    "Scrum": ("scrum",),
    "Tableau": ("tableau",),
    "Power BI": ("power bi",),
    "Microsoft Excel": ("microsoft excel", "ms excel"),
    "Salesforce": ("salesforce",),
    "HubSpot": ("hubspot",),
    "SEO": ("seo", "search engine optimization"),
}

_ALIAS_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    skill: tuple(
        re.compile(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", re.IGNORECASE)
        for alias in aliases
    )
    for skill, aliases in SKILL_LEXICON.items()
}

_ACTION = re.compile(
    r"\b(built|build|building|led|lead|leading|designed|design|developed|develop|"
    r"implemented|implement|shipped|ship|owned|own|owning|migrated|migrate|"
    r"optimized|optimised|improved|improve|created|launched|automated|maintained|"
    r"reduced|increased|deployed|architected|delivered|managed|wrote|scaled|"
    r"trained|tested|reviewed|operated|supported)\b",
    re.IGNORECASE,
)
_YEARS = re.compile(
    r"(?:at least\s*)?(\d{1,2})\s*(?:\+|plus)?\s*(?:or (?:more|above)\s*)?(?:years?|yrs?)",
    re.IGNORECASE,
)
_METRICS = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|percent|x|users|requests|ms|seconds|hours)\b", re.I)
_CERTIFICATION = re.compile(
    r"\b(?:certified|certification|certificate|credential|licensed)\b", re.IGNORECASE
)
_RANGE = re.compile(r"(20\d{2})\s*(?:-|\u2013|to)\s*(20\d{2}|present|current|now)", re.IGNORECASE)
_CURRENCY = re.compile(r"(?:[$€£₹]\s?\d[\d,.]*\s?(?:k|m|lpa)?)", re.IGNORECASE)

_JD_SECTIONS: dict[str, tuple[str, ...]] = {
    "preferred": (
        "preferred",
        "preferred qualifications",
        "nice to have",
        "nice-to-have",
        "bonus",
        "desired",
        "good to have",
    ),
    "required": (
        "requirements",
        "required",
        "required qualifications",
        "must have",
        "must-have",
        "qualifications",
        "what you need",
        "what you'll need",
        "what you will need",
        "essential",
        "skills",
    ),
    "responsibilities": (
        "responsibilities",
        "what you'll do",
        "what you will do",
        "what you'll be doing",
        "duties",
        "day to day",
        "the role",
    ),
    "ignore": (
        "benefits",
        "perks",
        "about us",
        "about the company",
        "compensation",
        "equal opportunity",
        "how to apply",
    ),
}

_RESUME_SECTIONS: dict[str, tuple[str, ...]] = {
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
    ),
    "projects": ("projects", "personal projects", "selected projects", "side projects"),
    "skills": (
        "skills",
        "technical skills",
        "technologies",
        "tech stack",
        "core competencies",
    ),
    "education": ("education", "academic background", "academics"),
    "certifications": ("certifications", "certificates", "licenses"),
    "summary": ("summary", "profile", "objective", "about"),
}

_EDUCATION = {
    "doctorate": ("phd", "ph.d", "doctorate", "doctoral"),
    "master": ("master", "masters", "master's", "m.s.", "msc", "m.tech", "mba"),
    "bachelor": (
        "bachelor",
        "bachelors",
        "bachelor's",
        "b.s.",
        "bsc",
        "b.tech",
        "btech",
        "b.e.",
        "undergraduate degree",
    ),
    "associate": ("associate degree", "associate's degree"),
}
_EDUCATION_RANK = {"none": 0, "associate": 1, "bachelor": 2, "master": 3, "doctorate": 4}

_TITLE_STOPWORDS = {
    "senior",
    "junior",
    "lead",
    "staff",
    "principal",
    "engineer",
    "developer",
    "manager",
    "architect",
    "the",
    "and",
    "of",
    "for",
    "a",
    "an",
}

_WEIGHTS = {
    "required_skills": 0.55,
    "preferred_skills": 0.15,
    "experience": 0.15,
    "education": 0.10,
    "role_relevance": 0.05,
}

_EVIDENCE_CAP = 300


def _clean_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in (text or "").replace("\r", "\n").split("\n"):
        line = " ".join(raw.split())
        line = line.lstrip("-\u2022*\u2013\u2014 \t")
        if line:
            lines.append(line)
    return lines


def _inline_sections(text: str) -> str:
    """Put a line break before ``Required:`` when it follows a sentence in one line."""
    phrases = [
        phrase
        for names in (_JD_SECTIONS["required"], _JD_SECTIONS["preferred"])
        for phrase in names
    ]
    pattern = re.compile(
        r"(?<=[.!;])\s+(?=(?:" + "|".join(re.escape(p) for p in phrases) + r")\s*:)",
        re.IGNORECASE,
    )
    return pattern.sub("\n", text or "")


def _normalized_heading(line: str) -> str:
    return line.strip().strip(":").strip().lower()


def _section_of(line: str, sections: dict[str, tuple[str, ...]]) -> str | None:
    head = _normalized_heading(line)
    if len(head) > 70:
        return None
    for key, phrases in sections.items():
        for phrase in phrases:
            if head == phrase or head.startswith(phrase):
                return key
    return None


def _find_skills(line: str) -> list[str]:
    return [
        skill
        for skill, patterns in _ALIAS_PATTERNS.items()
        if any(pattern.search(line) for pattern in patterns)
    ]


def _heading_split(line: str) -> tuple[str | None, str]:
    """Split ``Required: Python, SQL`` into (section, remainder)."""
    if ":" not in line:
        return _section_of(line, _JD_SECTIONS), ""
    head, remainder = line.split(":", 1)
    section = _section_of(head, _JD_SECTIONS)
    if section is None:
        return None, line
    return section, remainder.strip()


def _evidence(line: str) -> str:
    return line[:_EVIDENCE_CAP]


def extract_requirements(
    raw_text: str,
    *,
    required_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
    location: str | None = None,
) -> RequirementExtraction:
    """Extract skills, experience, education and context from a posting.

    User-confirmed skill lists win over extraction for their category. When the posting
    has no requirement headings, skills are treated as required and ``source`` says so.
    """
    lines = _clean_lines(_inline_sections(raw_text))
    required: dict[str, str | None] = {}
    preferred: dict[str, str | None] = {}
    responsibilities: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current = "intro"
    bucket: list[str] = []

    for line in lines:
        section, remainder = _heading_split(line)
        if section is not None:
            if bucket:
                sections.append((current, bucket))
            current = section
            bucket = [remainder] if remainder else []
        else:
            bucket.append(line)
    if bucket:
        sections.append((current, bucket))

    sectioned = any(sec in {"required", "preferred"} for sec, _ in sections)

    if required_skills:
        for skill in required_skills:
            label = _canonical_or_input(skill)
            required.setdefault(label, _input_evidence(skill))
    if preferred_skills:
        for skill in preferred_skills:
            label = _canonical_or_input(skill)
            preferred.setdefault(label, _input_evidence(skill))

    for section, section_lines in sections:
        if section == "required" and not required_skills:
            for line in section_lines:
                for skill in _find_skills(line):
                    required.setdefault(skill, _evidence(line))
        elif section == "preferred" and not preferred_skills:
            for line in section_lines:
                for skill in _find_skills(line):
                    preferred.setdefault(skill, _evidence(line))
        elif section == "responsibilities":
            for line in section_lines:
                if len(line) >= 15 and len(responsibilities) < 10:
                    responsibilities.append(line)

    if not sectioned and not (required_skills or preferred_skills):
        for line in lines:
            for skill in _find_skills(line):
                required.setdefault(skill, _evidence(line))

    for skill in required:
        preferred.pop(skill, None)

    years, years_evidence = _experience_requirement(lines)
    education_level, education_evidence, education_mentioned = _education_requirement(lines)
    work_mode = _work_mode(lines)
    salary_mentions = _salary_mentions(lines)

    if required_skills or preferred_skills:
        has_text_signals = bool(sectioned or years is not None or education_mentioned or work_mode)
        source = "mixed" if has_text_signals else "user_confirmed"
    elif sectioned:
        source = "sections"
    else:
        source = "whole_text"

    return RequirementExtraction(
        source=source,
        required=[SkillRef(skill=skill, evidence=evidence) for skill, evidence in required.items()],
        preferred=[
            SkillRef(skill=skill, evidence=evidence) for skill, evidence in preferred.items()
        ],
        experience_years=years,
        experience_evidence=years_evidence,
        education_level=education_level,
        education_evidence=education_evidence,
        education_mentioned=education_mentioned,
        certifications=_certifications(lines),
        location=location,
        work_mode=work_mode,
        salary_mentions=salary_mentions,
        responsibilities=responsibilities,
    )


def _canonical_or_input(value: str) -> str:
    for skill, patterns in _ALIAS_PATTERNS.items():
        if any(p.search(value) for p in patterns):
            return skill
    return value.strip()[:80]


def _input_evidence(value: str) -> str | None:
    cleaned = value.strip()
    return f"Listed by you: {cleaned}" if cleaned else None


def _experience_requirement(lines: list[str]) -> tuple[int | None, str | None]:
    for line in lines:
        match = _YEARS.search(line)
        if match:
            return int(match.group(1)), _evidence(line)
    return None, None


def _education_requirement(lines: list[str]) -> tuple[str, str | None, bool]:
    for line in lines:
        lowered = line.lower()
        if "degree" in lowered or "b.tech" in lowered or "btech" in lowered:
            for level in ("doctorate", "master", "bachelor", "associate"):
                if any(term in lowered for term in _EDUCATION[level]):
                    return level, _evidence(line), True
            return "none", _evidence(line), True
    return "none", None, False


def _work_mode(lines: list[str]) -> str | None:
    text = " ".join(lines).lower()
    if "hybrid" in text:
        return "hybrid"
    if "remote" in text:
        return "remote"
    if "on-site" in text or "onsite" in text or "in-office" in text or "in office" in text:
        return "on_site"
    return None


def _salary_mentions(lines: list[str]) -> list[str]:
    mentions: list[str] = []
    for line in lines:
        is_salary = re.search(r"salary|compensation|pay range|per annum|lpa", line, re.IGNORECASE)
        currency = _CURRENCY.search(line) and re.search(r"\d", line)
        if (is_salary or currency) and len(mentions) < 3:
            mentions.append(_evidence(line))
    return mentions


def _certifications(lines: list[str]) -> list[SkillRef]:
    found: list[SkillRef] = []
    seen: set[str] = set()
    for line in lines:
        if not _CERTIFICATION.search(line):
            continue
        label = line[:160]
        if label in seen:
            continue
        seen.add(label)
        found.append(SkillRef(skill=label, evidence=_evidence(line)))
        if len(found) == 5:
            break
    return found


def _resume_section_map(lines: list[str]) -> list[str]:
    sections: list[str] = []
    current = "general"
    for line in lines:
        found = _section_of(line, _RESUME_SECTIONS)
        if found:
            current = found
        sections.append(current)
    return sections


def _best_match(
    skill: str,
    lines: list[str],
    section_by_line: list[str],
    *,
    resume_present: bool,
    requirement: str,
) -> SkillMatch:
    if not resume_present:
        return SkillMatch(skill=skill, requirement=requirement, strength="insufficient")
    patterns = _ALIAS_PATTERNS[skill]
    best_index: int | None = None
    best_strength = ""
    for index, line in enumerate(lines):
        if not any(p.search(line) for p in patterns):
            continue
        strength = "strong" if _ACTION.search(line) else "partial"
        if best_index is None or (strength == "strong" and best_strength != "strong"):
            best_index, best_strength = index, strength
        if best_strength == "strong":
            break
    if best_index is None:
        return SkillMatch(skill=skill, requirement=requirement, strength="missing")
    return SkillMatch(
        skill=skill,
        requirement=requirement,
        strength=best_strength,  # type: ignore[arg-type]
        evidence=_evidence(lines[best_index]),
        source_section=section_by_line[best_index],
    )


def _weighted_ratio(matches: list[SkillMatch]) -> float:
    values = {"strong": 1.0, "partial": 0.5, "missing": 0.0}
    return sum(values.get(match.strength, 0.0) for match in matches) / len(matches)


def _resume_experience_years(lines: list[str]) -> int | None:
    stated: list[int] = []
    for line in lines:
        match = re.search(r"(\d{1,2})\+?\s*(?:years?|yrs?)\b", line, re.IGNORECASE)
        if match:
            stated.append(int(match.group(1)))
    computed = 0
    for line in lines:
        for match in _RANGE.finditer(line):
            start = int(match.group(1))
            end_raw = match.group(2).lower()
            end = date.today().year if end_raw in {"present", "current", "now"} else int(end_raw)
            computed += max(0, end - start)
    candidates = [value for value in (max(stated, default=0), computed) if value > 0]
    return min(40, max(candidates)) if candidates else None


def _resume_education(lines: list[str]) -> tuple[str, str | None]:
    for line in lines:
        lowered = line.lower()
        for level in ("doctorate", "master", "bachelor", "associate"):
            if any(term in lowered for term in _EDUCATION[level]):
                return level, _evidence(line)
    return "none", None


def _title_tokens(title: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z+#.]{2,}", title or "")
    return [token.lower() for token in tokens if token.lower() not in _TITLE_STOPWORDS]


def _category(
    key: str,
    label: str,
    *,
    status: str,
    score: float | None,
    detail: str,
) -> CategoryScore:
    return CategoryScore(
        key=key,
        label=label,
        weight=_WEIGHTS[key],
        status=status,  # type: ignore[arg-type]
        score=score,
        detail=detail,
    )


def _skill_category(
    key: str,
    label: str,
    matches: list[SkillMatch],
    *,
    resume_present: bool,
    empty_detail: str,
) -> CategoryScore:
    if not matches:
        return _category(key, label, status="not_specified", score=None, detail=empty_detail)
    if not resume_present:
        return _category(
            key,
            label,
            status="insufficient_evidence",
            score=None,
            detail="No resume text is available, so these requirements are not scored.",
        )
    ratio = _weighted_ratio(matches)
    strong = sum(1 for match in matches if match.strength == "strong")
    partial = sum(1 for match in matches if match.strength == "partial")
    missing = sum(1 for match in matches if match.strength == "missing")
    return _category(
        key,
        label,
        status="scored",
        score=ratio,
        detail=(
            f"{strong} strong, {partial} partial, {missing} missing "
            f"of {len(matches)} {label.lower()}."
        ),
    )


def _experience_category(
    requirements: RequirementExtraction, resume_text: str
) -> tuple[CategoryScore, EligibilityConcern | None]:
    if requirements.experience_years is None:
        return (
            _category(
                "experience",
                "Experience",
                status="not_specified",
                score=None,
                detail="The posting does not state a minimum number of years.",
            ),
            None,
        )
    resume_years = _resume_experience_years(_clean_lines(resume_text))
    if not resume_text.strip():
        return (
            _category(
                "experience",
                "Experience",
                status="insufficient_evidence",
                score=None,
                detail="No resume text is available to verify experience.",
            ),
            EligibilityConcern(
                kind="experience",
                status="needs_review",
                detail=(
                    f"The posting asks for {requirements.experience_years}+ years; "
                    "add a resume to verify this."
                ),
            ),
        )
    if resume_years is None:
        return (
            _category(
                "experience",
                "Experience",
                status="insufficient_evidence",
                score=None,
                detail="The resume does not state years or dated roles, so it is not scored.",
            ),
            EligibilityConcern(
                kind="experience",
                status="needs_review",
                detail=(
                    f"The posting asks for {requirements.experience_years}+ years; the resume "
                    "has no dated roles or stated years to verify this."
                ),
            ),
        )
    required = requirements.experience_years
    satisfied = resume_years >= required
    return (
        _category(
            "experience",
            "Experience",
            status="scored",
            score=1.0 if satisfied else 0.0,
            detail=f"{resume_years} years found in the resume; {required}+ requested.",
        ),
        EligibilityConcern(
            kind="experience",
            status="satisfied" if satisfied else "missing",
            detail=(
                f"Posting asks for {required}+ years; resume evidence suggests about "
                f"{resume_years} years."
            ),
        ),
    )


def _education_category(
    requirements: RequirementExtraction, resume_text: str
) -> tuple[CategoryScore, EligibilityConcern | None]:
    if not requirements.education_mentioned:
        return (
            _category(
                "education",
                "Education",
                status="not_specified",
                score=None,
                detail="The posting does not state an education requirement.",
            ),
            None,
        )
    if not resume_text.strip():
        return (
            _category(
                "education",
                "Education",
                status="insufficient_evidence",
                score=None,
                detail="No resume text is available to verify education.",
            ),
            EligibilityConcern(
                kind="education",
                status="needs_review",
                detail="The posting mentions a degree; add a resume to verify it.",
            ),
        )
    resume_level, _evidence_text = _resume_education(_clean_lines(resume_text))
    required_level = requirements.education_level
    if required_level == "none":
        return (
            _category(
                "education",
                "Education",
                status="insufficient_evidence",
                score=None,
                detail="The posting mentions a degree but not which level, so it is not scored.",
            ),
            EligibilityConcern(
                kind="education",
                status="needs_review",
                detail="The posting mentions a degree without a level; confirm the requirement.",
            ),
        )
    if resume_level == "none":
        return (
            _category(
                "education",
                "Education",
                status="scored",
                score=0.0,
                detail="No degree evidence was found in the resume.",
            ),
            EligibilityConcern(
                kind="education",
                status="needs_review",
                detail=(
                    f"The posting asks for a {required_level} degree; no degree was found in "
                    "the resume. Confirm before applying."
                ),
            ),
        )
    satisfied = _EDUCATION_RANK[resume_level] >= _EDUCATION_RANK[required_level]
    return (
        _category(
            "education",
            "Education",
            status="scored",
            score=1.0 if satisfied else 0.0,
            detail=f"Resume shows {resume_level}; posting asks for {required_level}.",
        ),
        EligibilityConcern(
            kind="education",
            status="satisfied" if satisfied else "missing",
            detail=(
                f"Posting asks for {required_level}; resume shows {resume_level}."
                + ("" if satisfied else " This may be a gap.")
            ),
        ),
    )


def _role_category(title: str, resume_text: str) -> CategoryScore:
    tokens = _title_tokens(title)
    if not tokens:
        return _category(
            "role_relevance",
            "Role relevance",
            status="not_specified",
            score=None,
            detail="The job title has no distinctive words to compare.",
        )
    if not resume_text.strip():
        return _category(
            "role_relevance",
            "Role relevance",
            status="insufficient_evidence",
            score=None,
            detail="No resume text is available for comparison.",
        )
    lowered = resume_text.lower()
    present = [token for token in tokens if token in lowered]
    return _category(
        "role_relevance",
        "Role relevance",
        status="scored",
        score=len(present) / len(tokens),
        detail=f"Title terms found in the resume: {', '.join(present) or 'none'}.",
    )


def _overall(categories: list[CategoryScore]) -> int | None:
    scored = [category for category in categories if category.status == "scored"]
    # Title words alone are not requirement evidence: a fit score needs at least one
    # substantive category (skills, experience or education).
    if not any(category.key != "role_relevance" for category in scored):
        return None
    weight = sum(category.weight for category in scored)
    return round(100 * sum(category.weight * (category.score or 0) for category in scored) / weight)


def _recommendation(score: int | None, resume_present: bool) -> str:
    if not resume_present:
        return "Add a resume version to score this job against your profile."
    if score is None:
        return "Not enough structured information to score this job. Review the posting manually."
    if score >= 75:
        return "Strong potential opportunity. Review the remaining gaps before applying."
    if score >= 50:
        return "Reasonable fit. Close the gaps or tailor your resume before applying."
    return "Weak fit on the extracted requirements. Consider whether this role is worth the effort."


def assess(
    *,
    title: str,
    requirements: RequirementExtraction,
    resume_text: str,
) -> tuple[JobFit, ResumeMatch]:
    """Score a job fit and a resume match from already-extracted requirements."""
    resume_present = len(resume_text.strip()) >= 30
    lines = _clean_lines(resume_text)
    section_by_line = _resume_section_map(lines) if lines else []

    required_matches = [
        _best_match(
            item.skill,
            lines,
            section_by_line,
            resume_present=resume_present,
            requirement="required",
        )
        for item in requirements.required
    ]
    preferred_matches = [
        _best_match(
            item.skill,
            lines,
            section_by_line,
            resume_present=resume_present,
            requirement="preferred",
        )
        for item in requirements.preferred
    ]

    required_category = _skill_category(
        "required_skills",
        "Required skills",
        required_matches,
        resume_present=resume_present,
        empty_detail="No required skills were found in the posting text.",
    )
    preferred_category = _skill_category(
        "preferred_skills",
        "Preferred skills",
        preferred_matches,
        resume_present=resume_present,
        empty_detail="No preferred skills were found in the posting text.",
    )
    experience_category, experience_concern = _experience_category(requirements, resume_text)
    education_category, education_concern = _education_category(requirements, resume_text)
    role_category = _role_category(title, resume_text)

    categories = [
        required_category,
        preferred_category,
        experience_category,
        education_category,
        role_category,
    ]
    fit_score = _overall(categories)

    missing_data: list[str] = []
    if not resume_present:
        missing_data.append("resume")
    if not requirements.required and not requirements.preferred:
        missing_data.append("job_requirements")

    eligibility = [
        concern for concern in (experience_concern, education_concern) if concern is not None
    ]
    explanation = " ".join(
        category.detail for category in categories if category.status != "not_specified"
    )
    fit = JobFit(
        score=fit_score,
        status="ok" if fit_score is not None else "insufficient_information",
        categories=categories,
        matches=[*required_matches, *preferred_matches],
        eligibility=eligibility,
        recommendation=_recommendation(fit_score, resume_present),
        explanation=explanation,
        missing_data=missing_data,
    )

    coverage_required = (
        _weighted_ratio(required_matches) if required_matches and resume_present else None
    )
    coverage_preferred = (
        _weighted_ratio(preferred_matches) if preferred_matches and resume_present else None
    )
    match_score = _match_score(
        coverage_required,
        coverage_preferred,
        experience_category,
        education_category,
        has_requirements=bool(required_matches or preferred_matches),
        resume_present=resume_present,
    )

    missing_keywords = [
        match.skill
        for match in (*required_matches, *preferred_matches)
        if match.strength == "missing"
    ]
    suggestions = _suggestions(required_matches, preferred_matches, resume_text)
    match_explanation = _match_explanation(
        coverage_required, coverage_preferred, missing_keywords, resume_present
    )
    match = ResumeMatch(
        score=match_score,
        status="ok" if match_score is not None else "insufficient_information",
        required_coverage=round(coverage_required, 4) if coverage_required is not None else None,
        preferred_coverage=(
            round(coverage_preferred, 4) if coverage_preferred is not None else None
        ),
        matches=[*required_matches, *preferred_matches],
        missing_keywords=missing_keywords,
        sections_to_improve=suggestions,
        explanation=match_explanation,
        missing_data=missing_data,
    )
    return fit, match


def _match_score(
    required: float | None,
    preferred: float | None,
    experience: CategoryScore,
    education: CategoryScore,
    *,
    has_requirements: bool,
    resume_present: bool,
) -> int | None:
    if not resume_present or not has_requirements:
        return None
    parts: list[tuple[float, float]] = []
    if required is not None:
        parts.append((0.50, required))
    if preferred is not None:
        parts.append((0.20, preferred))
    if experience.status == "scored" and experience.score is not None:
        parts.append((0.15, experience.score))
    if education.status == "scored" and education.score is not None:
        parts.append((0.15, education.score))
    if not parts:
        return None
    weight = sum(item[0] for item in parts)
    return round(100 * sum(item[0] * item[1] for item in parts) / weight)


def _suggestions(
    required: list[SkillMatch], preferred: list[SkillMatch], resume_text: str
) -> list[SectionSuggestion]:
    suggestions: list[SectionSuggestion] = []
    missing_required = [
        match.skill for match in required if match.strength in {"missing", "insufficient"}
    ]
    if missing_required:
        suggestions.append(
            SectionSuggestion(
                title="Add evidence for missing requirements",
                detail=(
                    "The posting asks for "
                    + ", ".join(missing_required[:5])
                    + ". Add concrete examples in Experience or Projects only where true."
                ),
            )
        )
    weak = [match.skill for match in (*required, *preferred) if match.strength == "partial"]
    if weak:
        suggestions.append(
            SectionSuggestion(
                title="Strengthen weak matches",
                detail=(
                    "These keywords appear without action context: "
                    + ", ".join(weak[:5])
                    + ". Describe where and how you used them."
                ),
            )
        )
    if resume_text.strip() and not _METRICS.search(resume_text):
        suggestions.append(
            SectionSuggestion(
                title="Add measurable outcomes",
                detail="No numbers or percentages were found; quantify impact where it is true.",
            )
        )
    if not suggestions:
        suggestions.append(
            SectionSuggestion(
                title="Keep the resume focused",
                detail="Every extracted requirement is matched. Check the posting for context the "
                "text may not capture.",
            )
        )
    return suggestions[:3]


def _match_explanation(
    required: float | None,
    preferred: float | None,
    missing_keywords: list[str],
    resume_present: bool,
) -> str:
    if not resume_present:
        return "Add a resume version to calculate keyword coverage."
    if required is None and preferred is None:
        return "No skills could be extracted from the posting, so keyword coverage is unavailable."
    parts: list[str] = []
    if required is not None:
        parts.append(f"Required coverage {round(required * 100)}%")
    if preferred is not None:
        parts.append(f"preferred coverage {round(preferred * 100)}%")
    text = " · ".join(parts) + "."
    if missing_keywords:
        text += " Missing keywords: " + ", ".join(missing_keywords[:8]) + "."
    return text
