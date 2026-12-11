"""Unit-tests af aggregatet Shortlist (I3 til I6) og af outbox-markeringen. Ingen database."""

from uuid import uuid4

import pytest

from domain.events import (
    KandidatAfvist,
    KandidatMarkeretInaktiv,
    MatchRangeringUdfoert,
    ShortlistGodkendt,
    ShortlistOprettet,
)
from domain.fejl import (
    AlleredeGodkendtFejl,
    DubletKandidatFejl,
    InaktivKandidatFejl,
    KandidatIkkePaaShortlistFejl,
    ManglendeAfvisningsAarsagFejl,
    ManglendeSkalKravFejl,
    ShortlistFuldFejl,
    TomShortlistFejl,
)
from domain.match.shortlist import Shortlist
from domain.match.value_objects import KandidatBeslutning, ShortlistStatus
from tests.unit.testdata import TIDSPUNKT, ids, lav_kravprofil, lav_profil, lav_score

KRAV = lav_kravprofil("COBOL")


def ny_shortlist() -> Shortlist:
    shortlist = Shortlist.opret(opgave_id=uuid4(), tidspunkt=TIDSPUNKT)
    shortlist.haendelser.clear()
    return shortlist


def shortlist_med(*profiler) -> Shortlist:
    shortlist = ny_shortlist()
    for profil in profiler:
        shortlist.tilfoej_kandidat(profil, lav_score(), KRAV)
    return shortlist


# Oprettelse


def test_ny_shortlist_er_aaben_og_udsender_oprettet_haendelse():
    opgave_id = uuid4()

    shortlist = Shortlist.opret(opgave_id=opgave_id, tidspunkt=TIDSPUNKT)

    assert shortlist.status is ShortlistStatus.AABEN
    assert shortlist.kandidater == []
    assert shortlist.haendelser == [ShortlistOprettet(shortlist.id, opgave_id, TIDSPUNKT)]


# I3: højst fem kandidater og ingen dubletter


def test_shortlist_kan_rumme_fem_kandidater():
    shortlist = shortlist_med(*(lav_profil() for _ in range(5)))

    assert len(shortlist.kandidater) == 5
    assert all(k.beslutning is KandidatBeslutning.FORESLAAET for k in shortlist.kandidater)


def test_sjette_kandidat_afvises():
    shortlist = shortlist_med(*(lav_profil() for _ in range(5)))

    with pytest.raises(ShortlistFuldFejl):
        shortlist.tilfoej_kandidat(lav_profil(), lav_score(), KRAV)


def test_afviste_kandidater_taeller_med_i_loftet_paa_fem():
    profiler = [lav_profil() for _ in range(5)]
    shortlist = shortlist_med(*profiler)
    shortlist.afvis_kandidat(profiler[0].konsulent_id, "Mangler bankerfaring", TIDSPUNKT)

    with pytest.raises(ShortlistFuldFejl):
        shortlist.tilfoej_kandidat(lav_profil(), lav_score(), KRAV)


def test_samme_konsulent_kan_ikke_tilfoejes_to_gange():
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    with pytest.raises(DubletKandidatFejl):
        shortlist.tilfoej_kandidat(profil, lav_score(), KRAV)


def test_afvist_konsulent_kan_ikke_tilfoejes_igen():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.afvis_kandidat(profil.konsulent_id, "Forkert rolle", TIDSPUNKT)

    with pytest.raises(DubletKandidatFejl):
        shortlist.tilfoej_kandidat(profil, lav_score(), KRAV)


def test_kandidat_kan_ikke_tilfoejes_til_godkendt_shortlist():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)

    with pytest.raises(AlleredeGodkendtFejl):
        shortlist.tilfoej_kandidat(lav_profil(), lav_score(), KRAV)


# I4: alle skal-krav skal være opfyldt


def test_kandidat_der_opfylder_alle_skal_krav_kommer_paa_listen():
    shortlist = ny_shortlist()
    profil = lav_profil(teknologier=("COBOL", "DB2"))

    shortlist.tilfoej_kandidat(profil, lav_score(), lav_kravprofil("COBOL", "DB2"))

    assert [k.konsulent_id for k in shortlist.kandidater] == [profil.konsulent_id]


