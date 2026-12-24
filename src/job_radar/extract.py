"""Turn a posting into structured requirements.

The rules here are the free baseline. A language model can be added later as a second extractor that
returns the same Extraction shape, so both can be scored against the same hand-checked sample.
"""

import re
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .rules import first_line, fold, is_senior, sentences

RULES_VERSION = "rules-3"  # raise this when a rule changes, so cached results are made again


class Extraction(BaseModel):
    """"not_stated" and None are real answers. They mean the posting does not say."""

    model_config = ConfigDict(extra="forbid")

    years_min: int | None = Field(default=None, ge=0, le=20)
    seniority: Literal["intern", "new_grad", "junior", "mid", "senior", "not_stated"] = "not_stated"
    languages: list[str] = []
    skills: list[str] = []
    work_mode: Literal["onsite", "hybrid", "remote", "not_stated"] = "not_stated"
    work_permit: Literal["sponsored", "must_already_have", "not_stated"] = "not_stated"
    hiring: Literal["contractor", "employer_of_record", "not_stated"] = "not_stated"
    evidence: dict[str, str] = {}


SKILLS = {
    "Python": r"\bpython\b", "SQL": r"\bsql\b|\bt-sql|pl/sql", "Java": r"\bjava\b", "JavaScript": r"\bjavascript\b|\bjs\b",
    "TypeScript": r"\btypescript\b", "C#": r"\bc#|\bc sharp\b", ".NET": r"\.net\b|\bdotnet\b", "C++": r"\bc\+\+",
    "Go": r"\bgolang\b|\bGo\b(?=\s*[,/)]|\s+(?:and|or|programming|developer|services?)\b)", "Rust": r"\brust\b",
    "PHP": r"\bphp\b", "Ruby": r"\bruby\b", "Kotlin": r"\bkotlin\b", "Swift": r"\bswift\b(?!ly)", "Scala": r"\bscala\b",
    "React": r"\breact(?:\.?js)?\b(?! native)", "React Native": r"\breact native\b", "Angular": r"\bangular",
    "Vue": r"\bvue(?:\.?js)?\b", "Next.js": r"\bnext\.?js\b", "Node.js": r"\bnode(?:\.?js)?\b", "Flutter": r"\bflutter\b",
    "Unity": r"\bunity\b(?! catalog)", "Unreal": r"\bunreal\b", "Android": r"\bandroid\b", "iOS": r"\bios\b",
    "FastAPI": r"\bfastapi\b", "Django": r"\bdjango\b", "Flask": r"\bflask\b", "Spring": r"\bspring(?: ?boot)?\b",
    "Laravel": r"\blaravel\b", "REST APIs": r"\brest(?:ful)?\b(?=[ -]?(?:api|service|/|,|\)))", "GraphQL": r"\bgraphql\b",
    "Microservices": r"\bmicro-?services?\b|mikroservis", "PostgreSQL": r"\bpostgres(?:ql)?\b", "MySQL": r"\bmysql\b",
    "SQL Server": r"\bsql server\b|\bmssql\b", "Oracle": r"\boracle\b", "MongoDB": r"\bmongo(?:db)?\b",
    "Redis": r"\bredis\b", "Elasticsearch": r"\belastic ?search\b", "Kafka": r"\bkafka\b", "RabbitMQ": r"\brabbitmq\b",
    "Spark": r"\b(?:apache |py)?spark\b", "Airflow": r"\bairflow\b", "dbt": r"\bdbt\b", "Snowflake": r"\bsnowflake\b",
    "BigQuery": r"\bbig ?query\b", "Databricks": r"\bdatabricks\b", "ETL": r"\betl\b|\belt\b|data pipelines?",
    "Power BI": r"\bpower ?bi\b", "Tableau": r"\btableau\b", "Excel": r"\b(?:ms |microsoft )?Excel\b(?! (?:in|at)\b)",
    "Pandas": r"\bpandas\b", "PyTorch": r"\bpytorch\b", "TensorFlow": r"\btensorflow\b",
    "Machine learning": r"\bmachine learning\b|makine öğrenmesi", "LLMs": r"\bllms?\b|large language model",
    "RAG": r"\brag\b|retrieval.augmented", "AI agents": r"\bai agents?\b|\bagentic\b", "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b|\bk8s\b", "Terraform": r"\bterraform\b", "AWS": r"\baws\b|amazon web services",
    "Azure": r"\bazure\b", "Google Cloud": r"\bgcp\b|google cloud", "Linux": r"\blinux\b",
    "CI/CD": r"\bci ?/ ?cd\b|continuous integration", "Git": r"\bgit\b", "GitHub Actions": r"\bgithub actions\b",
    "Automated testing": r"\b(?:unit|automated|integration) test|test automation|\bpytest\b|\bselenium\b|\bplaywright\b",
}
CASE_SENSITIVE = {"Go", "Excel"}
SKILL_PATTERNS = {name: re.compile(p, 0 if name in CASE_SENSITIVE else re.I) for name, p in SKILLS.items()}

