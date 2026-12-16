"""Metoden bag en shortlist: Shortlist udleder den, og use casen sammenholder den med ønsket.

Reglerne lå før i routen i api/match.py. Nu ligger de i domænet og use casen, så de kan
testes uden Flask.
"""

from dataclasses import replace

import pytest

from application.match import shortlister as use_cases
from domain.match.match_ranker_service import MatchRankerService
from domain.match.shortlist import Shortlist
from domain.match.value_objects import MatchScore, VurderetKandidat
from domain.ports import VurderingFejl
from tests.unit.test_match_use_cases import FastScorer, Opgaver, Profiler, Shortlister
from tests.unit.test_v3_use_case import FejlendeV3
from tests.unit.testdata import TIDSPUNKT, lav_kravprofil, lav_opgave, lav_profil


class V2SomVirker:
    model_version = "falsk/trin2-v2"

    def vurder(self, opgave, kandidater, antal):
        return [VurderetKandidat(kandidater[0].profil.konsulent_id, "God")]


class FejlendeV2(V2SomVirker):
    def vurder(self, opgave, kandidater, antal):
        raise VurderingFejl("Ugyldigt svar fra modellen")


class V3SomVirker:
    model_version = "falsk/trin2-v3"

    def vurder(self, opgave, kandidater, antal):
        return [VurderetKandidat(kandidater[0].profil.konsulent_id, "God", score=90.0)]


def liste_med(score: MatchScore) -> Shortlist:
    profil = lav_profil()
    shortlist = Shortlist.opret(opgave_id=lav_opgave().id, tidspunkt=TIDSPUNKT)
    shortlist.tilfoej_kandidat(profil, score, lav_kravprofil("COBOL"))
    return shortlist


def test_tom_shortlist_er_lavet_med_ml():
    assert Shortlist.opret(opgave_id=lav_opgave().id, tidspunkt=TIDSPUNKT).leveret_metode == "ml"


@pytest.mark.parametrize(
    ("score", "metode"),
    [
        (MatchScore(70, "logreg-v2"), "ml"),
        (MatchScore(70, "logreg-v2+model/trin2-v2"), "ml+v2"),
        (MatchScore(70, "logreg-v2+model/trin2-v3", trin2_score=85.0), "ml+v3"),
    ],
)
def test_shortlist_udleder_metoden_af_scoren(score, metode):
    assert liste_med(score).leveret_metode == metode


def test_uden_oenske_bruges_v2_naar_den_er_slaaet_til():
    assert use_cases.vaelg_metode(None, {"ml+v2", "ml+v3"}) == ("ml+v2", "")


def test_uden_oenske_og_uden_v2_bruges_ml():
    assert use_cases.vaelg_metode(None, {"ml+v3"}) == ("ml", "")


def test_ml_kan_altid_vaelges():
    assert use_cases.vaelg_metode("ml", set()) == ("ml", "")


@pytest.mark.parametrize(
    ("metode", "aarsag"),
    [
        ("ml+v2", "V2 er ikke slået til på serveren"),
        ("ml+v3", "V3 er ikke slået til på serveren"),
    ],
)
def test_metode_der_ikke_er_slaaet_til_giver_en_aarsag(metode, aarsag):
    assert use_cases.vaelg_metode(metode, set()) == (metode, aarsag)


@pytest.mark.parametrize("metode", ["v3", "ML", "", 3, ["ml"]])
def test_ukendt_metode_afvises(metode):
    with pytest.raises(ValueError, match="metode skal være en af"):
        use_cases.vaelg_metode(metode, {"ml+v2", "ml+v3"})


def cobol_opgave():
    return replace(lav_opgave(), kravprofil=lav_kravprofil("COBOL"))


