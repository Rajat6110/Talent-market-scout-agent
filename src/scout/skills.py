"""Skill canonicalisation (pure Python) and a keyword extractor used as the LLM fallback.

The LLM extracts free-text skills per posting; this module merges spelling variants
("Postgres" / "PostgreSQL", "MS Excel" / "Excel", "k8s" / "Kubernetes") so each skill is
counted once per posting.
"""

from __future__ import annotations

import re

# lower-cased, punctuation-normalised alias -> canonical display name
ALIASES: dict[str, str] = {
    # data / analytics
    "sql": "SQL", "structured query language": "SQL", "t sql": "T-SQL", "tsql": "T-SQL", "pl sql": "PL/SQL", "plsql": "PL/SQL",
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "postgre sql": "PostgreSQL", "psql": "PostgreSQL",
    "mysql": "MySQL", "my sql": "MySQL", "ms sql": "SQL Server", "mssql": "SQL Server", "sql server": "SQL Server",
    "excel": "Excel", "ms excel": "Excel", "microsoft excel": "Excel", "advanced excel": "Excel", "advance excel": "Excel",
    "power bi": "Power BI", "powerbi": "Power BI", "ms power bi": "Power BI", "microsoft power bi": "Power BI",
    "tableau": "Tableau", "looker": "Looker", "looker studio": "Looker Studio", "google data studio": "Looker Studio",
    "qlik": "Qlik", "qlikview": "Qlik", "qlik sense": "Qlik",
    "python": "Python", "python3": "Python", "pandas": "Pandas", "numpy": "NumPy", "r": "R", "r programming": "R",
    "statistics": "Statistics", "statistical analysis": "Statistics", "stats": "Statistics",
    "a b testing": "A/B testing", "ab testing": "A/B testing", "a/b testing": "A/B testing",
    "google analytics": "Google Analytics", "ga4": "Google Analytics",
    "etl": "ETL", "elt": "ETL", "data visualisation": "Data visualisation", "data visualization": "Data visualisation",
    "dashboarding": "Dashboards", "dashboards": "Dashboards", "dashboard": "Dashboards",
    "bigquery": "BigQuery", "big query": "BigQuery", "snowflake": "Snowflake", "vba": "VBA", "excel vba": "VBA",
    "machine learning": "Machine Learning", "ml": "Machine Learning", "deep learning": "Deep Learning",
    "tensorflow": "TensorFlow", "pytorch": "PyTorch", "scikit learn": "scikit-learn", "sklearn": "scikit-learn",
    "nlp": "NLP", "natural language processing": "NLP",
    "spark": "Apache Spark", "apache spark": "Apache Spark", "pyspark": "PySpark", "airflow": "Airflow", "apache airflow": "Airflow",
    "kafka": "Kafka", "apache kafka": "Kafka", "dbt": "dbt", "databricks": "Databricks", "hadoop": "Hadoop",
    # software
    "javascript": "JavaScript", "js": "JavaScript", "java script": "JavaScript", "ecmascript": "JavaScript",
    "typescript": "TypeScript", "ts": "TypeScript", "java": "Java", "c#": "C#", "c sharp": "C#", "csharp": "C#",
    ".net": ".NET", "dotnet": ".NET", "net core": ".NET", "asp net": ".NET", "c++": "C++", "cpp": "C++",
    "go": "Go", "golang": "Go", "rust": "Rust", "ruby": "Ruby", "ruby on rails": "Ruby on Rails", "rails": "Ruby on Rails",
    "php": "PHP", "kotlin": "Kotlin", "swift": "Swift", "scala": "Scala",
    "react": "React", "react js": "React", "reactjs": "React", "react.js": "React",
    "angular": "Angular", "angularjs": "Angular", "vue": "Vue.js", "vue js": "Vue.js", "vuejs": "Vue.js",
    "node": "Node.js", "node js": "Node.js", "nodejs": "Node.js", "node.js": "Node.js",
    "django": "Django", "flask": "Flask", "fastapi": "FastAPI", "spring": "Spring", "spring boot": "Spring Boot",
    "aws": "AWS", "amazon web services": "AWS", "azure": "Azure", "microsoft azure": "Azure",
    "gcp": "GCP", "google cloud": "GCP", "google cloud platform": "GCP",
    "docker": "Docker", "kubernetes": "Kubernetes", "k8s": "Kubernetes", "terraform": "Terraform",
    "ci cd": "CI/CD", "ci/cd": "CI/CD", "cicd": "CI/CD", "git": "Git", "github": "Git",
    "microservices": "Microservices", "micro services": "Microservices",
    "rest": "REST APIs", "rest api": "REST APIs", "rest apis": "REST APIs", "restful apis": "REST APIs", "graphql": "GraphQL",
    "linux": "Linux", "mongodb": "MongoDB", "mongo": "MongoDB", "redis": "Redis",
    # business / general
    "jira": "Jira", "agile": "Agile", "scrum": "Scrum", "requirements gathering": "Requirements gathering",
    "stakeholder management": "Stakeholder management", "bpmn": "BPMN", "salesforce": "Salesforce", "crm": "CRM",
    "p&l": "P&L", "p l": "P&L", "budgeting": "Budgeting", "team leadership": "Team leadership", "project management": "Project management",
    # engineering
    "autocad": "AutoCAD", "auto cad": "AutoCAD", "civil 3d": "Civil 3D", "microstation": "MicroStation",
    "solidworks": "SolidWorks", "solid works": "SolidWorks", "gd&t": "GD&T", "gd t": "GD&T", "fea": "FEA",
    "finite element analysis": "FEA", "ansys": "ANSYS", "hvac": "HVAC", "pe license": "PE license", "pe": "PE license",
    "eit": "EIT", "stormwater design": "Stormwater design", "txdot standards": "TxDOT standards",
    "manufacturing processes": "Manufacturing processes",
    # healthcare
    "bls": "BLS", "basic life support": "BLS", "acls": "ACLS", "pals": "PALS", "rn license": "RN license",
    "registered nurse license": "RN license", "emr": "EMR", "ehr": "EMR", "epic": "Epic", "epic emr": "Epic",
    "patient care": "Patient care", "iv therapy": "IV therapy", "telemetry": "Telemetry", "bsn": "BSN",
    # actuarial
    "actuarial exams": "Actuarial exams", "ifoa": "IFoA", "prophet": "Prophet", "pricing": "Pricing", "reserving": "Reserving",
    "irdai regulations": "IRDAI regulations",
}

