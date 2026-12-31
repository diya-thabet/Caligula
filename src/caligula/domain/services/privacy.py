"""Data minimisation for text that the agents read and that reports may quote.

Social posts, Telegram messages and contributor uploads routinely carry third
parties' phone numbers, e-mails, ID card numbers and bank details. None of
that is needed to test a claim about public money, and holding it widens our
exposure under personal-data law (Tunisia: Organic Law 2004-63; GDPR when EU
residents are concerned). The raw bytes stay in the restricted blob store for
chain of custody; the working text is masked.
"""

from __future__ import annotations

import re

from caligula.domain.model.documents import SourceKind

# Sources whose text is minimised before any agent reads it.
MINIMISED_KINDS = {SourceKind.SOCIAL, SourceKind.CONTRIBUTOR, SourceKind.NEWS}

# ASCII + Arabic-Indic + Extended Arabic-Indic digits.
_D = r"[0-9\u0660-\u0669\u06F0-\u06F9]"
_D29 = r"[2-9\u0662-\u0669\u06F2-\u06F9]"
_ZERO = r"[0\u0660\u06F0]"
_CC_TN = r"(?:216|\u0662\u0661\u0666|\u06F2\u06F1\u06F6)"

_CURRENCY_OR_UNIT = (
    r"(?i:tnd|dt|dinars?|mdt|md|eur|usd|€|\$|mw|kwh|km|m2|m3|ha|tonnes?|kg|%|"
    r"د\.?ت|دينار(?:ا)?|دنانير|م\.د|أ\.د|ا\.د|مليون|ملايين|مليار|مليارات|ألف|الف|آلاف|الاف)"
)
_TN_LOCAL = rf"{_D29}{_D}(?:[ \t.-]?{_D}{{3}}[ \t.-]?{_D}{{3}}|(?:[ \t.-]{_D}{{2}}){{3}})"

_PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (
        "IBAN",
        re.compile(r"(?i)\b[A-Z]{2}\d{2}(?=(?:[ \t-]?[\dA-Z]){11,30}\b)(?:[ \t-]?[\dA-Z]{4}){2,7}(?:[ \t-]?[\dA-Z]{1,3})?\b"),
    ),
    ("RIB", re.compile(rf"(?<!{_D}){_D}{{2}}\s?{_D}{{3}}\s?{_D}{{13}}\s?{_D}{{2}}(?!{_D})")),
    (
        "ID",
        re.compile(
            rf"(?i)(?:\b(?:c\.?i\.?n\.?|carte d'identit[ée](?: nationale)?|passeport|passport)|"
            rf"(?:ب\.?\s*ت\.?\s*و\.?|بطاقة\s*(?:ال)?تعريف(?:\s*(?:ال)?وطنية)?|جواز\s*(?:ال)?سفر))"
            rf"\s*(?:n[°o]\.?|no\.?|number|عدد|رقم|:)?\s*[A-Z]?{_D}{{6,9}}(?!{_D})"
        ),
    ),
    # Tunisian numbers (+216 / 00216 / 8 digits in 2-3-3 or 2-2-2-2 groups, ASCII or Arabic-Indic) and international numbers.
    (
        "PHONE",
        re.compile(
            rf"(?:(?:\+|{_ZERO}{{2}}){_CC_TN}[ \t.-]?{_TN_LOCAL}(?!{_D}))"
            rf"|(?<![0-9\u0660-\u0669\u06F0-\u06F9.,\w]){_TN_LOCAL}(?!{_D}|[.,]{_D}|[ \t]*{_CURRENCY_OR_UNIT}(?![\w\u0600-\u06FF]))"
            rf"|(?:\+|{_ZERO}{{2}}){_D}{{1,3}}(?:[ \t.-]?{_D}{{2,4}}){{3,5}}(?!{_D})"
        ),
    ),
]


def minimise(text: str) -> tuple[str, dict[str, int]]:
    """Mask personal identifiers. Returns the masked text and counts per type."""
    counts: dict[str, int] = {}
    for label, pattern in _PATTERNS:
        text, n = pattern.subn(f"[{label}]", text)
        if n:
            counts[label] = n
    return text, counts