def test_kandidat_uden_et_skal_krav_afvises():
    shortlist = ny_shortlist()
    profil = lav_profil(teknologier=("COBOL",))

    with pytest.raises(ManglendeSkalKravFejl):
        shortlist.tilfoej_kandidat(profil, lav_score(), lav_kravprofil("COBOL", "DB2"))

    assert shortlist.kandidater == []


# I6: afvisning kræver en årsag og en kandidat på listen


def test_afvisning_gemmer_aarsagen_uden_mellemrum_og_udsender_haendelse():
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    shortlist.afvis_kandidat(profil.konsulent_id, "  Mangler z/OS  ", TIDSPUNKT)

    kandidat = shortlist.kandidater[0]
    assert kandidat.beslutning is KandidatBeslutning.AFVIST
    assert kandidat.afvisnings_aarsag == "Mangler z/OS"
    assert shortlist.haendelser == [
        KandidatAfvist(shortlist.id, profil.konsulent_id, "Mangler z/OS", TIDSPUNKT)
    ]


@pytest.mark.parametrize("aarsag", ["", "   "])
def test_afvisning_uden_aarsag_afvises(aarsag):
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    with pytest.raises(ManglendeAfvisningsAarsagFejl):
        shortlist.afvis_kandidat(profil.konsulent_id, aarsag, TIDSPUNKT)

    assert shortlist.kandidater[0].beslutning is KandidatBeslutning.FORESLAAET


def test_afvisning_af_konsulent_der_ikke_er_paa_listen_afvises():
    shortlist = shortlist_med(lav_profil())

    with pytest.raises(KandidatIkkePaaShortlistFejl):
        shortlist.afvis_kandidat(uuid4(), "Forkert rolle", TIDSPUNKT)


def test_afvisning_paa_godkendt_shortlist_afvises():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)

    with pytest.raises(AlleredeGodkendtFejl):
        shortlist.afvis_kandidat(profil.konsulent_id, "Fortrudt", TIDSPUNKT)


# Outbox: marker_inaktiv skal tåle at blive kørt igen


def test_marker_inaktiv_markerer_kandidaten_og_udsender_haendelse():
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    shortlist.marker_inaktiv(profil.konsulent_id, TIDSPUNKT)

    assert shortlist.kandidater[0].markeret_inaktiv
    assert shortlist.haendelser == [
        KandidatMarkeretInaktiv(shortlist.id, profil.konsulent_id, TIDSPUNKT)
    ]


def test_marker_inaktiv_to_gange_giver_kun_en_haendelse():
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    shortlist.marker_inaktiv(profil.konsulent_id, TIDSPUNKT)
    shortlist.marker_inaktiv(profil.konsulent_id, TIDSPUNKT)

    assert len(shortlist.haendelser) == 1


def test_marker_inaktiv_for_konsulent_der_ikke_er_paa_listen_goer_intet():
    shortlist = shortlist_med(lav_profil())

    shortlist.marker_inaktiv(uuid4(), TIDSPUNKT)

    assert shortlist.haendelser == []
    assert not shortlist.kandidater[0].markeret_inaktiv


def test_marker_inaktiv_aendrer_ikke_en_godkendt_shortlist():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)
    shortlist.haendelser.clear()

    shortlist.marker_inaktiv(profil.konsulent_id, TIDSPUNKT)

    assert not shortlist.kandidater[0].markeret_inaktiv
    assert shortlist.haendelser == []


# I5: godkendelse


def test_shortlist_med_aktive_kandidater_kan_godkendes():
    a, b = lav_profil(), lav_profil()
    shortlist = shortlist_med(a, b)

    shortlist.godkend(" searcher-1 ", ids(a, b), TIDSPUNKT)

    assert shortlist.status is ShortlistStatus.GODKENDT
    assert shortlist.godkendt_af == "searcher-1"
    assert shortlist.godkendt_tidspunkt == TIDSPUNKT
    assert all(k.beslutning is KandidatBeslutning.GODKENDT for k in shortlist.kandidater)
    assert shortlist.haendelser == [ShortlistGodkendt(shortlist.id, "searcher-1", TIDSPUNKT)]


