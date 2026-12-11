"""Integrationstests af hændelseslæseren og slettejobbet mod en rigtig MySQL. Syntetiske data."""

import hashlib
from datetime import timedelta
from uuid import uuid4

import pytest

from domain.katalog.value_objects import ProfilStatus
from domain.match.shortlist import Shortlist
from infrastructure.database import connect
from infrastructure.jobs.behandl_haendelser import behandl_haendelser
from infrastructure.jobs.slet_frameldte import slet_frameldte
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from infrastructure.repositories.opgave_repository import MySQLOpgaveRepository
from infrastructure.repositories.shortlist_repository import MySQLShortlistRepository
from tests.unit.testdata import (
    I_DAG,
    TIDSPUNKT,
    lav_konsulent_profil,
    lav_kravprofil,
    lav_opgave,
    lav_score,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def tredje_forbindelse(forbindelse):
    connection = connect()
    yield connection
    connection.close()


def shortlist_med(forbindelse, profil, godkendt=False) -> Shortlist:
    opgave = lav_opgave()
    MySQLOpgaveRepository(forbindelse).gem(opgave)
    shortlist = Shortlist.opret(opgave_id=opgave.id, tidspunkt=TIDSPUNKT)
    shortlist.tilfoej_kandidat(profil.til_anonymiseret_profil(), lav_score(), lav_kravprofil())
    if godkendt:
        shortlist.godkend("searcher-1", {profil.id}, TIDSPUNKT)
    MySQLShortlistRepository(forbindelse).gem(shortlist)
    return shortlist


def raekker(forbindelse, sql: str) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql)
        resultat = list(cursor.fetchall())
    forbindelse.commit()
    return resultat


def deaktiveret_profil_paa_to_shortlister(forbindelse):
    profiler = MySQLKonsulentProfilRepository(forbindelse)
    profil = lav_konsulent_profil()
    profiler.gem(profil)
    aaben = shortlist_med(forbindelse, profil)
    godkendt = shortlist_med(forbindelse, profil, godkendt=True)
    profil.deaktiver(TIDSPUNKT)
    profiler.gem(profil)
    return aaben, godkendt


# Hændelseslæseren


def test_inaktiv_profil_markeres_paa_aaben_shortlist_men_ikke_paa_godkendt(
    forbindelse, anden_forbindelse
):
    aaben, godkendt = deaktiveret_profil_paa_to_shortlister(forbindelse)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    shortlister = MySQLShortlistRepository(forbindelse)
    assert antal == 1
    assert shortlister.hent(aaben.id).kandidater[0].markeret_inaktiv
    assert not shortlister.hent(godkendt.id).kandidater[0].markeret_inaktiv
    sql = "SELECT COUNT(*) FROM domaenehaendelser WHERE behandlet IS NOT NULL"
    assert raekker(forbindelse, sql) == [(1,)]


def test_anden_koersel_behandler_intet_og_giver_ingen_dobbelte_haendelser(
    forbindelse, anden_forbindelse
):
    deaktiveret_profil_paa_to_shortlister(forbindelse)
    behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    sql = "SELECT COUNT(*) FROM domaenehaendelser WHERE haendelsestype = 'KandidatMarkeretInaktiv'"
    assert antal == 0
    assert raekker(forbindelse, sql) == [(1,)]


def test_haendelse_laast_af_en_anden_koersel_springes_over(
    forbindelse, anden_forbindelse, tredje_forbindelse
):
    deaktiveret_profil_paa_to_shortlister(forbindelse)
    # En anden kørsel har låst hændelsen og er ikke færdig endnu.
    with tredje_forbindelse.cursor() as cursor:
        cursor.execute("SELECT id FROM domaenehaendelser WHERE behandlet IS NULL FOR UPDATE")

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    tredje_forbindelse.rollback()
    assert antal == 0


def test_ingen_haendelser_giver_nul(forbindelse, anden_forbindelse):
    assert behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT) == 0


# Slettejobbet


def frameldt_for(forbindelse, dage: int):
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG - timedelta(days=dage))
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)
    with forbindelse.cursor() as cursor:
        cursor.execute(
            "INSERT INTO cv_kilder (id, cv_hash, konsulent_id, kilde_reference)"
            " VALUES (%s, %s, %s, %s)",
            (
                str(uuid4()),
                hashlib.sha256(str(profil.id).encode()).hexdigest(),
                str(profil.id),
                "syntetisk/kilde",
            ),
        )
    forbindelse.commit()
    return profil


def test_kun_profiler_frameldt_i_mindst_30_dage_slettes_med_cv_kilde(forbindelse):
    gammel = frameldt_for(forbindelse, 31)
    ny = frameldt_for(forbindelse, 10)
    aktiv = lav_konsulent_profil()
    MySQLKonsulentProfilRepository(forbindelse).gem(aktiv)

    antal = slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)

    repo = MySQLKonsulentProfilRepository(forbindelse)
    assert antal == 1
    assert repo.hent(gammel.id) is None
    assert repo.hent(ny.id) is not None
    assert repo.hent(aktiv.id) is not None
    assert raekker(forbindelse, "SELECT konsulent_id FROM cv_kilder") == [(str(ny.id),)]


def test_slettejobbet_kan_koeres_igen_uden_at_slette_mere(forbindelse):
    frameldt_for(forbindelse, 31)
    slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)

    assert slet_frameldte(forbindelse, I_DAG, TIDSPUNKT) == 0


def test_slettet_profil_markeres_paa_aabne_shortlister_af_haendelseslaeseren(
    forbindelse, anden_forbindelse
):
    profil = frameldt_for(forbindelse, 31)
    # Profilen var aktiv, da den kom på shortlisten, og blev frameldt bagefter.
    with forbindelse.cursor() as cursor:
        cursor.execute("DELETE FROM domaenehaendelser")
    forbindelse.commit()
    aktiv_kopi = lav_konsulent_profil()
    aktiv_kopi.id = profil.id
    aaben = shortlist_med(forbindelse, aktiv_kopi)
    slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)

    behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert MySQLShortlistRepository(forbindelse).hent(aaben.id).kandidater[0].markeret_inaktiv
