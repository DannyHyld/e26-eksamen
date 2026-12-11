"""Unit-tests af MatchRankerService med en stub i stedet for ML-modellen."""

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.match_ranker_service import MatchRankerService
from domain.match.value_objects import MatchScore, OpgaveKravprofil
from tests.unit.testdata import lav_kravprofil, lav_profil


class StubScorer:
    """Giver en fast score pr. konsulent og husker, hvem der blev scoret."""

    model_version = "stub-v1"

    def __init__(self, scores: dict) -> None:
        self.scores = scores
        self.scorede: list = []

    def score(self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> MatchScore:
        self.scorede.append(profil.konsulent_id)
        return MatchScore(score=self.scores[profil.konsulent_id], model_version="stub-v1")


def test_kandidaterne_rangeres_med_hoejeste_score_foerst():
    lav, hoej, middel = lav_profil(), lav_profil(), lav_profil()
    scorer = StubScorer({lav.konsulent_id: 20, hoej.konsulent_id: 90, middel.konsulent_id: 55})

    resultater = MatchRankerService(scorer).ranger(lav_kravprofil("COBOL"), [lav, hoej, middel])

    assert [r.profil for r in resultater] == [hoej, middel, lav]
    assert [r.match_score.score for r in resultater] == [90, 55, 20]


def test_profil_uden_skal_krav_frasorteres_foer_modellen_kaldes():
    med_krav = lav_profil(teknologier=("COBOL",))
    uden_krav = lav_profil(teknologier=("Java",))
    scorer = StubScorer({med_krav.konsulent_id: 40, uden_krav.konsulent_id: 99})

    resultater = MatchRankerService(scorer).ranger(lav_kravprofil("COBOL"), [med_krav, uden_krav])

    assert [r.profil for r in resultater] == [med_krav]
    assert scorer.scorede == [med_krav.konsulent_id]


def test_kandidater_med_samme_score_beholder_raekkefoelgen():
    foerste, anden = lav_profil(), lav_profil()
    scorer = StubScorer({foerste.konsulent_id: 70, anden.konsulent_id: 70})

    resultater = MatchRankerService(scorer).ranger(lav_kravprofil(), [foerste, anden])

    assert [r.profil for r in resultater] == [foerste, anden]


def test_ingen_profiler_giver_en_tom_liste():
    resultater = MatchRankerService(StubScorer({})).ranger(lav_kravprofil("COBOL"), [])

    assert resultater == []


def test_servicen_oplyser_modellens_version():
    assert MatchRankerService(StubScorer({})).model_version == "stub-v1"
