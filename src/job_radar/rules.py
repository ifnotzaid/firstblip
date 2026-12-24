"""Plain rules for cleaning: text, titles, and whether a job is open to someone in Türkiye."""

import html
import re

TURKIYE = r"\bt(?:u|ü)rk(?:ey|iye)\b|istanbul|\bankara\b|\bizmir\b|\bbursa\b|kocaeli|\bgebze\b|\bantalya\b|eski(?:s|ş)ehir"

TECH = re.compile(
    r"software|developer|programmer|yazilim|geliştirici|back-?end|front-?end|full.?stack|\bdata\b|\bveri\b|\ba\.?i\b"
    r"|yapay zeka|machine learning|\bml\b|\bllm|devops|\bsre\b|reliability|cloud|\bqa\b|\btest|unity|unreal|mobile"
    r"|android|\bios\b|flutter|react|python|\bjava|\.net|php|golang|embedded|firmware|cyber|computer vision"
    r"|\bsql\b|database|\bbi\b|analytics|forward deployed|engineer|mühendis|muhendis|new grad|ai research",
    re.I,
)
NOT_TECH = re.compile(
    r"data entry|sales|satış|satis|account (?:manager|executive)|recruit|talent|marketing|annotat|translator"
    r"|interpreter|mechanical|\bcivil\b|electrical|finance|legal|counsel|customer success|business develop"
    r"|copywriter|designer|artist|product manager|product owner|project manage|technician|teknisyen|tutor|teacher"
    r"|trainer|ai training|language specialist|coding specialist|contributor|quality control|data collector"
    r"|founder|community|onboarding|instructor|eğitmen|aircraft|welding|üretim müh|imalat|proje müh|smartphone rater|\brater\b"
    r"|supplier|hardware|vehicle|powertrain|rf design|analog|\bcnc\b|\bcad\b|logistics|telecommunications"
    r"|robotics field|quality assurance engineer|technical support|subject matter|growth specialist|product specialist"
    r"|career days|volunteer|unpaid|manufacturing|process engineer|\bhvac\b|construction|\bsmt\b|\bdfm\b",
    re.I,
)
SENIOR = re.compile(
    r"\b(?:senior|sr|snr|lead|leader|staff|principal|head|director|manager|architect|vp|chief|expert|kidemli"
    r"|yönetici|müdür|lideri|cto|iii|iv)\b",
    re.I,
)

REMOTE = re.compile(r"\bremote|home.?based|work from home|homeoffice|uzaktan|anywhere|worldwide", re.I)
WORLDWIDE = r"world-?wide|anywhere|\bglobal\b|globally|any (?:country|location)|\bemea\b|\bmena\b|middle east"
PLACES = (
    r"u\.?s\.?a?\b|united states|canada|\beu\b|europe|\buk\b|united kingdom|latin america|latam|india|brazil"
    r"|philippines|poland|germany|spain|mexico|argentina|colombia|australia|africa|asia|apac"
)
RESTRICTED = (
    r"(?:must|need to|required to|have to|should)\s+(?:currently\s+)?(?:be\s+)?(?:legally\s+)?"
    r"(?:reside|residing|live|located|based|authorized to work|eligible to work)[^.\n]{0,60}?(?:" + PLACES + r")"
    r"|(?:authorized|authorised|eligible|right|authorization) to work in (?:the )?"
    r"(?:u\.?s|united states|uk|united kingdom|eu\b|european|canada|australia|germany)"
    r"|u\.?s\.? citizen"
    r"|(?:based|located|living|residing) (?:anywhere )?in (?:the )?(?:united states|us\b|u\.s\.|europe\b|eu\b)"
    r"|green card"
    r"|\b(?:us|u\.s\.|usa|eu|uk|canada|latam|europe|india)[ -]only"
    r"|only (?:open to|considering|accept\w*|hiring)[^.\n]{0,60}(?:" + PLACES + r")"
    r"|remote (?:within|in|from) (?:the )?(?:" + PLACES + r")"
)
OTHER_PLACE = (
    r"\b(?:usa?|u\.s\.a?|united states|canada|uk|united kingdom|europe|eu|latam|latin america|americas|apac|asia"
    r"|africa|india|brazil|mexico|colombia|argentina|philippines|phl|poland|germany|spain|portugal|romania|bulgaria"
    r"|serbia|ukraine|georgia|armenia|kazakhstan|israel|france|italy|netherlands|ireland|greece|cyprus|egypt"
    r"|pakistan|nigeria|kenya|vietnam|indonesia|singapore|malaysia|australia|new york|san francisco|california"
    r"|texas|london|berlin|toronto|dubai|uae|saudi)\b"
)
NO_PLACE = (
    r"\b(?:fully|100%?|remote|home|based|work|from|homeoffice|uzaktan|hybrid|flexible|multiple|locations?|only|first)\b|[\W\d_]"
)


