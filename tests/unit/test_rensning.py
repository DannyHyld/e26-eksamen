"""Unit-tests af rensningen af personoplysninger. Alle oplysninger er tydeligt falske."""

import pytest

from infrastructure.acl.rensning import rens_personoplysninger

CV = """Testkonsulent 017
Testvej 17, 0000 Testby | Mail: konsulent017@example.com | Tlf.: +45 00 00 00 17

Kort profil
Testkonsulent 017 er udvikler med seks års erfaring fra 2019 til 2025.
"""


def test_falske_personoplysninger_fjernes_overalt_i_teksten():
    renset = rens_personoplysninger(CV).tekst

    for spor in (
        "Testkonsulent",
        "konsulent017@example.com",
        "+45 00 00 00 17",
        "Testvej",
        "Testby",
    ):
        assert spor not in renset


def test_resten_af_teksten_og_aarstallene_bevares():
    renset = rens_personoplysninger(CV).tekst

    assert "udvikler med seks års erfaring fra 2019 til 2025" in renset


def test_hver_fjernet_oplysning_taelles():
    # Navnet to gange, mailen, adressen og telefonnummeret.
    assert rens_personoplysninger(CV).antal_fjernet == 5


def test_en_lang_foerste_linje_er_ikke_et_navn_og_bevares():
    tekst = "Erfaren udvikler med 12 års praksis i banken."

    assert rens_personoplysninger(tekst).tekst == tekst


def test_almindelige_telefonnumre_og_mails_fjernes():
    renset = rens_personoplysninger("Ring på 12 34 56 78 eller 87654321. Skriv til a.b@firma.dk.")

    assert renset.tekst == "Ring på [telefon] eller [telefon]. Skriv til [mail]."


@pytest.mark.parametrize(
    "overskrift",
    [
        "Testkonsulent 017 | konsulent017@example.com | +45 00 00 00 17",
        "CV: Testkonsulent 017",
        "KONSULENTPROFIL: Testkonsulent 017",
    ],
)
def test_navnet_findes_ogsaa_naar_overskriften_har_flere_felter_eller_en_etiket(overskrift):
    tekst = f"{overskrift}\n\nTestkonsulent 017 skrev COBOL i seks år."

    renset = rens_personoplysninger(tekst).tekst

    assert "Testkonsulent" not in renset and "example.com" not in renset
