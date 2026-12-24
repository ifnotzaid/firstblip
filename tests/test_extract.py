import pytest

from job_radar.extract import extract, extract_new, years_required


@pytest.mark.parametrize(
    "text, years",
    [
        ("3+ years of experience with Python", 3),
        ("0-2 years of experience", 0),
        ("En az 2 yıl deneyim", 2),
        ("At least 1 year of professional experience\n4 years of SQL experience", 4),
        ("0-3 years of professional experience in software, and 5+ years of curiosity", 0),
        ("5 years of experience is a plus", None),
        ("Our company has 20 years of experience", None),
        ("2+ years of Shopify development", 2),
        ("3+ years in DevOps or cloud security", 3),
        ("Minimum 2.5 years of relevant experience", 2),
        ("We like good software", None),
    ],
)
def test_years(text, years):
    assert years_required(text)[0] == years


@pytest.mark.parametrize(
    "title, text, level",
    [
        ("Senior Developer", "1 year of experience", "senior"),
        ("Developer", "Recent graduates are welcome", "new_grad"),
        ("Developer Intern", "", "intern"),
        ("Developer", "6 years of experience", "senior"),
        ("Developer", "", "not_stated"),
        ("Kıdemli Yazılım Geliştirici", "", "senior"),
    ],
)
def test_seniority(title, text, level):
    assert extract(title, "", text, False).seniority == level


def test_skills_languages_and_rules():
    text = (
        "You know Python, SQL and React Native.\nStrong English skills.\nWe are unable to sponsor visas.\n"
        "You will be hired as an independent contractor.\nWe go fast and excel at teamwork."
    )
    result = extract("Developer", "Remote", text, True)
    assert result.skills == ["Python", "SQL", "React Native"]
    assert result.languages == ["English"]
    assert result.work_permit == "must_already_have"
    assert result.hiring == "contractor"
    assert "contractor" in result.evidence["hiring"]


def test_silence_is_not_a_guess():
    result = extract("Developer", "Istanbul", "Join us", False)
    assert (result.years_min, result.work_mode, result.work_permit, result.hiring) == (None,) + ("not_stated",) * 3


def test_each_text_is_extracted_once(conn):
    from test_pipeline import job, run

    run(conn, [job()])
    assert extract_new(conn) == 1
    assert extract_new(conn) == 0
