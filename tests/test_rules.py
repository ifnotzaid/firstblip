import pytest

from job_radar import rules


def test_to_text_handles_double_escaped_html():
    assert rules.to_text("&lt;p&gt;R&amp;amp;D team&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;") == "R&D team\nSQL"


@pytest.mark.parametrize("place", ["İstanbul", "ISTANBUL, TR", "Türkiye", "Turkey", "Eskişehir", "Remote - Turkiye"])
def test_turkish_places(place):
    assert rules.mentions_turkiye(place)


def test_turkish_letters_do_not_split_duplicates():
    assert rules.title_key("Yazılım Geliştirici (Hybrid)") == rules.title_key("Yazilim Geliştirici")
    assert rules.company_key("Insider One") == rules.company_key("InsiderOne")


@pytest.mark.parametrize("title", ["Junior Data Engineer", "Yazılım Uzmanı", "AI Engineer", "Backend Developer"])
def test_tech_titles(title):
    assert rules.is_tech(title)


@pytest.mark.parametrize("title", ["Sales Engineer", "Data Entry Clerk", "Mechanical Engineer", "AI Training Contributor"])
def test_not_tech_titles(title):
    assert not rules.is_tech(title)


@pytest.mark.parametrize(
    "location, text, remote, expected",
    [
        ("Istanbul", "", False, "in_turkiye"),
        ("Remote, Turkey", "", True, "remote_open"),
        ("Remote - EMEA", "", True, "remote_open"),
        ("Remote", "Candidates based in Turkey are welcome.", True, "remote_open"),
        ("Remote", "We build software.", True, "remote_unclear"),
        ("Remote", "You must be based in the United States.", True, None),
        ("Remote, Turkey", "Applicants must reside in Germany.", True, "remote_unclear"),
        ("Remote - Poland", "", True, None),
        ("Berlin", "", False, None),
        ("Tokyo, Japan", "", True, None),
        ("Paris", "We are the third largest publisher worldwide.", True, None),
        ("Fully remote", "", True, "remote_unclear"),
        ("Remote - Europe", "", True, "remote_unclear"),
        ("Worldwide", "This is a remote position, based anywhere in the United States.", True, None),
        ("Worldwide", "U.S. citizenship and an active clearance.", True, None),
        ("Remote", "We have plants in Turkey and Spain.", True, "remote_unclear"),
    ],
)
def test_classify(location, text, remote, expected):
    label = rules.classify("Developer", location, text, remote)
    assert (label[0] if label else None) == expected
    if label:
        assert label[1]
