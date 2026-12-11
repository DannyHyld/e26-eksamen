"""Unit-tests af use casen, der skifter en profils status. Repository i hukommelsen."""

from uuid import uuid4

import pytest

from application.fejl import IkkeFundetFejl
from application.katalog.profilstatus import skift_status
from domain.fejl import ProfilFrameldtFejl
from domain.katalog.value_objects import ProfilStatus
from tests.unit.testdata import I_DAG, TIDSPUNKT, lav_konsulent_profil


class ProfilerIHukommelsen:
    def __init__(self, *profiler) -> None:
        self.profiler = {p.id: p for p in profiler}
        self.gemt = []

    def hent(self, konsulent_id):
        return self.profiler.get(konsulent_id)

    def gem(self, profil) -> None:
        self.gemt.append(profil)


@pytest.mark.parametrize(
    ("fra", "til"),
    [
        (ProfilStatus.AKTIV, "inaktiv"),
        (ProfilStatus.INAKTIV, "aktiv"),
        (ProfilStatus.AKTIV, "frameldt"),
    ],
)
def test_status_skiftes_og_gemmes(fra, til):
    profil = lav_konsulent_profil(fra)
    repo = ProfilerIHukommelsen(profil)

    resultat = skift_status(repo, profil.id, til, TIDSPUNKT)

    assert resultat.status is ProfilStatus(til)
    assert repo.gemt == [profil]


def test_frameldt_profil_kan_ikke_aktiveres_og_gemmes_ikke():
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG)
    repo = ProfilerIHukommelsen(profil)

    with pytest.raises(ProfilFrameldtFejl):
        skift_status(repo, profil.id, "aktiv", TIDSPUNKT)

    assert repo.gemt == []


def test_ukendt_profil_giver_ikke_fundet():
    with pytest.raises(IkkeFundetFejl):
        skift_status(ProfilerIHukommelsen(), uuid4(), "inaktiv", TIDSPUNKT)


def test_ukendt_status_afvises():
    profil = lav_konsulent_profil()

    with pytest.raises(ValueError):
        skift_status(ProfilerIHukommelsen(profil), profil.id, "pause", TIDSPUNKT)
