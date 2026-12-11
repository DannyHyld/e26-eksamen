"""Integrationstests af MySQLKonsulentProfilRepository mod en rigtig MySQL. Syntetiske data."""

import hashlib
import json
from datetime import timedelta
from uuid import uuid4

import pytest

from domain.fejl import KonfliktVedOpdatering
from domain.katalog.value_objects import ProfilStatus
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from tests.unit.testdata import I_DAG, TIDSPUNKT, lav_konsulent_profil

pytestmark = pytest.mark.integration


def gemte_haendelser(forbindelse, aggregat_id) -> list[tuple[str, dict]]:
    with forbindelse.cursor() as cursor:
        cursor.execute(
            "SELECT haendelsestype, payload_json FROM domaenehaendelser"
            " WHERE aggregat_id = %s ORDER BY id",
            (str(aggregat_id),),
        )
        raekker = cursor.fetchall()
    forbindelse.commit()
    return [(type_, json.loads(payload)) for type_, payload in raekker]


def antal(forbindelse, sql: str, konsulent_id) -> int:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql, (str(konsulent_id),))
        (resultat,) = cursor.fetchone()
    forbindelse.commit()
    return resultat


def test_gemt_profil_kan_hentes_igen_med_erfaringer_og_sprog(forbindelse):
    repo = MySQLKonsulentProfilRepository(forbindelse)
    profil = lav_konsulent_profil()

    repo.gem(profil)

    assert repo.hent(profil.id) == profil


def test_ukendt_profil_giver_none(forbindelse):
    assert MySQLKonsulentProfilRepository(forbindelse).hent(uuid4()) is None


def test_statusaendring_gemmes_med_haendelse_og_ny_version(forbindelse):
    repo = MySQLKonsulentProfilRepository(forbindelse)
    profil = lav_konsulent_profil()
    repo.gem(profil)

    profil.deaktiver(TIDSPUNKT)
    repo.gem(profil)

    hentet = repo.hent(profil.id)
    assert hentet.status is ProfilStatus.INAKTIV
    assert hentet.version == profil.version == 2
    assert profil.haendelser == []
    [(type_, payload)] = gemte_haendelser(forbindelse, profil.id)
    assert type_ == "KonsulentProfilDeaktiveret"
    assert payload["ny_status"] == "inaktiv"
    assert payload["konsulent_id"] == str(profil.id)


def test_foraeldet_version_giver_konflikt_og_gemmer_intet(forbindelse, anden_forbindelse):
    repo_a = MySQLKonsulentProfilRepository(forbindelse)
    repo_b = MySQLKonsulentProfilRepository(anden_forbindelse)
    profil = lav_konsulent_profil()
    repo_a.gem(profil)
    a = repo_a.hent(profil.id)
    b = repo_b.hent(profil.id)

    a.deaktiver(TIDSPUNKT)
    repo_a.gem(a)
    b.frameld(I_DAG, TIDSPUNKT)

    with pytest.raises(KonfliktVedOpdatering):
        repo_b.gem(b)

    assert repo_a.hent(profil.id).status is ProfilStatus.INAKTIV
    assert [t for t, _ in gemte_haendelser(forbindelse, profil.id)] == [
        "KonsulentProfilDeaktiveret"
    ]


def test_kun_aktive_profiler_hentes_til_match(forbindelse):
    repo = MySQLKonsulentProfilRepository(forbindelse)
    aktiv = lav_konsulent_profil(ProfilStatus.AKTIV)
    inaktiv = lav_konsulent_profil(ProfilStatus.INAKTIV)
    frameldt = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG)
    for profil in (aktiv, inaktiv, frameldt):
        repo.gem(profil)

    assert repo.hent_aktive() == [aktiv]
    assert repo.aktive_ids({aktiv.id, inaktiv.id, frameldt.id}) == {aktiv.id}
    assert repo.aktive_ids(set()) == set()


def test_sletning_fjerner_profil_erfaringer_og_cv_kilde_men_beholder_haendelsen(forbindelse):
    repo = MySQLKonsulentProfilRepository(forbindelse)
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG - timedelta(days=30))
    repo.gem(profil)
    with forbindelse.cursor() as cursor:
        cursor.execute(
            "INSERT INTO cv_kilder (id, cv_hash, konsulent_id, kilde_reference)"
            " VALUES (%s, %s, %s, %s)",
            (
                str(uuid4()),
                hashlib.sha256(b"syntetisk cv").hexdigest(),
                str(profil.id),
                "syntetisk/kilde-1",
            ),
        )
    forbindelse.commit()

    profil.slet_efter_frist(I_DAG, TIDSPUNKT)
    repo.gem(profil)

    assert repo.hent(profil.id) is None
    sql_erfaringer = "SELECT COUNT(*) FROM kompetenceerfaringer WHERE konsulent_id = %s"
    sql_kilder = "SELECT COUNT(*) FROM cv_kilder WHERE konsulent_id = %s"
    assert antal(forbindelse, sql_erfaringer, profil.id) == 0
    assert antal(forbindelse, sql_kilder, profil.id) == 0
    assert [t for t, _ in gemte_haendelser(forbindelse, profil.id)] == ["KonsulentProfilSlettet"]