def koer(shortlister, metode, vurdering=None, ikke_slaaet_til="", opgave=None):
    opgave = opgave or cobol_opgave()
    profil = lav_profil()
    return use_cases.koer_match_med_metode(
        Opgaver(opgave),
        Profiler([profil]),
        shortlister,
        MatchRankerService(FastScorer({profil.konsulent_id: 70})),
        opgave.id,
        TIDSPUNKT,
        metode_oensket=metode,
        vurdering=vurdering,
        ikke_slaaet_til=ikke_slaaet_til,
    )


def test_v3_der_lykkes_giver_ingen_aarsag():
    udfald = koer(Shortlister(), "ml+v3", V3SomVirker())

    assert (udfald.ny, udfald.metode_oensket, udfald.metode_leveret, udfald.metode_aarsag) == (
        True,
        "ml+v3",
        "ml+v3",
        "",
    )


def test_v3_der_ikke_er_slaaet_til_giver_ml_med_aarsag():
    udfald = koer(Shortlister(), "ml+v3", ikke_slaaet_til="V3 er ikke slået til på serveren")

    assert udfald.metode_leveret == "ml"
    assert udfald.metode_aarsag == "V3 er ikke slået til på serveren"


def test_v3_der_fejler_giver_ml_med_fejlen_som_aarsag():
    udfald = koer(Shortlister(), "ml+v3", FejlendeV3())

    assert udfald.metode_leveret == "ml"
    assert udfald.metode_aarsag == "Trin 2 fejlede: Tidsgrænsen på 25 sekunder blev nået"


def test_aaben_liste_med_anden_metode_returneres_uaendret_med_aarsag():
    shortlister, opgave = Shortlister(), cobol_opgave()
    foerste = koer(shortlister, "ml", opgave=opgave)

    igen = koer(shortlister, "ml+v3", V3SomVirker(), opgave=opgave)

    assert not igen.ny
    assert igen.shortlist is foerste.shortlist
    assert igen.metode_leveret == "ml"
    assert igen.metode_aarsag == "Opgaven har allerede en åben shortlist, som returneres uændret"


def test_aaben_liste_med_samme_metode_giver_ingen_aarsag():
    shortlister, opgave = Shortlister(), cobol_opgave()
    foerste = koer(shortlister, "ml", opgave=opgave)

    igen = koer(shortlister, "ml", opgave=opgave)

    assert not igen.ny
    assert igen.shortlist is foerste.shortlist
    assert igen.metode_aarsag == ""


def test_v2_der_lykkes_giver_ingen_aarsag():
    udfald = koer(Shortlister(), "ml+v2", V2SomVirker())

    assert (udfald.metode_leveret, udfald.metode_aarsag) == ("ml+v2", "")


def test_v2_der_fejler_giver_ml_med_fejlen_som_aarsag():
    udfald = koer(Shortlister(), "ml+v2", FejlendeV2())

    assert udfald.metode_leveret == "ml"
    assert udfald.metode_aarsag == "Trin 2 fejlede: Ugyldigt svar fra modellen"


def test_ikke_slaaet_til_vinder_over_aaben_liste_som_aarsag():
    shortlister, opgave = Shortlister(), cobol_opgave()
    koer(shortlister, "ml", opgave=opgave)

    igen = koer(
        shortlister, "ml+v3", ikke_slaaet_til="V3 er ikke slået til på serveren", opgave=opgave
    )

    assert not igen.ny
    assert igen.metode_aarsag == "V3 er ikke slået til på serveren"


def test_aaben_v3_liste_giver_ingen_aarsag_selv_om_v3_nu_er_slaaet_fra():
    # Listen blev lavet med V3, så den ønskede metode leverede faktisk listen.
    shortlister, opgave = Shortlister(), cobol_opgave()
    koer(shortlister, "ml+v3", V3SomVirker(), opgave=opgave)

    igen = koer(
        shortlister, "ml+v3", ikke_slaaet_til="V3 er ikke slået til på serveren", opgave=opgave
    )

    assert igen.metode_leveret == "ml+v3"
    assert igen.metode_aarsag == ""