def fold(text: str | None) -> str:
    """Turkish dotted and dotless i break case-insensitive matching, so use plain i."""
    return (text or "").replace("İ", "I").replace("ı", "i")


def to_text(value: str | None) -> str:
    """HTML to readable plain text. Some sources escape their HTML twice."""
    text = html.unescape(html.unescape(value or ""))
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?i)<(?:br|/p|/li|/h\d|/div|/ul)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def sentences(text: str) -> list[str]:
    # "U.S." does not end a sentence.
    parts = re.split(r"[\n•]|(?<=[.!?])(?<!\bU\.S\.)\s", text)
    return [part.strip(" *-•\t") for part in parts if part.strip(" *-•\t")]


def first_line(pattern: str, text: str, also: str | None = None) -> str:
    """First sentence that matches, shortened. Used as evidence."""
    for line in sentences(text):
        if re.search(pattern, fold(line), re.I) and (not also or re.search(also, line, re.I)):
            return line[:240]
    return ""


def is_tech(title: str) -> bool:
    title = fold(title)
    return bool(TECH.search(title)) and not NOT_TECH.search(title)


def is_senior(title: str) -> bool:
    return bool(SENIOR.search(fold(title)))


def company_key(name: str) -> str:
    return re.sub(r"\W", "", fold(name).lower())


def title_key(title: str) -> str:
    return re.sub(r"\W+", " ", re.sub(r"\(.*?\)", "", fold(title))).strip().lower()


def mentions_turkiye(*values: str) -> bool:
    return any(re.search(TURKIYE, fold(value), re.I) for value in values)


def classify(title: str, location: str, text: str, remote: bool | None = None) -> tuple[str, str] | None:
    """Return (label, evidence), or None when the job is not for someone living in Türkiye.

    Unsure stays "remote_unclear". It is never turned into a guess.
    """
    place = fold(f"{location} | {title}")
    is_remote = bool(remote) or bool(REMOTE.search(place))
    limit = first_line(RESTRICTED, text)
    if mentions_turkiye(place):
        if not is_remote:
            return "in_turkiye", f"Location: {location[:200]}"
        if limit and not mentions_turkiye(limit):
            return "remote_unclear", limit
        return "remote_open", f"Location: {location[:200]}"
    if not is_remote:
        return None
    named = next(
        (
            line[:240]
            for line in sentences(text)
            if mentions_turkiye(line)
            and re.search(r"remote|based in|located in|resid|live in|candidates|applicants", line, re.I)
            and not re.search(r"facilit|plants?\b|offices? (?:in|across)|headquarter|customers", line, re.I)
        ),
        "",
    )
    if named:
        return "remote_open", named
    if limit:
        return ("remote_unclear", limit) if re.search(r"\beurope\b", limit, re.I) else None
    if re.search(WORLDWIDE, place, re.I):
        return "remote_open", f"Location: {(location or title)[:200]}"
    if re.search(r"\beurope\b", place, re.I):
        return "remote_unclear", f"Location: {(location or title)[:200]}"
    # A named place means the job is tied to it, even when the source marks it as remote.
    if re.search(OTHER_PLACE, place, re.I) or re.sub(NO_PLACE, "", fold(location), flags=re.I):
        return None
    wide = first_line(
        r"anywhere in the world|(?:remote|candidates|applicants)[^.]{0,40}world-?wide|any country", text
    )
    if wide:
        return "remote_open", wide
    return "remote_unclear", f"Location: {location or 'not given'}"
