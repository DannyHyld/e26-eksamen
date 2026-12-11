"""Integrationstests af hændelseslæseren og slettejobbet mod en rigtig MySQL. Syntetiske data."""

import hashlib
from datetime import timedelta
from uuid import uuid4

import pytest

import infrastructure.jobs.behandl_haendelser as laeser_modul
import infrastructure.jobs.slet_frameldte as slette_modul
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
    """Spiller en anden proces, der arbejder på samme tid som jobbet."""
    connection = connect()
    yield connection
    connection.close()


def raekker(forbindelse, sql: str, *parametre) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql, parametre or None)
        resultat = list(cursor.fetchall())
    forbindelse.commit()
    return resultat


def ny_profil(forbindelse):
    profil = lav_konsulent_profil()
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)
    return profil


def shortlist_med(forbindelse, profil, godkendt=False) -> Shortlist:
    opgave = lav_opgave()
    MySQLOpgaveRepository(forbindelse).gem(opgave)
    shortlist = Shortlist.opret(opgave_id=opgave.id, tidspunkt=TIDSPUNKT)
    shortlist.tilfoej_kandidat(profil.til_anonymiseret_profil(), lav_score(), lav_kravprofil())
    if godkendt:
        shortlist.godkend("searcher-1", {profil.id}, TIDSPUNKT)
    MySQLShortlistRepository(forbindelse).gem(shortlist)
    return shortlist


def deaktiver(forbindelse, profil) -> None:
    profil.deaktiver(TIDSPUNKT)
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)


def markeret(forbindelse, shortlist) -> bool:
    return MySQLShortlistRepository(forbindelse).hent(shortlist.id).kandidater[0].markeret_inaktiv


def ubehandlede(forbindelse) -> int:
    sql = (
        "SELECT COUNT(*) FROM domaenehaendelser WHERE behandlet IS NULL"
        " AND haendelsestype = 'KonsulentProfilDeaktiveret'"
    )
    return raekker(forbindelse, sql)[0][0]


# Hændelseslæseren


def test_inaktiv_profil_markeres_paa_alle_aabne_shortlister_men_ikke_paa_godkendt(
    forbindelse, anden_forbindelse
):
    profil = ny_profil(forbindelse)
    aabne = [shortlist_med(forbindelse, profil), shortlist_med(forbindelse, profil)]
    godkendt = shortlist_med(forbindelse, profil, godkendt=True)
    deaktiver(forbindelse, profil)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert antal == 1
    assert all(markeret(forbindelse, s) for s in aabne)
    assert not markeret(forbindelse, godkendt)
    sql = "SELECT COUNT(*) FROM domaenehaendelser WHERE haendelsestype = 'KandidatMarkeretInaktiv'"
    assert raekker(forbindelse, sql) == [(2,)]
    assert ubehandlede(forbindelse) == 0


def test_anden_koersel_behandler_intet_og_giver_ingen_dobbelte_haendelser(
    forbindelse, anden_forbindelse
):
    profil = ny_profil(forbindelse)
    shortlist_med(forbindelse, profil)
    deaktiver(forbindelse, profil)
    behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    sql = "SELECT COUNT(*) FROM domaenehaendelser WHERE haendelsestype = 'KandidatMarkeretInaktiv'"
    assert antal == 0
    assert raekker(forbindelse, sql) == [(1,)]


def test_mange_haendelser_behandles_i_portioner(forbindelse, anden_forbindelse):
    for _ in range(3):
        deaktiver(forbindelse, ny_profil(forbindelse))

    assert behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT, antal=2) == 2
    assert behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT, antal=2) == 1


def test_laast_haendelse_springes_over_men_de_andre_behandles(
    forbindelse, anden_forbindelse, tredje_forbindelse
):
    deaktiver(forbindelse, ny_profil(forbindelse))
    deaktiver(forbindelse, ny_profil(forbindelse))
    [(foerste_id,)] = raekker(forbindelse, "SELECT MIN(id) FROM domaenehaendelser")
    try:
        # En anden kørsel har låst den første hændelse og er ikke færdig endnu.
        with tredje_forbindelse.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM domaenehaendelser WHERE id = %s FOR UPDATE", (foerste_id,)
            )

        antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)
    finally:
        tredje_forbindelse.rollback()

    assert antal == 1
    sql = "SELECT behandlet FROM domaenehaendelser WHERE id = %s"
    assert raekker(forbindelse, sql, foerste_id) == [(None,)]


def test_andre_haendelsestyper_behandles_ikke(forbindelse, anden_forbindelse):
    profil = lav_konsulent_profil(ProfilStatus.INAKTIV)
    profil.aktiver(I_DAG, TIDSPUNKT)
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert antal == 0
    sql = (
        "SELECT behandlet FROM domaenehaendelser WHERE haendelsestype = 'KonsulentProfilAktiveret'"
    )
    assert raekker(forbindelse, sql) == [(None,)]


def test_profil_der_er_aktiv_igen_markeres_ikke(forbindelse, anden_forbindelse):
    profil = ny_profil(forbindelse)
    aaben = shortlist_med(forbindelse, profil)
    deaktiver(forbindelse, profil)
    profil.aktiver(I_DAG, TIDSPUNKT)
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert antal == 1
    assert not markeret(forbindelse, aaben)


