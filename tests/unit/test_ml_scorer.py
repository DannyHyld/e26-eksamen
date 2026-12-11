"""Unit-tests af feature-ekstraktion, synonymfamilier og MLMatchScorer. Syntetiske data."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from domain.katalog.value_objects import AnonymiseretProfil, KompetenceErfaring
from domain.match.match_ranker_service import MatchRankerService
from domain.match.value_objects import MatchScore, OpgaveKravprofil, SkalKrav, SkalKravType
from domain.ports import MatchScorerPort
from infrastructure.ml.features import (
    FEATURE_NAVN,
    ROLLE_TIL_ARBEJDSFORM,
    SYNONYM_FAMILIER,
    feature_vektor,
    udtraek_features,
)
from infrastructure.ml.ml_scorer import MLMatchScorer


def _profil(
    *,
    rolle: str = "udvikler",
    arbejdsform: str = "kodede",
    branche: str = "bank",
    teknologier: tuple[str, ...] = ("COBOL",),
    rolle_aar: int = 8,
    teknologi_aar: int = 6,
    sprog: tuple[str, ...] = ("da",),
    sikkerhedsgodkendt: bool = False,
) -> AnonymiseretProfil:
    erfaringer = tuple(
        KompetenceErfaring(
            rolle=rolle,
            rolle_aar=rolle_aar,
            teknologi=tek,
            teknologi_aar=teknologi_aar,
            branche=branche,
            arbejdsform=arbejdsform,
        )
        for tek in teknologier
    )
    return AnonymiseretProfil(
        konsulent_id=uuid4(),
        erfaringer=erfaringer,
        sikkerhedsgodkendt=sikkerhedsgodkendt,
        sprog=frozenset(sprog),
    )


def _kravprofil(
    *,
    rolle: str = "udvikler",
    branche: str = "bank",
    skal_teknologier: tuple[str, ...] = (),
    boer_krav: tuple[str, ...] = (),
) -> OpgaveKravprofil:
    return OpgaveKravprofil(
        oensket_rolle=rolle,
        branche=branche,
        skal_krav=frozenset(SkalKrav(SkalKravType.TEKNOLOGI, t) for t in skal_teknologier),
        boer_krav=frozenset(boer_krav),
    )


def _familie_for_term(term: str) -> str | None:
    soegt = term.strip().lower()
    for familie, termer in SYNONYM_FAMILIER.items():
        normaliserede = {t.strip().lower() for t in termer}
        if soegt == familie.strip().lower() or soegt in normaliserede:
            return familie.strip().lower()
    return None


def _skriv_artefakt(
    sti: Path,
    scaler: StandardScaler,
    model: LogisticRegression,
    *,
    model_version: str = "logreg-v1",
) -> Path:
    artefakt = {
        "model_version": model_version,
        "feature_names": list(FEATURE_NAVN),
        "scaler_mean": [float(v) for v in scaler.mean_],
        "scaler_scale": [float(v) for v in scaler.scale_],
        "coefficients": [float(v) for v in model.coef_[0]],
        "intercept": float(model.intercept_[0]),
    }
    sti.write_text(json.dumps(artefakt, indent=2), encoding="utf-8")
    return sti


def _traen_test_scorer(
    tmp_path: Path,
) -> tuple[MLMatchScorer, StandardScaler, LogisticRegression]:
    """Træner en lille, deterministisk logistisk regression på syntetiske par i tmp_path."""
    udvikler_krav = _kravprofil(
        rolle="udvikler",
        branche="bank",
        skal_teknologier=("COBOL",),
        boer_krav=("z/OS", "DB2"),
    )
    projektleder_krav = _kravprofil(
        rolle="projektleder",
        branche="bank",
        boer_krav=("COBOL", "z/OS", "DB2"),
    )
    cloud_krav = _kravprofil(
        rolle="cloud_engineer",
        branche="offentlig",
        skal_teknologier=("Azure",),
        boer_krav=("Kubernetes", "Terraform"),
    )
    arkitekt_krav = _kravprofil(
        rolle="arkitekt",
        branche="energi",
        boer_krav=("Azure", "Kubernetes"),
    )

    eksempler = [
        (
            udvikler_krav,
            _profil(rolle="udvikler", arbejdsform="kodede", teknologier=("COBOL", "z/OS", "DB2")),
            1,
        ),
        (
            udvikler_krav,
            _profil(
                rolle="udvikler",
                arbejdsform="kodede",
                branche="offentlig",
                teknologier=("COBOL", "z/OS"),
                rolle_aar=10,
                teknologi_aar=8,
            ),
            1,
        ),
        (
            projektleder_krav,
            _profil(
                rolle="projektleder",
                arbejdsform="ledte",
                teknologier=("COBOL", "z/OS", "DB2"),
            ),
            1,
        ),
        (
            projektleder_krav,
            _profil(
                rolle="projektleder",
                arbejdsform="ledte",
                branche="energi",
                teknologier=("COBOL", "CICS"),
                rolle_aar=9,
                teknologi_aar=5,
            ),
            1,
        ),
        (
            cloud_krav,
            _profil(
                rolle="cloud_engineer",
                arbejdsform="kodede",
                branche="offentlig",
                teknologier=("Azure", "Kubernetes", "Terraform"),
                sikkerhedsgodkendt=True,
            ),
            1,
        ),
        (
            arkitekt_krav,
            _profil(
                rolle="arkitekt",
                arbejdsform="designede",
                branche="energi",
                teknologier=("Azure", "Kubernetes", "Docker"),
            ),
            1,
        ),
        (
            udvikler_krav,
            _profil(
                rolle="projektleder",
                arbejdsform="ledte",
                teknologier=("COBOL", "z/OS", "DB2"),
            ),
            0,
        ),
        (
            udvikler_krav,
            _profil(
                rolle="arkitekt",
                arbejdsform="designede",
                branche="pharma",
                teknologier=("COBOL",),
                rolle_aar=2,
                teknologi_aar=1,
            ),
            0,
        ),
        (
            projektleder_krav,
            _profil(rolle="udvikler", arbejdsform="kodede", teknologier=("COBOL", "z/OS", "DB2")),
            0,
        ),
        (
            projektleder_krav,
            _profil(
                rolle="cloud_engineer",
                arbejdsform="kodede",
                branche="pharma",
                teknologier=("AWS", "Docker"),
            ),
            0,
        ),
        (
            cloud_krav,
            _profil(
                rolle="projektleder",
                arbejdsform="ledte",
                branche="detail",
                teknologier=("Azure",),
                rolle_aar=2,
                teknologi_aar=1,
            ),
            0,
        ),
        (
            arkitekt_krav,
            _profil(
                rolle="udvikler",
                arbejdsform="kodede",
                branche="bank",
                teknologier=("SAP Basis",),
                rolle_aar=1,
                teknologi_aar=1,
            ),
            0,
        ),
    ]

    x_data = [feature_vektor(krav, profil) for krav, profil, _ in eksempler]
    y_data = [label for _, _, label in eksempler]
    scaler = StandardScaler()
    x_skaleret = scaler.fit_transform(x_data)
    model = LogisticRegression(random_state=42, max_iter=1000)
    model.fit(x_skaleret, y_data)
    artefakt_sti = _skriv_artefakt(tmp_path / "test_model.json", scaler, model)
    return MLMatchScorer(artefakt_sti), scaler, model


def test_feature_ekstraktion_skaelner_ikke_mellem_store_og_smaa_bogstaver():
    krav_stor = _kravprofil(
        rolle="Udvikler",
        branche="Bank",
        skal_teknologier=("COBOL",),
        boer_krav=("DB2", "z/OS"),
    )
    krav_lille = _kravprofil(
        rolle="udvikler",
        branche="bank",
        skal_teknologier=("cobol",),
        boer_krav=("db2", "z/os"),
    )
    profil_stor = _profil(
        rolle="Udvikler",
        arbejdsform="Kodede",
        branche="Bank",
        teknologier=("COBOL", "DB2"),
    )
    profil_lille = _profil(
        rolle="udvikler",
        arbejdsform="kodede",
        branche="bank",
        teknologier=("cobol", "db2"),
    )

    features_stor = udtraek_features(krav_stor, profil_stor)
    features_lille = udtraek_features(krav_lille, profil_lille)

    assert tuple(features_stor.keys()) == tuple(FEATURE_NAVN)
    assert features_stor == features_lille
    assert udtraek_features(krav_stor, profil_lille) == udtraek_features(krav_lille, profil_stor)
    assert feature_vektor(krav_stor, profil_stor) == feature_vektor(krav_lille, profil_lille)
    assert len(feature_vektor(krav_stor, profil_stor)) == len(FEATURE_NAVN)


def test_cobol_og_zos_rammer_mainframe_familien():
    assert _familie_for_term("COBOL") == "mainframe"
    assert _familie_for_term("z/OS") == "mainframe"

    krav = _kravprofil(boer_krav=("mainframe", "CICS"))
    mainframe_profil = _profil(teknologier=("COBOL", "z/OS"))
    anden_profil = _profil(teknologier=("SAP Basis",))

    f_mainframe = udtraek_features(krav, mainframe_profil)
    f_anden = udtraek_features(krav, anden_profil)

    assert f_mainframe["synonym_familie_overlap"] > 0.0
    assert f_anden["synonym_familie_overlap"] == 0.0
    assert sum(f_mainframe.values()) > sum(f_anden.values())


def test_kubernetes_rammer_cloud_familien():
    assert _familie_for_term("Kubernetes") == "cloud"

    krav = _kravprofil(rolle="cloud-engineer", boer_krav=("cloud", "Azure"))
    cloud_profil = _profil(rolle="cloud_engineer", teknologier=("Kubernetes",))
    anden_profil = _profil(rolle="cloud_engineer", teknologier=("COBOL",))

    f_cloud = udtraek_features(krav, cloud_profil)
    f_anden = udtraek_features(krav, anden_profil)

    assert f_cloud["synonym_familie_overlap"] > 0.0
    assert f_anden["synonym_familie_overlap"] == 0.0
    assert f_cloud["rolle_match"] == 1.0
    assert sum(f_cloud.values()) > sum(f_anden.values())


def test_mainframe_udvikler_og_projektleder_adskilles_paa_rolle_og_arbejdsform(tmp_path):
    assert ROLLE_TIL_ARBEJDSFORM["udvikler"].lower() == "kodede"
    assert ROLLE_TIL_ARBEJDSFORM["projektleder"].lower() == "ledte"

    scorer, _, _ = _traen_test_scorer(tmp_path)
    udvikler = _profil(
        rolle="udvikler",
        arbejdsform="kodede",
        branche="bank",
        teknologier=("COBOL", "z/OS", "DB2"),
    )
    projektleder = _profil(
        rolle="projektleder",
        arbejdsform="ledte",
        branche="bank",
        teknologier=("COBOL", "z/OS", "DB2"),
    )
    udvikler_opgave = _kravprofil(
        rolle="udvikler",
        branche="bank",
        boer_krav=("COBOL", "z/OS", "DB2"),
    )
    projektleder_opgave = _kravprofil(
        rolle="projektleder",
        branche="bank",
        boer_krav=("COBOL", "z/OS", "DB2"),
    )

    udvikler_paa_udv = scorer.score(udvikler_opgave, udvikler).score
    projektleder_paa_udv = scorer.score(udvikler_opgave, projektleder).score
    projektleder_paa_pl = scorer.score(projektleder_opgave, projektleder).score
    udvikler_paa_pl = scorer.score(projektleder_opgave, udvikler).score

    assert udvikler_paa_udv > projektleder_paa_udv + 20.0
    assert projektleder_paa_pl > udvikler_paa_pl + 20.0


def test_ml_scorer_overholder_match_scorer_port_og_giver_danske_aarsager(tmp_path):
    scorer, _, _ = _traen_test_scorer(tmp_path)
    port: MatchScorerPort = scorer
    krav = _kravprofil(skal_teknologier=("COBOL",), boer_krav=("z/OS", "DB2"))
    profil = _profil(teknologier=("COBOL", "z/OS", "DB2"))

    match_score = port.score(krav, profil)
    rangering = MatchRankerService(port).ranger(krav, [profil])

    assert isinstance(match_score, MatchScore)
    assert port.model_version == "logreg-v1"
    assert match_score.model_version == "logreg-v1"
    assert 0.0 <= match_score.score <= 100.0
    assert len(match_score.aarsager) > 0
    assert all(isinstance(a, str) and a.strip() for a in match_score.aarsager)
    assert len(rangering) == 1
    assert rangering[0].match_score == match_score


def test_ml_scorer_matcher_scikit_learn_sandsynlighed_eksakt(tmp_path):
    scorer, scaler, model = _traen_test_scorer(tmp_path)
    testpar = [
        (
            _kravprofil(rolle="udvikler", branche="bank", skal_teknologier=("COBOL",)),
            _profil(rolle="udvikler", arbejdsform="kodede", teknologier=("COBOL", "z/OS")),
        ),
        (
            _kravprofil(rolle="udvikler", branche="bank", boer_krav=("COBOL", "DB2")),
            _profil(rolle="projektleder", arbejdsform="ledte", teknologier=("COBOL", "DB2")),
        ),
        (
            _kravprofil(rolle="arkitekt", branche="energi", boer_krav=("Azure", "Kubernetes")),
            _profil(
                rolle="arkitekt",
                arbejdsform="designede",
                branche="offentlig",
                teknologier=("Kubernetes",),
            ),
        ),
    ]

    for krav, profil in testpar:
        vektor = feature_vektor(krav, profil)
        forventet_p = float(model.predict_proba(scaler.transform([vektor]))[0, 1])
        assert scorer.sandsynlighed(krav, profil) == pytest.approx(forventet_p, abs=1e-9)
        assert scorer.score(krav, profil).score == pytest.approx(round(100.0 * forventet_p, 2))


def test_ugyldigt_artefakt_med_nul_i_scaler_scale_kaster_value_error(tmp_path):
    artefakt = {
        "model_version": "logreg-v1",
        "feature_names": list(FEATURE_NAVN),
        "scaler_mean": [0.0] * len(FEATURE_NAVN),
        "scaler_scale": [0.0] + [1.0] * (len(FEATURE_NAVN) - 1),
        "coefficients": [0.1] * len(FEATURE_NAVN),
        "intercept": 0.0,
    }
    sti = tmp_path / "ugyldig_scale.json"
    sti.write_text(json.dumps(artefakt), encoding="utf-8")

    with pytest.raises(ValueError):
        MLMatchScorer(sti)


def test_ugyldigt_artefakt_med_forkerte_feature_navne_kaster_value_error(tmp_path):
    artefakt = {
        "model_version": "logreg-v1",
        "feature_names": ["ukendt_feature"],
        "scaler_mean": [0.0],
        "scaler_scale": [1.0],
        "coefficients": [0.1],
        "intercept": 0.0,
    }
    sti = tmp_path / "forkerte_features.json"
    sti.write_text(json.dumps(artefakt), encoding="utf-8")

    with pytest.raises(ValueError):
        MLMatchScorer(sti)


def test_forklar_match_giver_retvisende_mangel_for_java_udvikler_paa_cobol_opgave(tmp_path):
    scorer, _, _ = _traen_test_scorer(tmp_path)
    krav = _kravprofil(rolle="udvikler", branche="bank", boer_krav=("COBOL", "z/OS"))
    java_udvikler = _profil(
        rolle="udvikler",
        arbejdsform="kodede",
        branche="bank",
        teknologier=("Java",),
    )

    resultat = scorer.score(krav, java_udvikler)

    assert len(resultat.aarsager) >= 2
    assert "Mangler dokumenteret erfaring i rollen udvikler" not in resultat.aarsager
    assert any("opgavens teknologier" in a for a in resultat.aarsager)


def test_forklar_match_viser_mangel_ved_delvist_match_uden_branche(tmp_path):
    scorer, _, _ = _traen_test_scorer(tmp_path)
    krav = _kravprofil(rolle="udvikler", branche="bank", boer_krav=("COBOL", "z/OS", "DB2"))
    svag_kandidat = _profil(
        rolle="cloud_engineer",
        arbejdsform="kodede",
        branche="detail",
        teknologier=("COBOL",),
        rolle_aar=2,
        teknologi_aar=1,
    )

    resultat = scorer.score(krav, svag_kandidat)

    assert any("mangler" in a.lower() or "ingen" in a.lower() for a in resultat.aarsager)


@pytest.mark.parametrize(
    "overskrivning",
    [
        {"model_version": "   "},
        {"scaler_scale": [-1.0] + [1.0] * (len(FEATURE_NAVN) - 1)},
        {"intercept": True},
        {"coefficients": None},
        {"coefficients": [0.1]},
        {"coefficients": [float("nan")] * len(FEATURE_NAVN)},
    ],
    ids=["tom version", "negativ scale", "bool intercept", "mangler", "forkert laengde", "NaN"],
)
def test_korrupt_artefakt_afvises_ved_opstart(tmp_path, overskrivning):
    artefakt = {
        "model_version": "logreg-v1",
        "feature_names": list(FEATURE_NAVN),
        "scaler_mean": [0.0] * len(FEATURE_NAVN),
        "scaler_scale": [1.0] * len(FEATURE_NAVN),
        "coefficients": [0.1] * len(FEATURE_NAVN),
        "intercept": 0.0,
    }
    artefakt.update(overskrivning)
    sti = tmp_path / "korrupt.json"
    sti.write_text(json.dumps(artefakt), encoding="utf-8")

    with pytest.raises(ValueError):
        MLMatchScorer(sti)


def test_manglende_artefakt_giver_tydelig_fejl_ved_opstart(tmp_path):
    with pytest.raises(ValueError, match="kunne ikke læses"):
        MLMatchScorer(tmp_path / "findes_ikke.json")


def test_ekstreme_featurevaerdier_giver_en_sandsynlighed_mellem_0_og_1(tmp_path):
    artefakt = {
        "model_version": "ekstrem-v1",
        "feature_names": list(FEATURE_NAVN),
        "scaler_mean": [0.0] * len(FEATURE_NAVN),
        "scaler_scale": [1e-9] * len(FEATURE_NAVN),
        "coefficients": [1e6] * len(FEATURE_NAVN),
        "intercept": 0.0,
    }
    sti = tmp_path / "ekstrem.json"
    sti.write_text(json.dumps(artefakt), encoding="utf-8")
    scorer = MLMatchScorer(sti)
    krav = _kravprofil(rolle="udvikler", branche="bank", boer_krav=("COBOL",))
    profil = _profil(rolle="udvikler", arbejdsform="kodede", branche="bank", teknologier=("COBOL",))

    assert 0.0 <= scorer.sandsynlighed(krav, profil) <= 1.0
