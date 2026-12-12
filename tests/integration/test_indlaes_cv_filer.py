"""Integrationstests af indlæsning af CV-filer fra en mappe mod en rigtig MySQL.

CV'erne er syntetiske, og personoplysningerne er tydeligt falske. Testene viser, at intet af
dem når databasen.
"""

from uuid import UUID

import pytest

from infrastructure.acl.mappe_cv_kilde import MappeCVKilde
from infrastructure.db.opret_skema import opret_skema
from infrastructure.jobs.indlaes_cv_filer import indlaes_cv_filer
from infrastructure.repositories.cv_tekst_repository import MySQLCVTekster
from tests.unit.testdata import TIDSPUNKT

pytestmark = pytest.mark.integration

UDVIKLER = """Testkonsulent 101
Testvej 101, 0000 Testby | konsulent101@example.com | +45 00 00 01 01

Profil
Mainframe-udvikler i banksektoren. Testkonsulent 101 skrev COBOL i otte år.
Arbejdssprog: dansk og engelsk. Sikkerhedsgodkendt.
"""

PROJEKTLEDER = """Testkonsulent 102
Testvej 102, 0000 Testby | konsulent102@example.com | +45 00 00 01 02

Profil
IT-projektleder i banksektoren. Testkonsulent 102 var ansvarlig for COBOL-migreringen i seks år.
Arbejdssprog: dansk. Ikke sikkerhedsgodkendt.
"""

UDEN_TEKNOLOGI = "Testkonsulent 103\n\nGlad og samarbejdsvillig."

FALSKE_SPOR = ("Testkonsulent", "example.com", "+45 00", "Testvej", "Testby")
TABELLER = (
    "konsulentprofiler",
    "kompetenceerfaringer",
    "cv_kilder",
    "domaenehaendelser",
    "audit_log",
)


def skriv(mappe, **filer) -> MappeCVKilde:
    for navn, tekst in filer.items():
        (mappe / f"{navn}.txt").write_text(tekst, encoding="utf-8")
    return MappeCVKilde(mappe)


def raekker(forbindelse, sql: str) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql)
        resultat = list(cursor.fetchall())
    forbindelse.commit()
    return resultat


def test_cv_filer_bliver_til_profiler_med_udtrukne_erfaringer(forbindelse, tmp_path):
    kilde = skriv(tmp_path, **{"CONS-101": UDVIKLER, "CONS-102": PROJEKTLEDER})

    resultat = indlaes_cv_filer(forbindelse, kilde, TIDSPUNKT)

    assert (resultat.nye, resultat.eksisterende, resultat.afviste) == (2, 0, 0)
    erfaringer = raekker(
        forbindelse, "SELECT rolle, teknologi, arbejdsform FROM kompetenceerfaringer"
    )
    assert sorted(erfaringer) == [
        ("projektleder", "COBOL", "ledte"),
        ("udvikler", "COBOL", "kodede"),
    ]


def test_ingen_falske_personoplysninger_naar_databasen(forbindelse, tmp_path):
    indlaes_cv_filer(forbindelse, skriv(tmp_path, **{"CONS-101": UDVIKLER}), TIDSPUNKT)

    alt_i_databasen = " ".join(str(raekker(forbindelse, f"SELECT * FROM {t}")) for t in TABELLER)

    for spor in FALSKE_SPOR:
        assert spor not in alt_i_databasen


def test_cv_uden_teknologier_springes_over_uden_at_stoppe_resten(forbindelse, tmp_path):
    kilde = skriv(tmp_path, **{"CONS-101": UDVIKLER, "CONS-103": UDEN_TEKNOLOGI})

    resultat = indlaes_cv_filer(forbindelse, kilde, TIDSPUNKT)

    assert (resultat.nye, resultat.afviste) == (1, 1)


def test_anden_koersel_opretter_ingen_nye_profiler(forbindelse, tmp_path):
    kilde = skriv(tmp_path, **{"CONS-101": UDVIKLER, "CONS-102": PROJEKTLEDER})
    indlaes_cv_filer(forbindelse, kilde, TIDSPUNKT)

    resultat = indlaes_cv_filer(forbindelse, kilde, TIDSPUNKT)

    assert (resultat.nye, resultat.eksisterende) == (0, 2)
    assert raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(2,)]


def test_manglende_mappe_giver_fejl(forbindelse, tmp_path):
    with pytest.raises(FileNotFoundError):
        indlaes_cv_filer(forbindelse, MappeCVKilde(tmp_path / "findes_ikke"), TIDSPUNKT)


def test_den_rensede_tekst_gemmes_og_kan_hentes_til_trin_2(forbindelse, tmp_path):
    indlaes_cv_filer(forbindelse, skriv(tmp_path, **{"CONS-101": UDVIKLER}), TIDSPUNKT)
    [(konsulent_id,)] = raekker(forbindelse, "SELECT konsulent_id FROM cv_kilder")

    tekster = MySQLCVTekster(forbindelse).hent([UUID(konsulent_id)])

    [tekst] = tekster.values()
    assert "skrev COBOL i otte år" in tekst and "Testkonsulent" not in tekst


def test_skemaet_tilfoejer_kolonnen_til_en_gammel_tabel(forbindelse):
    with forbindelse.cursor() as cursor:
        cursor.execute("ALTER TABLE cv_kilder DROP COLUMN renset_tekst")
    forbindelse.commit()

    opret_skema(forbindelse)

    sql = (
        "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()"
        " AND TABLE_NAME = 'cv_kilder' AND COLUMN_NAME = 'renset_tekst'"
    )
    assert raekker(forbindelse, sql) == [(1,)]


def test_profiler_uden_gemt_tekst_springes_over_af_tekstopslaget(forbindelse, tmp_path):
    indlaes_cv_filer(forbindelse, skriv(tmp_path, **{"CONS-101": UDVIKLER}), TIDSPUNKT)
    [(konsulent_id,)] = raekker(forbindelse, "SELECT konsulent_id FROM cv_kilder")
    with forbindelse.cursor() as cursor:
        cursor.execute("UPDATE cv_kilder SET renset_tekst = NULL")
    forbindelse.commit()

    assert MySQLCVTekster(forbindelse).hent([UUID(konsulent_id)]) == {}


def test_skemaet_goer_modelversionen_bredere_i_en_gammel_tabel(forbindelse):
    with forbindelse.cursor() as cursor:
        cursor.execute("ALTER TABLE shortlist_kandidater MODIFY model_version VARCHAR(30) NOT NULL")
    forbindelse.commit()

    opret_skema(forbindelse)

    sql = (
        "SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS WHERE"
        " TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'shortlist_kandidater'"
        " AND COLUMN_NAME = 'model_version'"
    )
    assert raekker(forbindelse, sql) == [(80,)]
