import datetime as dt

from job_radar.extract import extract
from job_radar.match import in_notes, judge

TODAY = dt.date(2026, 12, 24)
PROFILE = {
    "skills": ["Python", "SQL", "Git"], "languages": {"English": "C1", "Turkish": "B1"}, "max_years": 1,
    "stretch_years": 3, "needs_work_permit": True,
}


def check(title="Developer", text="Python, SQL, Git", days=5, geo="in_turkiye", page="listed"):
    job = {
        "title": title, "company": "Acme", "posted_on": TODAY - dt.timedelta(days=days), "geo": geo,
        "geo_evidence": "Location: Istanbul", "employer_page": page,
        "result": extract(title, "Istanbul", text, geo != "in_turkiye").model_dump(),
    }
    return judge(job, PROFILE, TODAY)


def test_groups():
    assert check("Junior Developer").group == "clear"
    assert check().group == "possible"
    assert check(text="Python, SQL, Git\n3 years of experience").group == "stretch"
    assert check("Developer Intern").group == "intern"
    assert check("Junior Developer", geo="remote_unclear").group == "unclear"
    assert check("Junior Developer", page="missing").group == "check"
    assert check("Junior Developer", days=400).group == "check"


def test_bad_fits_are_dropped():
    assert check("Senior Developer") is None
    assert check(text="Python, SQL, Git\n6 years of experience") is None
    assert check(text="Java, Kotlin, Scala") is None


def test_junior_title_survives_a_high_number():
    assert check("Junior Developer", "5 years of experience with Python").group == "stretch"


def test_reasons_and_warnings():
    match = check("Junior Developer", "Python and Java\nFluent Turkish\nHired as a contractor\nYou need a valid work permit")
    assert match.have == ["Python"]
    assert match.missing == ["Java"]
    assert len(match.warnings) == 3
    assert match.score < check("Junior Developer", "Python and Java").score


def test_notes_need_the_whole_company_name():
    assert in_notes("Acme", ["Nothing", "Applied to **Acme**"]) == "line 2"
    assert not in_notes("Acme", ["Acmeville"])
