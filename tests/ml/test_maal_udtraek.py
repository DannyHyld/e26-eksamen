"""Tests af målingen af CV-udtrækket med små syntetiske filer."""

import json

import pytest

from ml.maal_udtraek import maal, maal_og_gem


def profil(kode: str, rolle: str, teknologi: str, aar: int, branche: str, form: str) -> dict:
    erfaring = {
        "rolle": rolle,
        "rolle_aar": aar,
        "teknologi": teknologi,
        "teknologi_aar": aar,
        "branche": branche,
        "arbejdsform": form,
    }
    return {"konsulent_kode": kode, "sikkerhedsgodkendt": False, "erfaringer": [erfaring]}


def skriv(tmp_path, filer: dict) -> tuple:
    profiler = tmp_path / "profiler.json"
    profiler.write_text(
        json.dumps(
            [
                profil("CONS-001", "udvikler", "COBOL", 6, "bank", "kodede"),
                profil("CONS-002", "projektleder", "Java", 4, "energi", "ledte"),
                profil("CONS-003", "udvikler", "Python", 2, "bank", "kodede"),
            ]
        ),
        encoding="utf-8",
    )
    mappe = tmp_path / "cv"
    mappe.mkdir()
    for kode, tekst in filer.items():
        (mappe / f"{kode}.txt").write_text(tekst, encoding="utf-8")
    return mappe, profiler


def test_maalingen_sammenligner_med_profilerne_og_taeller_fejlede_cv(tmp_path):
    mappe, profiler = skriv(
        tmp_path,
        {
            "CONS-001": "Udvikler i banken. Skrev COBOL i seks år.",
            "CONS-002": "IT-projektleder i et energiselskab. Ledte et Java-projekt i fire år.",
            "CONS-003": "Glad og samarbejdsvillig.",
        },
    )

    resultat = maal(mappe, profiler)

    assert (resultat["antal_cv"], resultat["fejlede_cv"]) == (3, 1)
    assert (resultat["rolle_rigtig"], resultat["arbejdsform_rigtig"]) == (1.0, 1.0)
    assert resultat["teknologi_recall"] == pytest.approx(2 / 3, abs=1e-3)
    assert resultat["baseline_rolle_hyppigste"] == 0.5


def test_tom_mappe_afvises(tmp_path):
    mappe, profiler = skriv(tmp_path, {})

    with pytest.raises(ValueError):
        maal(mappe, profiler)


def test_maalingen_gemmes_i_en_fil_rapporten_kan_citere(tmp_path):
    fil = tmp_path / "udtraek_maaling.json"

    maal_og_gem(fil)

    gemt = json.loads(fil.read_text(encoding="utf-8"))
    assert gemt["cv_filer"]["antal_cv"] == 300
