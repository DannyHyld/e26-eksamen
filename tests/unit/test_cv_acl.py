"""Unit-tests af ACL'en til CV-indtag. Alle data er syntetiske."""

import pytest

from infrastructure.acl.cv_acl import ensret_teknologi, oversaet_cv


def gyldigt_cv(**aendringer) -> dict:
    cv = {
        "cv_tekst": "Syntetisk CV. Udvikler med COBOL og z/OS i bank.",
        "kilde_reference": "syntetisk/cv/CONS-001.txt",
        "erfaringer": [
            {
                "rolle": "Udvikler",
                "rolle_aar": 6,
                "teknologi": "cobol",
                "teknologi_aar": 4,
                "branche": "Bank",
                "arbejdsform": "kodede",
            }
        ],
        "sprog": ["Dansk", "engelsk"],
        "sikkerhedsgodkendt": True,
    }
    cv.update(aendringer)
    return cv


def test_gyldigt_cv_oversaettes_til_domaenets_form():
    cv = oversaet_cv(gyldigt_cv())

    assert cv.erfaringer[0].teknologi == "COBOL"
    assert cv.sprog == frozenset({"dansk", "engelsk"})
    assert cv.sikkerhedsgodkendt is True
    assert cv.kilde_reference == "syntetisk/cv/CONS-001.txt"


def test_persondata_i_input_naar_aldrig_domaenet():
    data = gyldigt_cv(navn="Syntetisk Person", email="x@eksempel.dk", telefon="12345678")

    cv = oversaet_cv(data)

    felter = set(vars(cv))
    assert felter.isdisjoint({"navn", "email", "telefon"})


@pytest.mark.parametrize(
    ("indtastet", "forventet"),
    [
        ("cobol", "COBOL"),
        ("Z/OS", "z/OS"),
        ("zos", "z/OS"),
        ("IBM DB2", "DB2"),
        ("k8s", "Kubernetes"),
    ],
)
def test_kendte_teknologier_skrives_ens(indtastet, forventet):
    assert ensret_teknologi(indtastet) == forventet


def test_ukendt_teknologi_beholdes_uden_ekstra_mellemrum():
    assert ensret_teknologi("  Rust   async ") == "Rust async"


@pytest.mark.parametrize(
    "aendring",
    [
        {"erfaringer": []},
        {"cv_tekst": "   "},
        {"kilde_reference": "x" * 256},
        {"sprog": "dansk"},
        {"sikkerhedsgodkendt": "ja"},
    ],
    ids=[
        "ingen erfaringer",
        "tom tekst",
        "for lang reference",
        "sprog ikke liste",
        "bool som tekst",
    ],
)
def test_ugyldige_felter_afvises(aendring):
    with pytest.raises(ValueError):
        oversaet_cv(gyldigt_cv(**aendring))


@pytest.mark.parametrize("rolle_aar", ["6", True, 6.5])
def test_aar_skal_vaere_et_helt_tal(rolle_aar):
    data = gyldigt_cv()
    data["erfaringer"][0]["rolle_aar"] = rolle_aar

    with pytest.raises(ValueError):
        oversaet_cv(data)


def test_erfaring_uden_alle_felter_afvises():
    data = gyldigt_cv(erfaringer=[{"rolle": "Udvikler"}])

    with pytest.raises(ValueError):
        oversaet_cv(data)
