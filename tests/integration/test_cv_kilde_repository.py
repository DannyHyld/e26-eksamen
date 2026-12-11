"""Integrationstests af MySQLCVKildeRepository mod en rigtig MySQL (I2). Syntetiske data."""

import pytest

from application.indtag.cv_indtag_service import CVFindesAllerede, beregn_cv_hash
from domain.katalog.konsulent_profil import KonsulentProfil
from infrastructure.repositories.cv_kilde_repository import MySQLCVKildeRepository
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from tests.unit.testdata import I_DAG, TIDSPUNKT, lav_erfaring

pytestmark = pytest.mark.integration

CV_HASH = beregn_cv_hash("Syntetisk CV til integrationstest")


def ny_profil() -> KonsulentProfil:
    return KonsulentProfil.opret(
        erfaringer=(lav_erfaring("COBOL"),),
        sikkerhedsgodkendt=False,
        sprog=frozenset({"dansk"}),
        cv_hash=CV_HASH,
        i_dag=I_DAG,
        tidspunkt=TIDSPUNKT,
    )


def antal(forbindelse, sql: str) -> int:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql)
        (resultat,) = cursor.fetchone()
    forbindelse.commit()
    return resultat


def test_profil_og_cv_kilde_gemmes_sammen_og_kan_findes(forbindelse):
    repo = MySQLCVKildeRepository(forbindelse)
    profil = ny_profil()

    repo.opret(profil, CV_HASH, "syntetisk/cv/CONS-001.txt")

    assert repo.find_konsulent(CV_HASH) == profil.id
    assert MySQLKonsulentProfilRepository(forbindelse).hent(profil.id) is not None
    assert antal(forbindelse, "SELECT COUNT(*) FROM domaenehaendelser") == 1


def test_samme_hash_to_gange_giver_ingen_ekstra_profil(forbindelse):
    repo = MySQLCVKildeRepository(forbindelse)
    repo.opret(ny_profil(), CV_HASH, "syntetisk/cv/CONS-001.txt")

    with pytest.raises(CVFindesAllerede):
        repo.opret(ny_profil(), CV_HASH, "syntetisk/cv/CONS-001-kopi.txt")

    # Transaktionen rullede den anden profil tilbage, så der ikke ligger en forældreløs profil.
    assert antal(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == 1
    assert antal(forbindelse, "SELECT COUNT(*) FROM cv_kilder") == 1


def test_ukendt_hash_giver_none(forbindelse):
    assert MySQLCVKildeRepository(forbindelse).find_konsulent(CV_HASH) is None