def test_tom_shortlist_kan_ikke_godkendes():
    shortlist = ny_shortlist()

    with pytest.raises(TomShortlistFejl):
        shortlist.godkend("searcher-1", set(), TIDSPUNKT)


def test_shortlist_med_kun_afviste_kandidater_kan_ikke_godkendes():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.afvis_kandidat(profil.konsulent_id, "Forkert rolle", TIDSPUNKT)

    with pytest.raises(TomShortlistFejl):
        shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)


def test_shortlist_kan_ikke_godkendes_to_gange():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)

    with pytest.raises(AlleredeGodkendtFejl):
        shortlist.godkend("searcher-1", ids(profil), TIDSPUNKT)


@pytest.mark.parametrize("searcher_id", ["", "   "])
def test_godkendelse_uden_searcher_afvises(searcher_id):
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    with pytest.raises(ValueError):
        shortlist.godkend(searcher_id, ids(profil), TIDSPUNKT)

    assert shortlist.status is ShortlistStatus.AABEN


def test_kandidat_markeret_inaktiv_blokerer_godkendelse():
    a, b = lav_profil(), lav_profil()
    shortlist = shortlist_med(a, b)
    shortlist.marker_inaktiv(b.konsulent_id, TIDSPUNKT)

    with pytest.raises(InaktivKandidatFejl):
        shortlist.godkend("searcher-1", ids(a, b), TIDSPUNKT)

    assert shortlist.status is ShortlistStatus.AABEN


def test_kandidat_der_ikke_laengere_er_aktiv_blokerer_godkendelse_foer_outbox_har_koert():
    a, b = lav_profil(), lav_profil()
    shortlist = shortlist_med(a, b)

    # b mangler i aktive_ids, men hændelseslæseren har endnu ikke markeret b.
    with pytest.raises(InaktivKandidatFejl):
        shortlist.godkend("searcher-1", ids(a), TIDSPUNKT)

    assert shortlist.status is ShortlistStatus.AABEN


def test_afvist_kandidat_der_senere_er_blevet_inaktiv_blokerer_ikke_godkendelse():
    aktiv, afvist = lav_profil(), lav_profil()
    shortlist = shortlist_med(aktiv, afvist)
    shortlist.afvis_kandidat(afvist.konsulent_id, "Forkert branche", TIDSPUNKT)
    shortlist.marker_inaktiv(afvist.konsulent_id, TIDSPUNKT)

    shortlist.godkend("searcher-1", ids(aktiv), TIDSPUNKT)

    beslutninger = {k.konsulent_id: k.beslutning for k in shortlist.kandidater}
    assert shortlist.status is ShortlistStatus.GODKENDT
    assert beslutninger[aktiv.konsulent_id] is KandidatBeslutning.GODKENDT
    assert beslutninger[afvist.konsulent_id] is KandidatBeslutning.AFVIST


# Rangering og gentagne afvisninger


def test_rangeringen_registreres_med_modelversion():
    shortlist = ny_shortlist()

    shortlist.registrer_rangering(3, "noegleord-v1", TIDSPUNKT)

    assert shortlist.haendelser == [
        MatchRangeringUdfoert(shortlist.opgave_id, 3, "noegleord-v1", TIDSPUNKT)
    ]


def test_samme_afvisning_to_gange_giver_kun_en_haendelse():
    profil = lav_profil()
    shortlist = shortlist_med(profil)

    shortlist.afvis_kandidat(profil.konsulent_id, "Mangler z/OS", TIDSPUNKT)
    shortlist.afvis_kandidat(profil.konsulent_id, " Mangler z/OS ", TIDSPUNKT)

    assert len(shortlist.haendelser) == 1


def test_ny_aarsag_paa_afvist_kandidat_gemmes_med_ny_haendelse():
    profil = lav_profil()
    shortlist = shortlist_med(profil)
    shortlist.afvis_kandidat(profil.konsulent_id, "Mangler z/OS", TIDSPUNKT)

    shortlist.afvis_kandidat(profil.konsulent_id, "Forkert branche", TIDSPUNKT)

    assert shortlist.kandidater[0].afvisnings_aarsag == "Forkert branche"
    assert len(shortlist.haendelser) == 2
