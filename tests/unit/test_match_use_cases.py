"""Unit-tests af use cases i KandidatMatch med repositories i hukommelsen."""

from uuid import uuid4

import pytest

from application.fejl import IkkeFundetFejl, IngenEgnedeKandidaterFejl
from application.match import shortlister as use_cases
from domain.events import MatchRangeringUdfoert, ShortlistOprettet
from domain.fejl import InaktivKandidatFejl
from domain.match.match_ranker_service import MatchRankerService
from domain.match.value_objects import KandidatBeslutning, MatchScore, ShortlistStatus
from tests.unit.testdata import TIDSPUNKT, lav_kravprofil, lav_opgave, lav_profil


class FastScorer:
    """Giver hver konsulent sin faste score, så rækkefølgen kan forudsiges."""

    model_version = "fast-v1"

    def __init__(self, scores: dict) -> None:
        self.scores = scores

    def score(self, kravprofil, profil) -> MatchScore:
        return MatchScore(self.scores[profil.konsulent_id], self.model_version)


class Opgaver:
    def __init__(self, *opgaver) -> None:
        self.opgaver = {o.id: o for o in opgaver}

    def hent(self, opgave_id):
        return self.opgaver.get(opgave_id)

    def gem(self, opgave) -> None:
        self.opgaver[opgave.id] = opgave


class Profiler:
    def __init__(self, profiler, aktive=None) -> None:
        self.profiler = list(profiler)
        self.aktive = {p.konsulent_id for p in self.profiler} if aktive is None else aktive

    def aktive_profiler(self):
        return self.profiler

    def aktive_ids(self, konsulent_ids):
        return konsulent_ids & self.aktive


class Shortlister:
    def __init__(self) -> None:
        self.gemt = {}
        self.antal_gem = 0

    def hent(self, shortlist_id):
        return self.gemt.get(shortlist_id)

    def hent_aaben_for_opgave(self, opgave_id):
        return next(
            (
                s
                for s in self.gemt.values()
                if s.opgave_id == opgave_id and s.status is ShortlistStatus.AABEN
            ),
            None,
        )

    def gem(self, shortlist) -> None:
        self.antal_gem += 1
        self.gemt[shortlist.id] = shortlist


def match(opgave, profiler, scores, shortlister=None):
    shortlister = shortlister or Shortlister()
    ranker = MatchRankerService(FastScorer(scores))
    return (
        use_cases.koer_match(Opgaver(opgave), profiler, shortlister, ranker, opgave.id, TIDSPUNKT),
        shortlister,
    )


def test_opgave_oprettes_og_gemmes():
    opgaver = Opgaver()

    opgave = use_cases.opret_opgave(
        opgaver, "Mainframe-migrering", lav_kravprofil("COBOL"), TIDSPUNKT
    )

    assert opgaver.hent(opgave.id) == opgave


def test_match_giver_de_fem_bedste_i_raekkefoelge_og_registrerer_modellen():
    opgave = lav_opgave()
    profiler = [lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True) for _ in range(7)]
    scores = {p.konsulent_id: 10 * (i + 1) for i, p in enumerate(profiler)}

    (shortlist, ny), _ = match(opgave, Profiler(profiler), scores)

    assert ny
    assert [k.match_score.score for k in shortlist.kandidater] == [70, 60, 50, 40, 30]
    assert isinstance(shortlist.haendelser[0], ShortlistOprettet)
    assert shortlist.haendelser[-1] == MatchRangeringUdfoert(opgave.id, 5, "fast-v1", TIDSPUNKT)


def test_profiler_uden_skal_krav_kommer_ikke_paa_listen():
    opgave = lav_opgave()  # Kræver COBOL og sikkerhedsgodkendelse.
    med = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True)
    uden = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=False)

    (shortlist, _), _ = match(
        opgave, Profiler([med, uden]), {med.konsulent_id: 50, uden.konsulent_id: 99}
    )

    assert [k.konsulent_id for k in shortlist.kandidater] == [med.konsulent_id]


def test_match_to_gange_giver_samme_aabne_shortlist():
    opgave = lav_opgave()
    profil = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True)
    (foerste, _), shortlister = match(opgave, Profiler([profil]), {profil.konsulent_id: 80})

    (anden, ny), _ = match(opgave, Profiler([profil]), {profil.konsulent_id: 80}, shortlister)

    assert not ny
    assert anden.id == foerste.id
    assert shortlister.antal_gem == 1


def test_match_paa_ukendt_opgave_giver_ikke_fundet():
    with pytest.raises(IkkeFundetFejl):
        use_cases.koer_match(
            Opgaver(),
            Profiler([]),
            Shortlister(),
            MatchRankerService(FastScorer({})),
            uuid4(),
            TIDSPUNKT,
        )


def test_godkendelse_slaar_status_op_igen_og_afviser_inaktiv_kandidat():
    opgave = lav_opgave()
    profil = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True)
    (shortlist, _), shortlister = match(opgave, Profiler([profil]), {profil.konsulent_id: 80})

    # Profilen er blevet inaktiv, efter shortlisten blev lavet.
    with pytest.raises(InaktivKandidatFejl):
        use_cases.godkend_shortlist(
            shortlister, Profiler([profil], aktive=set()), shortlist.id, "searcher", TIDSPUNKT
        )


def test_godkendelse_med_aktive_kandidater_gemmes():
    opgave = lav_opgave()
    profil = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True)
    (shortlist, _), shortlister = match(opgave, Profiler([profil]), {profil.konsulent_id: 80})

    godkendt = use_cases.godkend_shortlist(
        shortlister, Profiler([profil]), shortlist.id, "searcher", TIDSPUNKT
    )

    assert godkendt.status is ShortlistStatus.GODKENDT
    assert godkendt.godkendt_af == "searcher"


def test_afvisning_gemmes_med_aarsag():
    opgave = lav_opgave()
    profil = lav_profil(teknologier=("COBOL",), sikkerhedsgodkendt=True)
    (shortlist, _), shortlister = match(opgave, Profiler([profil]), {profil.konsulent_id: 80})

    afvist = use_cases.afvis_kandidat(
        shortlister, shortlist.id, profil.konsulent_id, "Forkert branche", TIDSPUNKT
    )

    assert afvist.kandidater[0].beslutning is KandidatBeslutning.AFVIST


def test_ukendt_shortlist_giver_ikke_fundet():
    with pytest.raises(IkkeFundetFejl):
        use_cases.afvis_kandidat(Shortlister(), uuid4(), uuid4(), "Forkert rolle", TIDSPUNKT)


def test_match_uden_egnede_kandidater_giver_fejl_og_gemmer_ingen_shortlist():
    opgave = lav_opgave()  # Kræver COBOL og sikkerhedsgodkendelse.
    uden = lav_profil(teknologier=("Java",), sikkerhedsgodkendt=True)
    shortlister = Shortlister()

    with pytest.raises(IngenEgnedeKandidaterFejl):
        match(opgave, Profiler([uden]), {uden.konsulent_id: 99}, shortlister)

    assert shortlister.antal_gem == 0
