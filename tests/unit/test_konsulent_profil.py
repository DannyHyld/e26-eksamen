"""Unit-tests af aggregatet KonsulentProfil (I1 og I7). Ingen database."""

from datetime import timedelta

import pytest

from domain.events import (
    KonsulentProfilAktiveret,
    KonsulentProfilDeaktiveret,
    KonsulentProfilSlettet,
)
from domain.fejl import InaktivProfilFejl, OpbevaringsfristIkkeUdloebetFejl, ProfilFrameldtFejl
from domain.katalog.value_objects import ProfilStatus
from tests.unit.testdata import I_DAG, TIDSPUNKT, lav_konsulent_profil

# I1: kun aktive profiler må matches


def test_aktiv_profil_kan_matches():
    assert lav_konsulent_profil(ProfilStatus.AKTIV).kan_matches()


@pytest.mark.parametrize("status", [ProfilStatus.INAKTIV, ProfilStatus.FRAMELDT])
def test_inaktiv_eller_frameldt_profil_kan_ikke_matches(status):
    assert not lav_konsulent_profil(status).kan_matches()


def test_aktiv_profil_bliver_til_anonymiseret_profil_med_samme_kompetencer():
    profil = lav_konsulent_profil(ProfilStatus.AKTIV)

    anonym = profil.til_anonymiseret_profil()

    assert anonym.konsulent_id == profil.id
    assert anonym.erfaringer == profil.erfaringer
    assert anonym.sprog == profil.sprog
    assert anonym.sikkerhedsgodkendt == profil.sikkerhedsgodkendt


@pytest.mark.parametrize("status", [ProfilStatus.INAKTIV, ProfilStatus.FRAMELDT])
def test_inaktiv_eller_frameldt_profil_kan_ikke_sendes_til_match(status):
    with pytest.raises(InaktivProfilFejl):
        lav_konsulent_profil(status).til_anonymiseret_profil()


# Aktivering og deaktivering


def test_inaktiv_profil_kan_aktiveres_og_udsender_haendelse():
    profil = lav_konsulent_profil(ProfilStatus.INAKTIV)

    profil.aktiver(I_DAG, TIDSPUNKT)

    assert profil.status is ProfilStatus.AKTIV
    assert profil.sidst_opdateret == I_DAG
    assert profil.haendelser == [KonsulentProfilAktiveret(profil.id, TIDSPUNKT)]


def test_aktiv_profil_kan_deaktiveres_og_udsender_haendelse():
    profil = lav_konsulent_profil(ProfilStatus.AKTIV)

    profil.deaktiver(TIDSPUNKT)

    assert profil.status is ProfilStatus.INAKTIV
    assert profil.haendelser == [
        KonsulentProfilDeaktiveret(profil.id, ProfilStatus.INAKTIV, TIDSPUNKT)
    ]


def test_inaktiv_profil_der_deaktiveres_igen_udsender_ingen_ny_haendelse():
    profil = lav_konsulent_profil(ProfilStatus.INAKTIV)

    profil.deaktiver(TIDSPUNKT)

    assert profil.status is ProfilStatus.INAKTIV
    assert profil.haendelser == []


# I7: frameldte profiler


def test_frameldt_profil_kan_ikke_genaktiveres():
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG)

    with pytest.raises(ProfilFrameldtFejl):
        profil.aktiver(I_DAG, TIDSPUNKT)

    assert profil.status is ProfilStatus.FRAMELDT


def test_frameldt_profil_kan_ikke_omgaa_reglen_ved_at_blive_deaktiveret_foerst():
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG)

    with pytest.raises(ProfilFrameldtFejl):
        profil.deaktiver(TIDSPUNKT)

    assert profil.status is ProfilStatus.FRAMELDT


def test_framelding_saetter_dato_og_udsender_haendelse():
    profil = lav_konsulent_profil(ProfilStatus.AKTIV)

    profil.frameld(I_DAG, TIDSPUNKT)

    assert profil.status is ProfilStatus.FRAMELDT
    assert profil.frameldt_dato == I_DAG
    assert profil.haendelser == [
        KonsulentProfilDeaktiveret(profil.id, ProfilStatus.FRAMELDT, TIDSPUNKT)
    ]


def test_gentaget_framelding_beholder_foerste_dato_og_udsender_ingen_ny_haendelse():
    profil = lav_konsulent_profil(ProfilStatus.AKTIV)
    profil.frameld(I_DAG, TIDSPUNKT)

    profil.frameld(I_DAG + timedelta(days=10), TIDSPUNKT + timedelta(days=10))

    assert profil.frameldt_dato == I_DAG
    assert len(profil.haendelser) == 1


@pytest.mark.parametrize("dage", [30, 45])
def test_frameldt_profil_kan_slettes_naar_fristen_er_udloebet(dage):
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG - timedelta(days=dage))

    profil.slet_efter_frist(I_DAG, TIDSPUNKT)

    assert profil.haendelser == [KonsulentProfilSlettet(profil.id, TIDSPUNKT)]


def test_frameldt_profil_kan_ikke_slettes_foer_fristen():
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG - timedelta(days=29))

    with pytest.raises(OpbevaringsfristIkkeUdloebetFejl):
        profil.slet_efter_frist(I_DAG, TIDSPUNKT)

    assert profil.haendelser == []


@pytest.mark.parametrize("status", [ProfilStatus.AKTIV, ProfilStatus.INAKTIV])
def test_profil_der_ikke_er_frameldt_kan_ikke_slettes(status):
    profil = lav_konsulent_profil(status)

    with pytest.raises(OpbevaringsfristIkkeUdloebetFejl):
        profil.slet_efter_frist(I_DAG, TIDSPUNKT)


def test_fristen_kan_saettes_kortere_end_30_dage():
    profil = lav_konsulent_profil(ProfilStatus.FRAMELDT, frameldt_dato=I_DAG - timedelta(days=7))

    profil.slet_efter_frist(I_DAG, TIDSPUNKT, frist_dage=7)

    assert len(profil.haendelser) == 1
