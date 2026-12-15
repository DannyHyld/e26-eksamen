"""Use casen med trin 2: årsagen til en ML-liste og et sent svar fra modellen."""

from dataclasses import replace

from application.match import shortlister as use_cases
from domain.match.match_ranker_service import MatchRankerService
from domain.match.shortlist import Shortlist
from domain.match.value_objects import VurderetKandidat
from domain.ports import VurderingFejl
from tests.unit.test_match_use_cases import FastScorer, Opgaver, Profiler, Shortlister
from tests.unit.testdata import TIDSPUNKT, lav_kravprofil, lav_opgave, lav_profil


class FejlendeV3:
    model_version = "falsk/trin2-v3"

    def vurder(self, opgave, kandidater, antal):
        raise VurderingFejl("Tidsgrænsen på 25 sekunder blev nået")


class V3MedSentSvar:
    """Mens modellen arbejder, opretter en anden searcher en liste på samme opgave."""

    model_version = "falsk/trin2-v3"

    def __init__(self, shortlister, opgave) -> None:
        self.shortlister = shortlister
        self.opgave = opgave

    def vurder(self, opgave, kandidater, antal):
        anden = Shortlist.opret(opgave_id=self.opgave.id, tidspunkt=TIDSPUNKT)
        self.shortlister.gem(anden)
        return [VurderetKandidat(kandidater[0].profil.konsulent_id, "God", score=90.0)]


def cobol_opgave():
    return replace(lav_opgave(), kravprofil=lav_kravprofil("COBOL"))


def koer(vurdering, shortlister, opgave, profil):
    return use_cases.koer_match(
        Opgaver(opgave),
        Profiler([profil]),
        shortlister,
        MatchRankerService(FastScorer({profil.konsulent_id: 70})),
        opgave.id,
        TIDSPUNKT,
        vurdering=vurdering,
    )


def test_fejl_i_v3_giver_ml_listen_med_aarsag():
    opgave, profil, shortlister = cobol_opgave(), lav_profil(), Shortlister()

    shortlist, ny, aarsag = koer(FejlendeV3(), shortlister, opgave, profil)

    assert ny
    assert aarsag == "Trin 2 fejlede: Tidsgrænsen på 25 sekunder blev nået"
    kandidat = shortlist.kandidater[0]
    assert kandidat.match_score.model_version == "fast-v1"
    assert kandidat.match_score.trin2_score is None


def test_sent_svar_aendrer_ikke_en_liste_der_er_kommet_til_imens():
    opgave, profil, shortlister = cobol_opgave(), lav_profil(), Shortlister()
    vurdering = V3MedSentSvar(shortlister, opgave)

    shortlist, ny, aarsag = koer(vurdering, shortlister, opgave, profil)

    assert not ny
    assert aarsag == "Der blev oprettet en anden liste, mens trin 2 kørte"
    assert shortlist.kandidater == []
    assert shortlister.antal_gem == 1