LANGUAGES = {
    "English": r"english|ingilizce", "Turkish": r"turkish|türkçe", "German": r"\bgerman\b|almanca",
    "Arabic": r"arabic|arapça", "Russian": r"russian|rusça", "French": r"\bfrench\b|fransızca",
}
LANGUAGE_CONTEXT = (
    r"fluen|proficien|command|native|speak|spoken|written|verbal|communicat|level|good|excellent|strong|advanced"
    r"|\b[abc][12]\b|seviye|iyi|ileri|akıcı|yazılı|sözlü|hakim|bilen"
)

NUMBER = r"(?<![\d.,])(\d{1,2})(?:[.,]5)?\s*(?:\+|plus)?\s*(?:(?:-|–|to|ile)\s*\d{1,2}\s*\+?\s*)?"
YEARS = re.compile(NUMBER + r"(?:years?|yrs?|yil)\b", re.I)
EXPERIENCE = re.compile(
    r"experience|deneyim|tecrübe|background|working (?:with|in|as)|professional|hands-on|industry"
    r"|\d\s*\+\s*years? (?:of|in|building|working|with)|years? (?:of|in) \w+ (?:development|engineering|programming)",
    re.I,
)
NOT_YEARS = re.compile(
    r"years? (?:ago|old|in a row|of (?:growth|success|innovation|history))|founded|since \d{4}|over the (?:last|past)"
    r"|anniversary|we have|our (?:team|company)|yaşında|yıldır|\d year (?:contract|warranty)",
    re.I,
)
OPTIONAL = re.compile(r"nice to have|preferred|a plus|bonus|ideally|tercihen", re.I)
NEW_GRAD = (
    r"new.?grad|recent graduate|fresh graduate|graduate (?:program|software|engineer|developer)|yeni mezun"
    r"|no (?:prior |previous )?experience (?:is )?(?:required|needed|necessary)|entry.level"
)


def years_required(text: str) -> tuple[int | None, str]:
    """Largest number of years among the required lines, because every requirement must be met."""
    best: tuple[int | None, str] = (None, "")
    for line in sentences(text):
        folded = fold(line)
        if not EXPERIENCE.search(folded) or NOT_YEARS.search(folded) or OPTIONAL.search(folded):
            continue
        # Only the first number in a line. A second one is often about something else.
        if match := YEARS.search(folded):
            years = int(match.group(1))
            if years <= 15 and (best[0] is None or years > best[0]):
                best = years, line[:240]
    return best


def seniority_of(title: str, text: str, years: int | None) -> tuple[str, str]:
    name = fold(title)
    if re.search(r"\bintern(?:ship)?\b|stajyer|\bstaj\b|working student", name, re.I):
        return "intern", title
    if is_senior(title):
        return "senior", title
    if re.search(NEW_GRAD, name, re.I):
        return "new_grad", title
    if re.search(r"\bjunior\b|\bjr\b", name, re.I):
        return "junior", title
    if re.search(r"\bmid\b|mid-?level|intermediate|\bmedior\b", name, re.I):
        return "mid", title
    if years is not None:
        level = "senior" if years >= 5 else "mid" if years >= 2 else "junior"
        return level, f"{years} years asked for"
    line = first_line(NEW_GRAD, text)
    return ("new_grad", line) if line else ("not_stated", "")


