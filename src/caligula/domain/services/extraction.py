"""Deterministic field extraction (amounts, dates, decree numbers) in FR, EN, and AR.

The LLM may *propose* an amount, but only an amount this module can find in
the cited text is accepted.
"""

from __future__ import annotations

import re
from datetime import date

from caligula.domain.services.text import normalize_text

_NUM = (
    r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?"
    r"|\d{1,3}(?:\.\d{3})+(?:,\d+)?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\d+(?:[.,]\d+)?"
)
_SCALE_WORDS = (
    r"millions?|milliards?|mille|billions?|thousands?|bn|"
    r"مليار(?:ات)?|مليون|ملايين|ألف|الف|آلاف|الاف"
)
_AMOUNT_SUFFIX = re.compile(
    rf"(?<![\d.,])(?P<num>{_NUM})\s*"
    rf"(?:(?P<scale>{_SCALE_WORDS})\s*(?:(?:de|of|من)\s+)?)?"
    r"(?P<unit>tnd|dt|dinars?|mdt|md|usd|eur|dollars?|euros?|د\.?ت|م\.د|أ\.د|ا\.د|دينار(?:ا)?|دنانير)(?![\w\u0600-\u06FF])",
)
_AMOUNT_PREFIX = re.compile(
    rf"(?P<prefix>\$|€|\busd\b|\beur\b)\s*(?P<num>{_NUM})\s*"
    r"(?:(?P<scale>millions?|milliards?|billions?|thousands?|bn|m|b|k)(?![\w]))?",
)
_SCALES = {
    "k": 1e3, "thousand": 1e3, "thousands": 1e3, "mille": 1e3,
    "m": 1e6, "million": 1e6, "millions": 1e6, "md": 1e6, "mdt": 1e6,
    "b": 1e9, "bn": 1e9, "billion": 1e9, "billions": 1e9, "milliard": 1e9, "milliards": 1e9,
    "ألف": 1e3, "الف": 1e3, "آلاف": 1e3, "الاف": 1e3, "أ.د": 1e3, "ا.د": 1e3,
    "مليون": 1e6, "ملايين": 1e6, "م.د": 1e6,
    "مليار": 1e9, "مليارات": 1e9,
}

_MONTHS_FR = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}
_MONTHS_EN = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTHS_AR = {
    "جانفي": 1, "يناير": 1, "كانون الثاني": 1,
    "فيفري": 2, "فبراير": 2, "شباط": 2,
    "مارس": 3, "آذار": 3, "اذار": 3,
    "أفريل": 4, "افريل": 4, "أبريل": 4, "ابريل": 4, "نيسان": 4,
    "ماي": 5, "مايو": 5, "أيار": 5, "ايار": 5,
    "جوان": 6, "يونيو": 6, "حزيران": 6,
    "جويلية": 7, "جويليه": 7, "يوليو": 7, "تموز": 7,
    "أوت": 8, "اوت": 8, "أغسطس": 8, "اغسطس": 8, "آب": 8, "اب": 8,
    "سبتمبر": 9, "أيلول": 9, "ايلول": 9,
    "أكتوبر": 10, "اكتوبر": 10, "تشرين الأول": 10, "تشرين الاول": 10,
    "نوفمبر": 11, "تشرين الثاني": 11,
    "ديسمبر": 12, "كانون الأول": 12, "كانون الاول": 12,
}
_DATE_NUMERIC = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_FR = re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({'|'.join(_MONTHS_FR)})\s+(\d{{4}})\b")
_EN_MONTH_ALT = "|".join(sorted(_MONTHS_EN, key=len, reverse=True))
_DATE_EN_MDY = re.compile(rf"\b({_EN_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b")
_DATE_EN_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_EN_MONTH_ALT})\.?,?\s+(\d{{4}})\b")
_AR_MONTH_ALT = "|".join(sorted(_MONTHS_AR, key=len, reverse=True))
_DATE_AR = re.compile(rf"(?<!\d)(\d{{1,2}})\s+({_AR_MONTH_ALT})\s+(\d{{4}})(?!\d)")

