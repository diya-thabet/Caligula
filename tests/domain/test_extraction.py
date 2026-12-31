from datetime import date

from caligula.domain.services.extraction import extract_amounts, extract_dates, extract_decrees
from caligula.domain.services.text import normalize_text, text_sha256


def test_normalize_folds_arabic_digits_tatweel_and_spacing():
    assert normalize_text("  ١٢٠ 000   دينـــار ") == "120 000 دينار"


def test_text_hash_ignores_whitespace_and_case():
    assert text_sha256("Montant :  120 TND") == text_sha256("montant : 120 tnd\n")


def test_amounts_in_french_and_arabic_notations():
    text = "montant de 120 000 000 TND, puis 1,5 millions de dinars, 80 MD, 3.200.000 DT et ٤٥٠ دينار"
    assert extract_amounts(text) == [120_000_000, 1_500_000, 80_000_000, 3_200_000, 450]


def test_numbers_without_currency_are_ignored():
    assert extract_amounts("pointe de 4 870 MW, 2 MDS de projets") == []


def test_dates_numeric_iso_and_french():
    found = extract_dates("le 21/07/2026, le 2026-03-01 et le 1er août 2026 ; pas le 31/02/2026")
    assert sorted(found) == [date(2026, 3, 1), date(2026, 7, 21), date(2026, 8, 1)]


def test_decree_numbers():
    assert extract_decrees("en application du Décret n° 2026-0412 et de l'arrêté n°2025-7") == [
        "2026-0412",
        "2025-7",
    ]


def test_year_before_amount_is_not_merged_into_it():
    assert extract_amounts("en 2025 120 000 TND") == [120_000]


def test_english_comma_thousands_and_malformed_ocr_separators():
    assert extract_amounts("World Bank estimate: 1,500,000.50 TND and 1 500 000.50 DT") == [1_500_000.5, 1_500_000.5]
    # Malformed OCR punctuation must not crash extraction.
    assert extract_amounts("montant flou 1,000,5 TND") == []
    assert isinstance(extract_amounts("montant 1 200.000,50 TND"), list)


def test_arabic_normalization_tashkeel_bidi_and_scales():
    assert normalize_text("\u200fمَشرُوعُ ١٢٠٫٥ مِليُون دِينَار\u200e") == "مشروع 120.5 مليون دينار"
    text = "بمبلغ 120 مليون دينار تونسي و 450 ألف دينار و 80 م.د و ١٫٥ مليار دينار و ٣٠٠ أ.د"
    assert extract_amounts(text) == [120_000_000, 450_000, 80_000_000, 1_500_000_000, 300_000]


def test_arabic_dates_and_decrees():
    dates = extract_dates("بتاريخ 21 جويلية 2026 و ٢٠ فيفري ٢٠٢٦ و 5 كانون الأول 2025 و 10 أغسطس 2026")
    assert sorted(dates) == [date(2025, 12, 5), date(2026, 2, 20), date(2026, 7, 21), date(2026, 8, 10)]
    decrees = extract_decrees(
        "طبقا للأمر الحكومي عدد 412 لسنة 2026 والمرسوم عدد 2025-12 والقرار عدد 7 لسنة 2025"
    )
    assert decrees == ["2025-12", "2026-412", "2025-7"]


def test_english_dates_and_usd_eur_amounts():
    dates = extract_dates("Released November 18, 2026 and 3 Mar. 2026 (updated Oct 5, 2026).")
    assert sorted(dates) == [date(2026, 3, 3), date(2026, 10, 5), date(2026, 11, 18)]
    amounts = extract_amounts("Contract worth $45.5 million, plus €12 million and 2.3 billion dollars and USD 800,000.")
    assert amounts == [45_500_000, 12_000_000, 2_300_000_000, 800_000]
