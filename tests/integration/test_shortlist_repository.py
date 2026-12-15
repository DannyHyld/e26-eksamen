"""Integrationstests af MySQLShortlistRepository mod en rigtig MySQL. Syntetiske data."""

import pymysql
import pytest

from domain.fejl import KonfliktVedOpdatering
from domain.match.shortlist import Shortlist
from domain.match.value_objects import KandidatBeslutning, MatchScore, ShortlistStatus
from infrastructure.repositories.opgave_repository import MySQLOpgaveRepository
from infrastructure.repositories.shortlist_repository import MySQLShortlistRepository
from tests.unit.testdata import TIDSPUNKT, lav_kravprofil, lav_opgave, lav_profil, lav_score

pytestmark = pytest.mark.integration

KRAV = lav_kravprofil("COBOL")


def ny_shortlist(forbindelse, *profiler) -> Shortlist:
    # Shortlisten peger på en opgave med fremmednøgle, så opgaven skal gemmes først.
    opgave = lav_opgave()
    MySQLOpgaveRepository(forbindelse).gem(opgave)
    shortlist = Shortlist.opret(opgave_id=opgave.id, tidspunkt=TIDSPUNKT)
    for profil in profiler:
        shortlist.tilfoej_kandidat(profil, lav_score(), KRAV)
    return shortlist


def gemte_haendelsestyper(forbindelse, aggregat_id) -> list[str]:
    with forbindelse.cursor() as cursor:
        cursor.execute(
            "SELECT haendelsestype FROM domaenehaendelser WHERE aggregat_id = %s ORDER BY id",
            (str(aggregat_id),),
        )
        typer = [r[0] for r in cursor.fetchall()]
    forbindelse.commit()
    return typer


def test_gemt_shortlist_kan_hentes_med_kandidater_i_samme_raekkefoelge(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    a, b, c = lav_profil(), lav_profil(), lav_profil()
    shortlist = ny_shortlist(forbindelse)
    for profil, score in ((a, 91.5), (b, 80), (c, 72.25)):
        shortlist.tilfoej_kandidat(
            profil, MatchScore(score, "test-v1", ("COBOL i bank", "Udvikler i 6 år")), KRAV
        )
    shortlist.afvis_kandidat(c.konsulent_id, "Mangler z/OS", TIDSPUNKT)

    repo.gem(shortlist)

    assert repo.hent(shortlist.id) == shortlist
    assert gemte_haendelsestyper(forbindelse, shortlist.id) == [
        "ShortlistOprettet",
        "KandidatAfvist",
    ]


def test_godkendelse_gemmes_med_status_godkendt_af_og_tidspunkt(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    profil = lav_profil()
    shortlist = ny_shortlist(forbindelse, profil)
    repo.gem(shortlist)

    shortlist.godkend("searcher-1", {profil.konsulent_id}, TIDSPUNKT)
    repo.gem(shortlist)

    hentet = repo.hent(shortlist.id)
    assert hentet.status is ShortlistStatus.GODKENDT
    assert hentet.godkendt_af == "searcher-1"
    assert hentet.godkendt_tidspunkt == TIDSPUNKT
    assert hentet.kandidater[0].beslutning is KandidatBeslutning.GODKENDT
    assert hentet.version == 2
    assert gemte_haendelsestyper(forbindelse, shortlist.id)[-1] == "ShortlistGodkendt"


def test_to_samtidige_gemninger_kan_ikke_omgaa_loftet_paa_fem(forbindelse, anden_forbindelse):
    repo_a = MySQLShortlistRepository(forbindelse)
    repo_b = MySQLShortlistRepository(anden_forbindelse)
    shortlist = ny_shortlist(forbindelse, *(lav_profil() for _ in range(4)))
    repo_a.gem(shortlist)
    a = repo_a.hent(shortlist.id)
    b = repo_b.hent(shortlist.id)
    femte_a, femte_b = lav_profil(), lav_profil()

    a.tilfoej_kandidat(femte_a, lav_score(), KRAV)
    repo_a.gem(a)
    b.tilfoej_kandidat(femte_b, lav_score(), KRAV)

    with pytest.raises(KonfliktVedOpdatering):
        repo_b.gem(b)

    kandidater = [k.konsulent_id for k in repo_a.hent(shortlist.id).kandidater]
    assert len(kandidater) == 5
    assert femte_a.konsulent_id in kandidater
    assert femte_b.konsulent_id not in kandidater


def test_kun_aabne_shortlister_findes_til_haendelseslaeseren(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    profil = lav_profil()
    aaben = ny_shortlist(forbindelse, profil)
    godkendt = ny_shortlist(forbindelse, profil)
    godkendt.godkend("searcher-1", {profil.konsulent_id}, TIDSPUNKT)
    repo.gem(aaben)
    repo.gem(godkendt)

    fundne = repo.hent_aabne_med_kandidat(profil.konsulent_id)

    assert [s.id for s in fundne] == [aaben.id]


def test_databasen_afviser_samme_kandidat_to_gange_paa_en_shortlist(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    profil = lav_profil()
    shortlist = ny_shortlist(forbindelse, profil)
    repo.gem(shortlist)

    # Går uden om domænet for at vise, at databasen også stopper en dublet (I3).
    with pytest.raises(pymysql.err.IntegrityError), forbindelse.cursor() as cursor:
        cursor.execute(
            "INSERT INTO shortlist_kandidater (shortlist_id, konsulent_id, match_score,"
            " model_version, match_aarsager_json, beslutning) VALUES (%s, %s, 50, 'v1', '[]',"
            " 'foreslaaet')",
            (str(shortlist.id), str(profil.konsulent_id)),
        )
    forbindelse.rollback()


def test_aaben_shortlist_kan_findes_for_opgaven_men_ikke_en_godkendt(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    profil = lav_profil()
    shortlist = ny_shortlist(forbindelse, profil)
    repo.gem(shortlist)

    assert repo.hent_aaben_for_opgave(shortlist.opgave_id).id == shortlist.id

    shortlist.godkend("searcher-1", {profil.konsulent_id}, TIDSPUNKT)
    repo.gem(shortlist)

    assert repo.hent_aaben_for_opgave(shortlist.opgave_id) is None


def test_v3_score_gemmes_ved_siden_af_ml_scoren(forbindelse):
    repo = MySQLShortlistRepository(forbindelse)
    a, b = lav_profil(), lav_profil()
    shortlist = ny_shortlist(forbindelse)
    shortlist.tilfoej_kandidat(a, MatchScore(91.5, "ml+falsk/trin2-v3", ("God",), 80.0), KRAV)
    shortlist.tilfoej_kandidat(b, MatchScore(72.25, "ml"), KRAV)

    repo.gem(shortlist)

    hentet = repo.hent(shortlist.id)
    assert [k.match_score.score for k in hentet.kandidater] == [91.5, 72.25]
    assert [k.match_score.trin2_score for k in hentet.kandidater] == [80.0, None]
