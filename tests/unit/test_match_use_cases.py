"""Unit-tests af use cases i KandidatMatch med repositories i hukommelsen."""

from uuid import uuid4

import pytest

from application.fejl import IkkeFundetFejl, IngenEgnedeKandidaterFejl
from application.match import shortlister as use_cases
from domain.events import MatchRangeringUdfoert, ShortlistOprettet
from domain.fejl import InaktivKandidatFejl
from domain.match.match_ranker_service import SPOERGSMAAL_PRAEFIKS, MatchRankerService
from domain.match.value_objects import (
    KandidatBeslutning,
    MatchResultat,
    MatchScore,
    ShortlistStatus,
    VurderetKandidat,
)
from domain.ports import VurderingFejl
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
        use_cases.koer_match(Opgaver(opgave), profiler, shortlister, ranker, opgave.id, TIDSPUNKT)[
            :2
        ],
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


# Trin 2


class FastVurdering:
    """Stub af trin 2: vælger de ID'er, testen beder om, eller fejler."""

    model_version = "falsk-llm"

    def __init__(self, valg=(), fejler=False) -> None:
        self.valg = list(valg)
        self.fejler = fejler
        self.modtaget = []

    def vurder(self, kravprofil, kandidater, antal):
        self.modtaget = list(kandidater)
        if self.fejler:
            raise VurderingFejl("LLM'en svarede ikke")
        return [VurderetKandidat(kid, f"Begrundelse {nr}") for nr, kid in enumerate(self.valg)]


def match_med_trin_2(antal_profiler: int, vurdering):
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(antal_profiler)]
    scores = {p.konsulent_id: 90 - nr for nr, p in enumerate(profiler)}
    opgave = lav_opgave()
    shortlist, _, _ = use_cases.koer_match(
        Opgaver(opgave),
        Profiler(profiler),
        Shortlister(),
        MatchRankerService(FastScorer(scores)),
        opgave.id,
        TIDSPUNKT,
        vurdering=vurdering,
    )
    return [p.konsulent_id for p in profiler], shortlist


def test_trin_2_faar_ml_modellens_top_30():
    vurdering = FastVurdering()

    ids, _ = match_med_trin_2(40, vurdering)

    assert [r.profil.konsulent_id for r in vurdering.modtaget] == ids[:30]


def test_trin_2_s_valg_og_begrundelse_kommer_paa_shortlisten():
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(10)]
    vurdering = FastVurdering(valg=[profiler[7].konsulent_id, profiler[2].konsulent_id])
    opgave = lav_opgave()

    shortlist, _, _ = use_cases.koer_match(
        Opgaver(opgave),
        Profiler(profiler),
        Shortlister(),
        MatchRankerService(FastScorer({p.konsulent_id: 50 for p in profiler})),
        opgave.id,
        TIDSPUNKT,
        vurdering=vurdering,
    )

    assert [k.konsulent_id for k in shortlist.kandidater] == [
        profiler[7].konsulent_id,
        profiler[2].konsulent_id,
    ]
    foerste = shortlist.kandidater[0].match_score
    assert foerste.aarsager[0] == "Begrundelse 0"
    assert foerste.model_version == "fast-v1+falsk-llm"


def test_trin_2_kan_ikke_vaelge_en_kandidat_uden_for_forudvalget():
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(40)]
    scores = {p.konsulent_id: 90 - nr for nr, p in enumerate(profiler)}
    # Nummer 35 er uden for top 30, og det tilfældige ID findes slet ikke.
    vurdering = FastVurdering(valg=[uuid4(), profiler[35].konsulent_id, profiler[1].konsulent_id])
    opgave = lav_opgave()

    shortlist, _, _ = use_cases.koer_match(
        Opgaver(opgave),
        Profiler(profiler),
        Shortlister(),
        MatchRankerService(FastScorer(scores)),
        opgave.id,
        TIDSPUNKT,
        vurdering=vurdering,
    )

    assert [k.konsulent_id for k in shortlist.kandidater] == [profiler[1].konsulent_id]


@pytest.mark.parametrize(
    "vurdering", [FastVurdering(fejler=True), FastVurdering(valg=[])], ids=["fejl", "tomt valg"]
)
def test_uden_brugbart_svar_fra_trin_2_bruges_ml_raekkefoelgen(vurdering):
    ids, shortlist = match_med_trin_2(8, vurdering)

    assert [k.konsulent_id for k in shortlist.kandidater] == ids[:5]
    assert shortlist.kandidater[0].match_score.model_version == "fast-v1"


