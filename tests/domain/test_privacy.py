

from caligula.domain.services.privacy import minimise


def test_minimise_masks_identifiers_but_keeps_amounts_and_dates():
    text = ("Contact: a.b@mail.tn, +216 98 123 456 ou 22 333 444. CIN n° 01234567. "
            "RIB 12 345 1234567890123 45. Montant 120 000 000 TND le 21/07/2026, marché 2026-017.")
    masked, counts = minimise(text)
    assert counts == {"EMAIL": 1, "RIB": 1, "ID": 1, "PHONE": 2}
    for kept in ("120 000 000 TND", "21/07/2026", "2026-017"):
        assert kept in masked


def test_minimise_preserves_8_digit_amounts_and_masks_2_2_2_2_phones_and_eu_ibans():
    text = (
        "Montant révisé : 80 000 000 TND et 25.500.000 DT. "
        "Tél : 98 12 34 56 ou +216 22 33 44 55. "
        "IBAN FR76 3000 6000 0112 3456 7890 189 et de89370400440532013000."
    )
    masked, counts = minimise(text)
    assert "80 000 000 TND" in masked
    assert "25.500.000 DT" in masked
    assert counts == {"IBAN": 2, "PHONE": 2}
    assert "98 12 34 56" not in masked
    assert "FR76" not in masked
    assert "de893704" not in masked


def test_minimise_masks_arabic_ids_and_phones_while_preserving_arabic_amounts():
    text = (
        "المبلغ المرصود ٨٠ ٠٠٠ ٠٠٠ دينار و ١٢٠ مليون دينار. "
        "الهاتف: +٢١٦ ٢٢ ٣٣٣ ٤٤٤ أو ٩٨ ١٢٣ ٤٥٦. "
        "صاحب بطاقة التعريف الوطنية عدد ٠٨١٢٣٤٥٦ وب.ت.و 01234567 وجواز سفر رقم 12345678."
    )
    masked, counts = minimise(text)
    assert "٨٠ ٠٠٠ ٠٠٠ دينار" in masked
    assert "١٢٠ مليون دينار" in masked
    assert counts == {"ID": 3, "PHONE": 2}
    assert "٢٢ ٣٣٣ ٤٤٤" not in masked
    assert "٩٨ ١٢٣ ٤٥٦" not in masked
    assert "٠٨١٢٣٤٥٦" not in masked
