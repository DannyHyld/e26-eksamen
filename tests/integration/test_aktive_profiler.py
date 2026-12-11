"""Integrationstest af adapteren, der giver KandidatMatch de aktive profiler. Syntetiske data."""

import pytest

from domain.katalog.value_objects import AnonymiseretProfil, ProfilStatus
from infrastructure.repositories.aktive_profiler import MySQLAktiveProfiler
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from tests.unit.testdata import I_DAG, lav_konsulent_profil

pytestmark = pytest.mark.integration


def test_kun_aktive_profiler_naar_kandidatmatch_og_kun_det_anonymiserede_udsnit(forbindelse):
    repo = MySQLKonsulentProfilRepository(forbindelse)
    aktiv = lav_konsulent_profil(ProfilStatus.AKTIV)
    inaktiv = lav_konsulent_profil(ProfilStatus.INAKTIV)
    frameldt = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG)
    for profil in (aktiv, inaktiv, frameldt):
        repo.gem(profil)
    adapter = MySQLAktiveProfiler(forbindelse)

    [profil] = adapter.aktive_profiler()

    assert isinstance(profil, AnonymiseretProfil)
    assert profil.konsulent_id == aktiv.id
    assert adapter.aktive_ids({aktiv.id, inaktiv.id, frameldt.id}) == {aktiv.id}