def koer_med(profiler, vurdering, scores=None):
    opgave = lav_opgave()
    scores = scores or {p.konsulent_id: 90 - nr for nr, p in enumerate(profiler)}
    shortlist, _, _ = use_cases.koer_match(
        Opgaver(opgave),
        Profiler(profiler),
        Shortlister(),
        MatchRankerService(FastScorer(scores)),
        opgave.id,
        TIDSPUNKT,
        vurdering=vurdering,
    )
    return shortlist


def test_trin_2_kan_ikke_vaelge_den_samme_kandidat_to_gange():
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(6)]
    kid = profiler[2].konsulent_id

    shortlist = koer_med(profiler, FastVurdering(valg=[kid, kid, profiler[4].konsulent_id]))

    assert [k.konsulent_id for k in shortlist.kandidater] == [kid, profiler[4].konsulent_id]


def test_trin_2_giver_hoejst_fem_selv_om_llm_en_vaelger_flere():
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(10)]
    valg = [p.konsulent_id for p in reversed(profiler)]

    shortlist = koer_med(profiler, FastVurdering(valg=valg))

    assert [k.konsulent_id for k in shortlist.kandidater] == valg[:5]


@pytest.mark.parametrize(
    ("vurdering", "version"),
    [
        (FastVurdering(), "fast-v1+falsk-llm"),
        (FastVurdering(fejler=True), "fast-v1"),
    ],
    ids=["med trin 2", "reserve"],
)
def test_haendelsen_faar_den_version_der_lavede_shortlisten(vurdering, version):
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(6)]
    if not vurdering.fejler:
        vurdering.valg = [profiler[3].konsulent_id]

    shortlist = koer_med(profiler, vurdering)

    assert shortlist.haendelser[-1].model_version == version


def test_et_langt_modelnavn_bliver_ikke_skaaret_af():
    profiler = [lav_profil(sikkerhedsgodkendt=True) for _ in range(3)]
    vurdering = FastVurdering(valg=[profiler[0].konsulent_id])
    vurdering.model_version = "claude-sonnet-5-5-20261201"

    shortlist = koer_med(profiler, vurdering)

    assert shortlist.kandidater[0].match_score.model_version == "fast-v1+claude-sonnet-5-5-20261201"


def aarsager_efter_trin_2(begrundelse: str, spoergsmaal: str = "") -> tuple[str, ...]:
    profil = lav_profil()
    forudvalg = [MatchResultat(profil, MatchScore(70, "fast-v1", ("ML-årsag",)))]
    vurderet = VurderetKandidat(profil.konsulent_id, begrundelse, spoergsmaal)

    valgte = MatchRankerService.anvend_vurdering(forudvalg, [vurderet], 5, "falsk-llm")

    return valgte[0].match_score.aarsager


def test_spoergsmaalet_bliver_anden_aarsag_med_praefiks_og_hoejst_150_tegn():
    assert aarsager_efter_trin_2("Har kodet COBOL.", "x" * 300) == (
        "Har kodet COBOL.",
        SPOERGSMAAL_PRAEFIKS + "x" * 150,
        "ML-årsag",
    )


def test_begrundelsen_er_hoejst_200_tegn():
    assert aarsager_efter_trin_2("y" * 300) == ("y" * 200, "ML-årsag")


@pytest.mark.parametrize(
    ("begrundelse", "spoergsmaal", "forventet"),
    [
        ("God.", "", ("God.", "ML-årsag")),
        ("God.", "   ", ("God.", "ML-årsag")),
        ("", "Hvor meget CICS?", (SPOERGSMAAL_PRAEFIKS + "Hvor meget CICS?", "ML-årsag")),
        ("  ", "", ("ML-årsag",)),
    ],
    ids=["intet spørgsmål", "spørgsmål med kun mellemrum", "tom begrundelse", "begge tomme"],
)
def test_tomme_felter_fra_trin_2_giver_ingen_tom_aarsag(begrundelse, spoergsmaal, forventet):
    assert aarsager_efter_trin_2(begrundelse, spoergsmaal) == forventet
