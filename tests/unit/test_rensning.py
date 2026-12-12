"""Unit-tests af rensningen af personoplysninger. Alle oplysninger er tydeligt falske."""

import json
from pathlib import Path

import pytest

from infrastructure.acl.rensning import rens_personoplysninger

KONSULENTER = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "konsulenter.json"

CV = """Testkonsulent 017
Testvej 17, 0000 Testby | Mail: konsulent017@example.com | Tlf.: +45 00 00 00 17

Kort profil
Testkonsulent 017 er udvikler med seks års erfaring fra 2019 til 2025.
"""


def renset(tekst: str) -> str:
    return rens_personoplysninger(tekst).tekst


def test_falske_personoplysninger_fjernes_overalt_i_teksten():
    tekst = renset(CV)

    for spor in (
        "Testkonsulent",
        "konsulent017@example.com",
        "+45 00 00 00 17",
        "Testvej",
        "Testby",
    ):
        assert spor not in tekst


def test_resten_af_teksten_og_aarstallene_bevares():
    assert "udvikler med seks års erfaring fra 2019 til 2025" in renset(CV)


def test_hver_fjernet_oplysning_taelles():
    # Navnet to gange, mailen, adressen og telefonnummeret.
    assert rens_personoplysninger(CV).antal_fjernet == 5


@pytest.mark.parametrize(
    "tekst",
    [
        "Erfaren udvikler med 12 års praksis i banken.",
        "Senior Udvikler\nSkrev Java i banken.",
        "Kort profil\nSkrev Java i banken.",
        "Projekt fra 2019 2025 i banken.",
        "Projektet løb 2022-2026.",
        "Budget på 10000000 kr.",
        "Brugte Python 3.11.4 og Java 21.",
    ],
    ids=["lang linje", "titel", "overskrift", "to årstal", "periode", "beløb", "versioner"],
)
def test_tekst_uden_personoplysninger_aendres_ikke(tekst):
    assert renset(tekst) == tekst


@pytest.mark.parametrize(
    ("tekst", "forventet"),
    [
        ("Ring +4512345678.", "Ring [telefon]."),
        ("Ring 12-34-56-78.", "Ring [telefon]."),
        ("Ring (+45) 12 34 56 78.", "Ring [telefon]."),
        ("Tlf. 4512 3456.", "Tlf. [telefon]."),
        ("Bor på Testvej 17A.", "Bor på [adresse]."),
        ("Bor på Testvej 17, 2. th., 0000 Testby.", "Bor på [adresse]."),
        ("Bor på H.C. Andersens Boulevard 27.", "Bor på [adresse]."),
        ("Bor på Østre Alle 5.", "Bor på [adresse]."),
        ("CPR 010190-1234.", "CPR [cpr]."),
        ("Se linkedin.com/in/eksempel-test", "Se [link]"),
        ("Født 01.01.1900 i Testby.", "[fødselsdato] i Testby."),
        ("Skriv til a.b@firma.dk.", "Skriv til [mail]."),
    ],
)
def test_kontaktoplysninger_i_mange_formater_fjernes(tekst, forventet):
    assert renset(tekst) == forventet


@pytest.mark.parametrize(
    "overskrift",
    [
        "Testkonsulent 017 | konsulent017@example.com | +45 00 00 00 17",
        "CV: Testkonsulent 017",
        "KONSULENTPROFIL: Testkonsulent 017",
        "CV – Testkonsulent 017",
        "CURRICULUM VITAE\nTestkonsulent 017",
    ],
)
def test_navnet_findes_i_forskellige_overskrifter(overskrift):
    tekst = renset(f"{overskrift}\n\nTestkonsulent 017 skrev COBOL i seks år.")

    assert "Testkonsulent" not in tekst and "example.com" not in tekst


def test_fornavn_og_efternavn_fjernes_ogsaa_hver_for_sig():
    tekst = renset("Anders P. Jensen\n\nJensen skrev SQL, og Anders testede.")

    assert "Anders" not in tekst and "Jensen" not in tekst


def test_rensningen_aendrer_ikke_cv_teksterne_i_konsulenter_json():
    # Teksterne har ingen personoplysninger. Ændrede rensningen dem, ville hashen ændre sig, og
    # en ny kørsel af indlæsningen gav dubletter af de profiler, der allerede findes (I2).
    profiler = json.loads(KONSULENTER.read_text(encoding="utf-8"))

    aendrede = [p["konsulent_kode"] for p in profiler if renset(p["cv_tekst"]) != p["cv_tekst"]]

    assert aendrede == []


def test_navnet_findes_ogsaa_i_markdown():
    tekst = renset(
        "# Curriculum Vitae\n\n**Testkonsulent 001**\n\n**Testkonsulent 001** skrev COBOL."
    )

    assert "Testkonsulent" not in tekst


def test_cv_for_navn_i_overskriften_findes():
    tekst = renset("CV for Testkonsulent 062\n\nTestkonsulent 062 skrev COBOL.")

    assert "Testkonsulent" not in tekst


def test_en_titel_med_smaaord_er_ikke_et_navn_og_navnet_nedenunder_findes():
    tekst = renset(
        "IT-SIKKERHEDSSPECIALIST OG SIKKERHEDSARKITEKT\n\nTestkonsulent 118\n\n"
        "Testkonsulent 118 er sikkerhedsarkitekt."
    )

    assert "Testkonsulent" not in tekst
    assert "SIKKERHEDSARKITEKT" in tekst and "sikkerhedsarkitekt" in tekst
