"""Unit-tests af value objects. Ingen database og ingen HTTP. Alle data er syntetiske."""

import hashlib
from dataclasses import FrozenInstanceError
from pathlib import Path
from uuid import uuid4

import pytest

from domain.katalog.value_objects import AnonymiseretProfil, CVHash, KompetenceErfaring
from domain.match.value_objects import MatchScore, OpgaveKravprofil, SkalKrav, SkalKravType


def lav_profil(teknologier=("COBOL",), sprog=("dansk",), sikkerhedsgodkendt=False):
    erfaringer = tuple(
        KompetenceErfaring(
            rolle="Udvikler",
            rolle_aar=6,
            teknologi=teknologi,
            teknologi_aar=4,
            branche="Bank",
            arbejdsform="kodede",
        )
        for teknologi in teknologier
    )
    return AnonymiseretProfil(
        konsulent_id=uuid4(),
        erfaringer=erfaringer,
        sikkerhedsgodkendt=sikkerhedsgodkendt,
        sprog=frozenset(sprog),
    )


# MatchScore


@pytest.mark.parametrize("score", [0, 55.5, 100])
def test_matchscore_mellem_0_og_100_accepteres(score):
    assert MatchScore(score=score, model_version="v1").score == score


@pytest.mark.parametrize("score", [-1, 100.1, 120])
def test_matchscore_uden_for_0_til_100_afvises(score):
    with pytest.raises(ValueError):
        MatchScore(score=score, model_version="v1")


def test_matchscore_uden_modelversion_afvises():
    with pytest.raises(ValueError):
        MatchScore(score=50, model_version=" ")


@pytest.mark.parametrize("trin2_score", [None, 0, 85.0, 100])
def test_trin2_score_mellem_0_og_100_eller_ingen_accepteres(trin2_score):
    score = MatchScore(score=50, model_version="v1", trin2_score=trin2_score)
    assert score.trin2_score == trin2_score


@pytest.mark.parametrize("trin2_score", [-0.1, 100.1, 120])
def test_trin2_score_uden_for_0_til_100_afvises(trin2_score):
    with pytest.raises(ValueError):
        MatchScore(score=50, model_version="v1", trin2_score=trin2_score)


# Value objects generelt


def test_value_object_kan_ikke_aendres():
    score = MatchScore(score=50, model_version="v1")

    with pytest.raises(FrozenInstanceError):
        score.score = 99


def test_to_erfaringer_med_samme_vaerdier_er_ens():
    a = KompetenceErfaring("Projektleder", 6, "z/OS", 3, "Offentlig", "ledte")
    b = KompetenceErfaring("Projektleder", 6, "z/OS", 3, "Offentlig", "ledte")

    assert a == b


def test_erfaring_med_negative_aar_afvises():
    with pytest.raises(ValueError):
        KompetenceErfaring("Udvikler", -1, "Python", 2, "Bank", "kodede")


# SkalKrav og OpgaveKravprofil


def test_skal_krav_om_teknologi_opfyldes_uanset_store_og_smaa_bogstaver():
    krav = SkalKrav(SkalKravType.TEKNOLOGI, "cobol")

    assert krav.opfyldes_af(lav_profil(teknologier=("COBOL",)))


def test_skal_krav_om_teknologi_opfyldes_ikke_af_synonym():
    krav = SkalKrav(SkalKravType.TEKNOLOGI, "mainframe")

    assert not krav.opfyldes_af(lav_profil(teknologier=("COBOL", "z/OS")))


def test_skal_krav_om_sprog_opfyldes_kun_af_profil_med_sproget():
    krav = SkalKrav(SkalKravType.SPROG, "engelsk")

    assert krav.opfyldes_af(lav_profil(sprog=("dansk", "engelsk")))
    assert not krav.opfyldes_af(lav_profil(sprog=("dansk",)))


def test_skal_krav_om_sikkerhedsgodkendelse_afviser_profil_uden_godkendelse():
    krav = SkalKrav(SkalKravType.SIKKERHEDSGODKENDELSE)

    assert krav.opfyldes_af(lav_profil(sikkerhedsgodkendt=True))
    assert not krav.opfyldes_af(lav_profil(sikkerhedsgodkendt=False))


def test_skal_krav_om_teknologi_uden_vaerdi_afvises():
    with pytest.raises(ValueError):
        SkalKrav(SkalKravType.TEKNOLOGI, "")


def test_kravprofil_opfyldes_kun_naar_alle_skal_krav_er_opfyldt():
    kravprofil = OpgaveKravprofil(
        oensket_rolle="Udvikler",
        branche="Bank",
        skal_krav=frozenset(
            {SkalKrav(SkalKravType.TEKNOLOGI, "COBOL"), SkalKrav(SkalKravType.SPROG, "dansk")}
        ),
    )

    assert kravprofil.opfyldes_af(lav_profil(teknologier=("COBOL",), sprog=("dansk",)))
    assert not kravprofil.opfyldes_af(lav_profil(teknologier=("Java",), sprog=("dansk",)))


def test_kravprofil_uden_rolle_afvises():
    with pytest.raises(ValueError):
        OpgaveKravprofil(oensket_rolle="", branche="Bank")


# CVHash (I2)

SYNTETISK_HASH = hashlib.sha256(b"syntetisk cv til test").hexdigest()


def test_cvhash_med_64_smaa_hex_tegn_accepteres():
    assert CVHash(SYNTETISK_HASH).vaerdi == SYNTETISK_HASH


def test_samme_cv_giver_samme_cvhash():
    assert CVHash(SYNTETISK_HASH) == CVHash(hashlib.sha256(b"syntetisk cv til test").hexdigest())


@pytest.mark.parametrize(
    "vaerdi",
    [
        "",
        SYNTETISK_HASH[:63],
        SYNTETISK_HASH + "0",
        SYNTETISK_HASH.upper(),
        "g" * 64,
    ],
    ids=["tom", "63 tegn", "65 tegn", "store bogstaver", "ikke hex"],
)
def test_cvhash_der_ikke_er_sha256_afvises(vaerdi):
    with pytest.raises(ValueError):
        CVHash(vaerdi)


# Arkitekturregel: domænet må ikke kende Flask eller databasen


def test_domaenet_kender_ikke_flask_eller_databasen():
    domain_mappe = Path(__file__).resolve().parents[2] / "domain"
    forbudte = ("flask", "pymysql")

    for fil in domain_mappe.rglob("*.py"):
        for linje in fil.read_text(encoding="utf-8").splitlines():
            linje = linje.strip().lower()
            if linje.startswith(("import ", "from ")):
                assert not any(ord_ in linje for ord_ in forbudte), f"{fil.name}: {linje}"