def test_oedelagt_haendelse_springes_over_uden_at_stoppe_de_andre(forbindelse, anden_forbindelse):
    with forbindelse.cursor() as cursor:
        cursor.execute(
            "INSERT INTO domaenehaendelser (haendelsestype, aggregat_type, aggregat_id,"
            " payload_json, tidspunkt) VALUES ('KonsulentProfilDeaktiveret', 'KonsulentProfil',"
            " %s, '{}', %s)",
            (str(uuid4()), TIDSPUNKT.replace(tzinfo=None)),
        )
    forbindelse.commit()
    deaktiver(forbindelse, ny_profil(forbindelse))

    antal = behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert antal == 1
    assert ubehandlede(forbindelse) == 1


def test_konflikt_ved_samtidig_gemning_lader_haendelsen_staa_til_naeste_gang(
    forbindelse, anden_forbindelse, tredje_forbindelse, monkeypatch
):
    profil = ny_profil(forbindelse)
    aaben = shortlist_med(forbindelse, profil)
    deaktiver(forbindelse, profil)

    class SamtidigSearcher(MySQLShortlistRepository):
        """En searcher gemmer shortlisten, lige efter læseren har hentet den."""

        def hent_aabne_med_kandidat(self, konsulent_id):
            fundne = super().hent_aabne_med_kandidat(konsulent_id)
            with tredje_forbindelse.cursor() as cursor:
                cursor.execute(
                    "UPDATE shortlister SET version = version + 1 WHERE id = %s", (str(aaben.id),)
                )
            tredje_forbindelse.commit()
            return fundne

    monkeypatch.setattr(laeser_modul, "MySQLShortlistRepository", SamtidigSearcher)
    assert behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT) == 0
    assert ubehandlede(forbindelse) == 1

    monkeypatch.undo()
    assert behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT) == 1
    assert markeret(forbindelse, aaben)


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


@pytest.mark.parametrize(("dage", "slettes"), [(29, False), (30, True), (31, True)])
def test_profil_slettes_fra_praecis_30_dage_med_erfaringer_og_cv_kilde(forbindelse, dage, slettes):
    profil = frameldt_for(forbindelse, dage)

    antal = slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)

    findes = MySQLKonsulentProfilRepository(forbindelse).hent(profil.id) is not None
    erfaringer = raekker(
        forbindelse,
        "SELECT COUNT(*) FROM kompetenceerfaringer WHERE konsulent_id = %s",
        str(profil.id),
    )[0][0]
    kilder = raekker(
        forbindelse, "SELECT COUNT(*) FROM cv_kilder WHERE konsulent_id = %s", str(profil.id)
    )[0][0]
    assert antal == (1 if slettes else 0)
    assert findes is not slettes
    assert (erfaringer == 0, kilder == 0) == (slettes, slettes)


def test_aktive_profiler_slettes_aldrig(forbindelse):
    aktiv = ny_profil(forbindelse)

    assert slet_frameldte(forbindelse, I_DAG, TIDSPUNKT) == 0
    assert MySQLKonsulentProfilRepository(forbindelse).hent(aktiv.id) is not None


def test_slettejobbet_kan_koeres_igen_uden_at_slette_mere(forbindelse):
    frameldt_for(forbindelse, 31)
    slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)

    assert slet_frameldte(forbindelse, I_DAG, TIDSPUNKT) == 0


def test_konflikt_i_slettejobbet_lader_profilen_staa_til_naeste_gang(
    forbindelse, tredje_forbindelse, monkeypatch
):
    profil = frameldt_for(forbindelse, 31)

    class SamtidigAendring(MySQLKonsulentProfilRepository):
        """Profilen bliver gemt af en anden, lige efter jobbet har hentet den."""

        def hent(self, konsulent_id):
            hentet = super().hent(konsulent_id)
            with tredje_forbindelse.cursor() as cursor:
                cursor.execute(
                    "UPDATE konsulentprofiler SET version = version + 1 WHERE id = %s",
                    (str(konsulent_id),),
                )
            tredje_forbindelse.commit()
            return hentet

    monkeypatch.setattr(slette_modul, "MySQLKonsulentProfilRepository", SamtidigAendring)
    assert slet_frameldte(forbindelse, I_DAG, TIDSPUNKT) == 0
    assert MySQLKonsulentProfilRepository(forbindelse).hent(profil.id) is not None

    monkeypatch.undo()
    assert slet_frameldte(forbindelse, I_DAG, TIDSPUNKT) == 1


def test_frameldt_profil_markeres_paa_aabne_shortlister_og_slettes_efter_fristen(
    forbindelse, anden_forbindelse
):
    profil = ny_profil(forbindelse)
    aaben = shortlist_med(forbindelse, profil)
    profil.frameld(I_DAG - timedelta(days=31), TIDSPUNKT)
    MySQLKonsulentProfilRepository(forbindelse).gem(profil)

    slet_frameldte(forbindelse, I_DAG, TIDSPUNKT)
    behandl_haendelser(forbindelse, anden_forbindelse, TIDSPUNKT)

    assert markeret(forbindelse, aaben)
    assert MySQLKonsulentProfilRepository(forbindelse).hent(profil.id) is None
    sql = (
        "SELECT COUNT(*) FROM domaenehaendelser WHERE behandlet IS NULL"
        " AND haendelsestype IN ('KonsulentProfilDeaktiveret', 'KonsulentProfilSlettet')"
    )
    assert raekker(forbindelse, sql) == [(0,)]
