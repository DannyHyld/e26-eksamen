"""Unit-tests af nøgleords-baselinen. Den skal have de samme svagheder som dagens søgning."""

from domain.match.value_objects import OpgaveKravprofil, SkalKrav, SkalKravType
from infrastructure.ml.noegleords_scorer import NoegleordsScorer
from tests.unit.testdata import lav_profil


def kravprofil(*teknologier: str, boer=()) -> OpgaveKravprofil:
    return OpgaveKravprofil(
        oensket_rolle="Udvikler",
        branche="Bank",
        skal_krav=frozenset(SkalKrav(SkalKravType.TEKNOLOGI, t) for t in teknologier),
        boer_krav=frozenset(boer),
    )


def test_profil_med_alle_ord_faar_100():
    score = NoegleordsScorer().score(kravprofil("COBOL"), lav_profil(teknologier=("COBOL",)))

    assert score.score == 100
    assert score.model_version == "noegleord-v1"
    assert "Fandt 'COBOL'" in score.aarsager


def test_store_og_smaa_bogstaver_er_ligegyldige():
    score = NoegleordsScorer().score(kravprofil("cobol"), lav_profil(teknologier=("COBOL",)))

    assert score.score == 100


def test_synonym_giver_ikke_point_ligesom_i_sharepoint():
    # Opgaven siger mainframe, profilen siger COBOL og z/OS. Baselinen ser ikke sammenhængen.
    score = NoegleordsScorer().score(
        kravprofil(boer=["mainframe"]), lav_profil(teknologier=("COBOL", "z/OS"))
    )

    assert "Fandt 'mainframe'" not in score.aarsager
    assert score.score < 100


def test_andelen_af_fundne_ord_giver_scoren():
    # Søgeord: Bank, COBOL, DB2, Udvikler. Profilen har Bank, COBOL og Udvikler: 3 af 4.
    score = NoegleordsScorer().score(kravprofil("COBOL", "DB2"), lav_profil(teknologier=("COBOL",)))

    assert score.score == 75


def test_samme_opgave_giver_samme_aarsager_i_samme_raekkefoelge():
    scorer = NoegleordsScorer()
    profil = lav_profil(teknologier=("COBOL", "DB2"))

    assert scorer.score(kravprofil("COBOL", "DB2"), profil) == scorer.score(
        kravprofil("DB2", "COBOL"), profil
    )


def test_profil_uden_et_eneste_fundet_ord_faar_0_og_ingen_aarsager():
    profil = lav_profil(teknologier=("Java",))
    krav = OpgaveKravprofil(oensket_rolle="Arkitekt", branche="Energi")

    score = NoegleordsScorer().score(krav, profil)

    assert score.score == 0
    assert score.aarsager == ()


def test_boer_krav_med_kun_blanke_tegn_taeller_ikke_som_soegeord():
    # Søgeord: Bank, COBOL, Udvikler. Den blanke streng må ikke trække andelen ned.
    score = NoegleordsScorer().score(
        kravprofil("COBOL", boer=["  "]), lav_profil(teknologier=("COBOL",))
    )

    assert score.score == 100