def extract(title: str, location: str, text: str, is_remote: bool) -> Extraction:
    evidence: dict[str, str] = {}
    years, line = years_required(text)
    if line:
        evidence["years_min"] = line
    seniority, line = seniority_of(title, text, years)
    if line:
        evidence["seniority"] = line
    body = f"{title}\n{text}"
    skills = [name for name, pattern in SKILL_PATTERNS.items() if pattern.search(body)]
    languages = [
        name for name, pattern in LANGUAGES.items()
        if any(re.search(pattern, s, re.I) and re.search(LANGUAGE_CONTEXT, s, re.I) for s in sentences(text))
    ]
    hybrid = first_line(r"\bhybrid\b|hibrit", f"{title}\n{location}\n{text}")
    onsite = first_line(r"\bon-?site\b|in-office|from (?:the|our) office|ofisten", f"{title}\n{location}\n{text}")
    mode, line = ("remote", location) if is_remote else ("hybrid", hybrid) if hybrid else ("onsite", onsite)
    work_mode = mode if line or is_remote else "not_stated"
    if line:
        evidence["work_mode"] = line
    refused = first_line(
        r"(?:not|unable to|cannot|can't|don't|no)\b[^.\n]{0,40}sponsor"
        r"|must (?:already )?(?:have|hold)[^.\n]{0,40}(?:work permit|right to work|work authori[sz]ation)"
        r"|(?:valid|existing) work permit|legally authori[sz]ed to work"
        r"|u\.?s\.? citizenship|authori[sz]ed to work from",
        text,
    )
    if re.search(r"employment in the (?:us|u\.s\.|united states)\b|(?:us|u\.s\.) applicants", refused, re.I):
        refused = ""  # a rule for applicants in the US only
    offered = first_line(
        r"(?:visa|work permit)[^.\n]{0,30}(?:sponsorship|support)|we (?:can |do |will )?sponsor|relocation and visa", text
    )
    permit = "must_already_have" if refused else "sponsored" if offered else "not_stated"
    if refused or offered:
        evidence["work_permit"] = refused or offered
    record = first_line(r"employer.of.record|\beor\b", text)
    contractor = first_line(
        r"independent contractor|contractor (?:agreement|basis|position|role)|(?:as|be) (?:an? )?(?:\w+ )?contractors?\b"
        r"|b2b contract|freelance",
        text,
    )
    hiring = "employer_of_record" if record else "contractor" if contractor else "not_stated"
    if record or contractor:
        evidence["hiring"] = record or contractor
    return Extraction(
        years_min=years, seniority=seniority, languages=languages, skills=skills, work_mode=work_mode,
        work_permit=permit, hiring=hiring, evidence=evidence,
    )


def extract_new(conn: psycopg.Connection) -> int:
    """Extract every open job whose text has no cached result yet."""
    todo = conn.execute(
        "select distinct on (content_hash) content_hash, title, location, description, is_remote from jobs j"
        " where closed_at is null and not exists (select 1 from extractions e"
        " where e.content_hash = j.content_hash and e.extractor = %s)",
        (RULES_VERSION,),
    ).fetchall()
    with conn.transaction():
        for job in todo:
            result = extract(job["title"], job["location"], job["description"], job["is_remote"])
            conn.execute(
                "insert into extractions (content_hash, extractor, result) values (%s, %s, %s) on conflict do nothing",
                (job["content_hash"], RULES_VERSION, Jsonb(result.model_dump())),
            )
    # After a big load the planner has old numbers and can pick a very slow plan.
    conn.execute("analyze jobs, boards, extractions")
    return len(todo)
