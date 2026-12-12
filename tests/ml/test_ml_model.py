"""Evaluerings- og regressions-tests af ML-modellen mod SharePoint KQL- og nøgleords-baseline."""

import json
from pathlib import Path

import pytest

from infrastructure.ml.ml_scorer import MLMatchScorer
from ml.train_and_evaluate import traen_og_evaluer

RODMAPPE = Path(__file__).resolve().parents[2]
DATA_MAPPE = RODMAPPE / "data" / "synthetic"
GEMT_ARTEFAKT = RODMAPPE / "infrastructure" / "ml" / "model_artifact.json"


@pytest.fixture(scope="module")
def koersel(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    """Kører træning og evaluering én gang pr. testkørsel mod en midlertidig mappe."""
    ud_mappe = tmp_path_factory.mktemp("ml_evaluering")
    artefakt_sti = ud_mappe / "model_artifact.json"
    evaluerings_sti = ud_mappe / "evaluation.json"
    resultat = traen_og_evaluer(
        data_mappe=DATA_MAPPE,
        artefakt_sti=artefakt_sti,
        evaluerings_sti=evaluerings_sti,
    )
    return {
        "resultat": resultat,
        "artefakt_sti": artefakt_sti,
        "evaluerings_sti": evaluerings_sti,
    }


def _udtraek_top5_ids(opslag: dict[str, object]) -> list[str]:
    poster: list[dict[str, object]] = opslag["ml"]  # type: ignore[assignment]
    return [str(post["konsulent_kode"]) for post in poster]


def test_ml_modellen_slaar_sharepoint_baselinen_paa_precision_at_5_og_gemmer_evaluering(koersel):
    resultat = koersel["resultat"]
    artefakt_sti: Path = koersel["artefakt_sti"]
    evaluerings_sti: Path = koersel["evaluerings_sti"]

    assert artefakt_sti.is_file()
    assert evaluerings_sti.is_file()
    gemt_eval = json.loads(evaluerings_sti.read_text(encoding="utf-8"))
    for noegle in (
        "ml",
        "sharepoint_kql",
        "noegleords_scorer",
        "delta_precision_at_5_vs_sharepoint",
        "top5_mainframe_test",
        "model_version",
        "roc_auc",
        "brier_score",
        "roc_auc_kandidatfelt",
        "brier_score_kandidatfelt",
        "kandidatfelt",
    ):
        assert noegle in resultat
        assert noegle in gemt_eval

    scorer = MLMatchScorer(artefakt_sti)
    assert resultat["model_version"] == "logreg-v2"
    assert resultat["profilkilde"] == "cv_filer"
    assert scorer.model_version == "logreg-v2"

    ml_p5 = float(resultat["ml"]["precision_at_5"])
    sp_p5 = float(resultat["sharepoint_kql"]["precision_at_5"])
    noegleord_p5 = float(resultat["noegleords_scorer"]["precision_at_5"])
    delta = float(resultat["delta_precision_at_5_vs_sharepoint"])

    # ML skal slå baselinen, ikke bare være lige så god.
    assert ml_p5 > noegleord_p5
    assert ml_p5 > sp_p5
    assert delta == pytest.approx(ml_p5 - sp_p5, abs=1e-6)
    # Succeskriterium M2: ML-rankeren skal forbedre Precision@5 med mindst +0.25 mod SharePoint.
    assert delta >= 0.25


def test_ml_modellen_har_hoeje_roc_auc_og_betingede_kalibreringstal(koersel):
    resultat = koersel["resultat"]

    roc_auc = float(resultat["roc_auc"])
    brier_score = float(resultat["brier_score"])
    roc_auc_felt = float(resultat["roc_auc_kandidatfelt"])
    brier_felt = float(resultat["brier_score_kandidatfelt"])
    bins = resultat["kandidatfelt"]["kalibrering_bins"]

    assert 0.80 <= roc_auc <= 1.0
    assert 0.0 <= brier_score <= 0.22
    assert 0.70 <= roc_auc_felt <= 1.0
    assert 0.0 <= brier_felt <= 0.25
    assert len(bins) >= 2


def test_de_tre_mainframe_testopgaver_faar_helt_adskilte_top_5(koersel):
    top5 = koersel["resultat"]["top5_mainframe_test"]

    opgave_a = _udtraek_top5_ids(top5["OPG-25"])
    opgave_b = _udtraek_top5_ids(top5["OPG-26"])
    opgave_c = _udtraek_top5_ids(top5["OPG-27"])

    assert len(opgave_a) == 5 and len(set(opgave_a)) == 5
    assert len(opgave_b) == 5 and len(set(opgave_b)) == 5
    assert len(opgave_c) == 5 and len(set(opgave_c)) == 5
    assert set(opgave_a).isdisjoint(opgave_b)
    assert set(opgave_a).isdisjoint(opgave_c)
    assert set(opgave_b).isdisjoint(opgave_c)


def test_gemt_model_artefakt_findes_og_matcher_traeningen_deterministisk(koersel):
    assert GEMT_ARTEFAKT.is_file(), "infrastructure/ml/model_artifact.json mangler"
    nyt_artefakt = json.loads(koersel["artefakt_sti"].read_text(encoding="utf-8"))
    gemt_artefakt = json.loads(GEMT_ARTEFAKT.read_text(encoding="utf-8"))

    assert gemt_artefakt["model_version"] == nyt_artefakt["model_version"]
    assert gemt_artefakt["feature_names"] == nyt_artefakt["feature_names"]
    assert gemt_artefakt["scaler_mean"] == pytest.approx(nyt_artefakt["scaler_mean"], abs=1e-6)
    assert gemt_artefakt["scaler_scale"] == pytest.approx(nyt_artefakt["scaler_scale"], abs=1e-6)
    assert gemt_artefakt["coefficients"] == pytest.approx(nyt_artefakt["coefficients"], abs=1e-6)
    assert gemt_artefakt["intercept"] == pytest.approx(nyt_artefakt["intercept"], abs=1e-6)
