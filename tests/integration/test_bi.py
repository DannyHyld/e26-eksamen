"""Integrationstests af Power BI-grundlaget: views, simulering og eksport mod MySQL."""

import csv

import pytest

from bi.eksporter import VIEWS, eksporter
from bi.simuler_aktivitet import simuler
from infrastructure.acl.mappe_cv_kilde import MappeCVKilde
from infrastructure.jobs.indlaes_cv_filer import indlaes_cv_filer
from tests.unit.testdata import TIDSPUNKT

pytestmark = pytest.mark.integration

CV = "Mainframe-udvikler i banksektoren. Skrev COBOL i {aar} år.\nArbejdssprog: dansk."
OPGAVE = {
    "titel": "COBOL i bank",
    "oensket_rolle": "udvikler",
    "branche": "bank",
    "skal_krav": [{"type": "teknologi", "vaerdi": "COBOL"}],
    "boer_krav": ["DB2"],
}


def test_simuleret_aktivitet_kan_eksporteres_til_power_bi(forbindelse, tmp_path):
    cv_mappe = tmp_path / "cv"
    cv_mappe.mkdir()
    for aar in range(3, 9):
        (cv_mappe / f"CONS-{aar}.txt").write_text(CV.format(aar=aar), encoding="utf-8")
    indlaes_cv_filer(forbindelse, MappeCVKilde(cv_mappe), TIDSPUNKT)

    resultat = simuler(forbindelse, [OPGAVE, OPGAVE | {"titel": "Endnu en"}])
    antal = eksporter(forbindelse, tmp_path / "eksport")

    assert resultat["godkendte"] == 2
    assert antal["bi_fakta_shortlist"] == 2 and antal["bi_dim_opgave"] == 2
    with (tmp_path / "eksport" / "bi_fakta_shortlist.csv").open(encoding="utf-8-sig") as fil:
        raekker = list(csv.DictReader(fil, delimiter=";"))
    assert all(int(r["minutter_til_godkendt"]) >= 20 for r in raekker)
    assert {f.stem for f in (tmp_path / "eksport").glob("*.csv")} == set(VIEWS)
