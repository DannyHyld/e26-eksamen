"""Unit-tests af udtrækket af erfaringer fra fri CV-tekst. Syntetiske tekster."""

from datetime import date

import pytest

from infrastructure.acl.cv_acl import oversaet_cv
from infrastructure.acl.cv_udtraek import udtraek_cv

I_DAG = date(2026, 12, 11)


def erfaring(tekst: str, teknologi: str):
    [fundet] = [e for e in udtraek_cv(tekst, I_DAG).erfaringer if e.teknologi == teknologi]
    return fundet


def test_cobol_udvikler_og_cobol_projektleder_faar_hver_sin_rolle_og_arbejdsform():
    udvikler = erfaring("Mainframe-udvikler i en bank.\nSkrev batchprogrammer i COBOL.", "COBOL")
    leder = erfaring("IT-projektleder i en bank.\nVar ansvarlig for COBOL-migreringen.", "COBOL")

    assert (udvikler.rolle, udvikler.arbejdsform) == ("udvikler", "kodede")
    assert (leder.rolle, leder.arbejdsform) == ("projektleder", "ledte")


def test_projektleder_der_naevner_cobol_mange_gange_er_stadig_projektleder():
    tekst = "IT-projektleder i banken. Ledte migreringen af COBOL og koordinerede COBOL-testen."

    fundet = erfaring(tekst, "COBOL")

    assert (fundet.rolle, fundet.arbejdsform) == ("projektleder", "ledte")


@pytest.mark.parametrize(
    ("saetning", "aar"),
    [
        ("Skrev Java fra 2014 til 2020.", 6),
        ("Har skrevet Java siden 2019.", 7),
        ("Udviklede i Java i fire år.", 4),
        ("Java (3 års erfaring).", 3),
        ("Java fra 2023 til nu.", 3),
    ],
)
def test_aar_laeses_paa_flere_maader(saetning, aar):
    assert erfaring(f"Udvikler. {saetning}", "Java").teknologi_aar == aar


@pytest.mark.parametrize(
    ("titel", "rolle"),
    [
        ("COBOL-programmør", "udvikler"),
        ("Løsningsarkitekt", "arkitekt"),
        ("Delprojektleder", "projektleder"),
        ("Cloud-ingeniør", "cloud_engineer"),
        ("Data engineer", "data_engineer"),
        ("Sikkerhedsspecialist", "security_specialist"),
    ],
)
def test_synonymer_for_rollerne_genkendes(titel, rolle):
    assert (
        erfaring(f"{titel} i banksektoren. Arbejdede med Python i to år.", "Python").rolle == rolle
    )


@pytest.mark.parametrize(
    ("sted", "branche"),
    [
        ("medicinalindustrien", "pharma"),
        ("Digitaliseringsstyrelsen", "offentlig"),
        ("et energiselskab med bestyrelsesarbejde", "energi"),
        ("detailhandlen", "detail"),
        ("et pengeinstitut", "bank"),
    ],
)
def test_brancher_genkendes(sted, branche):
    assert erfaring(f"Udvikler i {sted}. Skrev Python i to år.", "Python").branche == branche


def test_teknologier_kraever_hele_ord():
    fundne = udtraek_cv("Udvikler. Skrev JavaScript og MySQL i to år.", I_DAG).erfaringer

    assert {e.teknologi for e in fundne} == {"MySQL"}


@pytest.mark.parametrize(
    ("linje", "godkendt"),
    [
        ("Ikke sikkerhedsgodkendt.", False),
        ("Sikkerhedsgodkendt til fortroligt niveau.", True),
        ("Sikkerhedsgodkendelse: Ingen sikkerhedsgodkendelse.", False),
        ("", False),
    ],
)
def test_sikkerhedsgodkendelse_laeses(linje, godkendt):
    tekst = f"Udvikler. Skrev Python i to år.\n{linje}"

    assert udtraek_cv(tekst, I_DAG).sikkerhedsgodkendt is godkendt


def test_sprog_laeses():
    tekst = "Udvikler. Skrev Python i to år.\nArbejdssprog: dansk og engelsk."

    assert udtraek_cv(tekst, I_DAG).sprog == {"da", "en"}


def test_cv_uden_kendte_teknologier_afvises():
    with pytest.raises(ValueError, match="ingen kendte teknologier"):
        udtraek_cv("Glad og samarbejdsvillig konsulent.", I_DAG)


def test_acl_renser_og_udtraekker_et_cv_der_kun_er_tekst():
    data = {
        "cv_tekst": "Testkonsulent 017\n\nUdvikler i banken. Skrev COBOL i seks år.\n"
        "Mail: konsulent017@example.com",
        "kilde_reference": "mappe/CONS-017.txt",
    }

    cv = oversaet_cv(data, I_DAG)

    assert "Testkonsulent" not in cv.cv_tekst and "example.com" not in cv.cv_tekst
    assert [(e.rolle, e.teknologi, e.arbejdsform) for e in cv.erfaringer] == [
        ("udvikler", "COBOL", "kodede")
    ]


def test_flere_roller_i_samme_cv_holdes_adskilt():
    tekst = (
        "Udvikler i banken fra 2010 til 2016.\nSkrev COBOL i seks år.\n\n"
        "IT-projektleder i banken fra 2016 til 2026.\nStyrede migreringen af DB2 i ti år."
    )

    fundne = {
        (e.rolle, e.teknologi, e.arbejdsform, e.rolle_aar)
        for e in udtraek_cv(tekst, I_DAG).erfaringer
    }

    assert fundne == {("udvikler", "COBOL", "kodede", 6), ("projektleder", "DB2", "ledte", 10)}


def test_teknologi_i_flere_afsnit_faar_det_hoejeste_antal_aar():
    tekst = "Udvikler i banken. Skrev Java i to år.\n\nUdvikler i banken. Skrev Java i fem år."

    assert erfaring(tekst, "Java").teknologi_aar == 5


def test_cv_uden_rolle_og_branche_faar_ukendt():
    fundet = erfaring("Skrev Python i to år.", "Python")

    assert (fundet.rolle, fundet.branche, fundet.arbejdsform) == ("ukendt", "ukendt", "kodede")


def test_ukendt_antal_aar_bliver_0_saa_det_ikke_opfylder_et_krav():
    fundet = erfaring("Udvikler. Skrev Python.", "Python")

    assert (fundet.rolle_aar, fundet.teknologi_aar) == (0, 0)


def test_aar_i_fremtiden_giver_0():
    assert erfaring("Udvikler. Har skrevet Java siden 2030.", "Java").teknologi_aar == 0


def test_ord_der_ligner_roller_taeller_ikke_som_roller():
    tekst = "Projektleder. Samarbejdede med udviklere om arkitekturen i Azure i tre år."

    assert erfaring(tekst, "Azure").rolle == "projektleder"