_DECREE_FR = re.compile(r"(?:décret|decret|arrêté|arrete)(?:[- ]loi)?\s+n°?\s*(\d{4}-\d+)")
_DECREE_AR_HYPHEN = re.compile(
    r"(?:ال)?(?:أمر|امر|مرسوم|قرار|قانون)(?:\s+(?:ال)?(?:رئاسي|حكومي|علي))?\s+(?:عدد|رقم)\s*(\d{4})[-/](\d+)"
)
_DECREE_AR_YEAR = re.compile(
    r"(?:ال)?(?:أمر|امر|مرسوم|قرار|قانون)(?:\s+(?:ال)?(?:رئاسي|حكومي|علي))?\s+(?:عدد|رقم)\s*(\d+)\s+لسنة\s+(\d{4})"
)


def _parse_number(raw: str) -> float:
    raw = raw.replace(" ", "")
    # "120.000.000,50" -> dot thousands, comma decimal; "1,500,000.50" -> comma thousands, dot decimal.
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
        return float(raw.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", raw):
        return float(raw.replace(",", ""))
    return float(raw.replace(",", "."))


def extract_amounts(text: str) -> list[float]:
    """Monetary amounts (TND, USD, EUR), scaled to units, in document order."""
    norm = normalize_text(text)
    matches: list[tuple[int, int, float]] = []
    for m in _AMOUNT_PREFIX.finditer(norm):
        value = _parse_number(m.group("num")) * _SCALES.get(m.group("scale") or "", 1)
        matches.append((m.start(), m.end(), value))
    for m in _AMOUNT_SUFFIX.finditer(norm):
        if any(s <= m.start() < e or m.start() <= s < m.end() for s, e, _ in matches):
            continue
        value = _parse_number(m.group("num"))
        for key in (m.group("scale"), m.group("unit")):
            value *= _SCALES.get(key, 1)
        matches.append((m.start(), m.end(), value))
    matches.sort(key=lambda item: item[0])
    return [val for _, _, val in matches]


def extract_dates(text: str) -> list[date]:
    norm = normalize_text(text)
    found: list[date | None] = []
    for m in _DATE_ISO.finditer(norm):
        found.append(_safe_date(int(m[1]), int(m[2]), int(m[3])))
    for m in _DATE_NUMERIC.finditer(norm):
        found.append(_safe_date(int(m[3]), int(m[2]), int(m[1])))
    for m in _DATE_FR.finditer(norm):
        found.append(_safe_date(int(m[3]), _MONTHS_FR[m[2]], int(m[1])))
    for m in _DATE_EN_MDY.finditer(norm):
        found.append(_safe_date(int(m[3]), _MONTHS_EN[m[1]], int(m[2])))
    for m in _DATE_EN_DMY.finditer(norm):
        found.append(_safe_date(int(m[3]), _MONTHS_EN[m[2]], int(m[1])))
    for m in _DATE_AR.finditer(norm):
        found.append(_safe_date(int(m[3]), _MONTHS_AR[m[2]], int(m[1])))
    return [d for d in found if d is not None]


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def extract_decrees(text: str) -> list[str]:
    norm = normalize_text(text)
    found = list(_DECREE_FR.findall(norm))
    for y, n in _DECREE_AR_HYPHEN.findall(norm):
        found.append(f"{y}-{n}")
    for n, y in _DECREE_AR_YEAR.findall(norm):
        found.append(f"{y}-{n}")
    return list(dict.fromkeys(found))


def extract_fields(text: str) -> dict[str, list[str]]:
    """All fields as comparable strings, used by the retcon diff."""
    return {
        "amount_tnd": [f"{a:.0f}" for a in extract_amounts(text)],
        "date": [d.isoformat() for d in extract_dates(text)],
        "decree": extract_decrees(text),
    }