# generic filler the LLM sometimes returns; never counted as a skill
_JUNK = {
    "communication", "communication skills", "strong communication skills", "attention to detail", "team player",
    "teamwork", "hard working", "self motivated", "problem solving", "good communication", "", "skills", "experience",
}

_PUNCT = re.compile(r"[^a-z0-9+#&./ ]+")


def _norm(s: str) -> str:
    s = s.lower().strip()
    s = s.replace("-", " ").replace("_", " ")
    s = _PUNCT.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip(" .")


def canonical(skill: str) -> str | None:
    """Canonical display name for a raw skill string, or None for junk."""
    if not skill or len(skill) > 60:
        return None
    n = _norm(skill)
    if n in _JUNK or len(n) < 1:
        return None
    if n in ALIASES:
        return ALIASES[n]
    n2 = n.replace(" ", "")
    for k, v in ALIASES.items():
        if k.replace(" ", "") == n2:
            return v
    # unknown skill: keep it, title-cased if it was all lower-case
    s = skill.strip().strip(".")
    return s if any(c.isupper() for c in s) else s.title()


def canonicalise_list(skills: list[str]) -> list[str]:
    """Canonicalise and dedupe one posting's skills (count once per posting)."""
    seen, out = set(), []
    for s in skills:
        c = canonical(s)
        if c and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out


# keyword extractor ------------------------------------------------------------------------
# single-letter / ambiguous aliases are excluded from free-text matching to avoid noise
_AMBIGUOUS = {"r", "go", "ts", "pe", "ml", "rest", "spring", "node", "pricing", "stats", "epic", "crm", "git"}
_KEYWORD_PATTERNS = [
    (re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"), canon)
    for alias, canon in sorted(ALIASES.items(), key=lambda kv: -len(kv[0]))
    if alias not in _AMBIGUOUS
]
_CASE_SENSITIVE = [(re.compile(r"(?<![A-Za-z0-9])R(?![A-Za-z0-9+#])"), "R"), (re.compile(r"\bGo(lang)?\b(?! ahead| to)"), "Go"),
                   (re.compile(r"\bEpic\b"), "Epic"), (re.compile(r"\bPE license\b"), "PE license"), (re.compile(r"\bGit\b"), "Git"),
                   (re.compile(r"\bCRM\b"), "CRM")]


def keyword_skills(text: str) -> list[str]:
    """Deterministic skill extraction from free text (fallback when the LLM fails/offline)."""
    low = " " + _norm(text) + " "
    found: list[str] = []
    for pat, canon in _KEYWORD_PATTERNS:
        if pat.search(low) and canon not in found:
            found.append(canon)
    for pat, canon in _CASE_SENSITIVE:
        if pat.search(text) and canon not in found:
            found.append(canon)
    return found
