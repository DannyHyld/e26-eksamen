"""Træning og evaluering af ML-modellen til kandidatrangering (M2).

Træner en L2-regulariseret logistisk regression udelukkende på de 24 train-opgaver og
evaluerer på de 6 usete test-opgaver (OPG-25 til OPG-30) mod to fair baselines:
SharePoint KQL-søgning i CV-teksten og den eksisterende NoegleordsScorer.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from domain.katalog.value_objects import AnonymiseretProfil, KompetenceErfaring
from domain.match.value_objects import OpgaveKravprofil, SkalKrav, SkalKravType
from infrastructure.acl.cv_acl import ensret_teknologi
from infrastructure.acl.cv_udtraek import udtraek_cv
from infrastructure.acl.rensning import rens_personoplysninger
from infrastructure.ml.features import FEATURE_NAVN, feature_vektor
from infrastructure.ml.noegleords_scorer import NoegleordsScorer

# v2: profilerne bygges ud fra CV-teksten gennem rensning og udtræk, som i CV-Indtag.
MODEL_VERSION = "logreg-v2"
# Fast dato for udtrækket, så "siden 2019" giver det samme antal år ved hver træning.
UDTRAEK_DATO = date(2026, 12, 11)
SEED = 42
TOP_K = 5
FREMHAEVEDE_OPGAVER = ("OPG-25", "OPG-26", "OPG-27")

REPO_ROD = Path(__file__).resolve().parent.parent
STANDARD_DATA_MAPPE = REPO_ROD / "data" / "synthetic"
STANDARD_ARTEFAKT_STI = REPO_ROD / "infrastructure" / "ml" / "model_artifact.json"
STANDARD_EVALUERINGS_STI = REPO_ROD / "data" / "synthetic" / "ml_evaluering.json"


def _profil_fra_cv(raadata: dict[str, Any], cv_tekst: str) -> AnonymiseretProfil:
    """Profilen, som systemet selv ville se den: CV-teksten renset og trukket ud af ACL'en."""
    udtraek = udtraek_cv(rens_personoplysninger(cv_tekst).tekst, UDTRAEK_DATO)
    return AnonymiseretProfil(
        konsulent_id=UUID(str(raadata["id"])),
        erfaringer=udtraek.erfaringer,
        sikkerhedsgodkendt=udtraek.sikkerhedsgodkendt,
        sprog=udtraek.sprog,
    )


def _til_anonymiseret_profil(raadata: dict[str, Any]) -> AnonymiseretProfil:
    erfaringer = tuple(
        KompetenceErfaring(
            rolle=str(e["rolle"]),
            rolle_aar=int(e["rolle_aar"]),
            teknologi=ensret_teknologi(str(e["teknologi"])),
            teknologi_aar=int(e["teknologi_aar"]),
            branche=str(e["branche"]),
            arbejdsform=str(e["arbejdsform"]),
        )
        for e in raadata["erfaringer"]
    )
    return AnonymiseretProfil(
        konsulent_id=UUID(str(raadata["id"])),
        erfaringer=erfaringer,
        sikkerhedsgodkendt=bool(raadata["sikkerhedsgodkendt"]),
        sprog=frozenset(str(s).strip().lower() for s in raadata["sprog"]),
    )


def _til_kravprofil(opgave: dict[str, Any]) -> OpgaveKravprofil:
    skal_krav = frozenset(
        SkalKrav(
            type=SkalKravType(str(krav["type"])),
            vaerdi=str(krav.get("vaerdi", "")),
        )
        for krav in opgave["skal_krav"]
    )
    return OpgaveKravprofil(
        oensket_rolle=str(opgave["oensket_rolle"]),
        branche=str(opgave["branche"]),
        skal_krav=skal_krav,
        boer_krav=frozenset(str(krav) for krav in opgave["boer_krav"]),
    )


def _sharepoint_kql_score(soegestreng: str, cv_tekst: str) -> tuple[int, float]:
    """Delstrengsmatch på SharePoint-søgeord mod CV-tekst i små bogstaver."""
    termer = [ord_.strip() for ord_ in soegestreng.lower().split() if ord_.strip()]
    tekst_lower = cv_tekst.lower()
    antal_hits = sum(1 for term in termer if term in tekst_lower)
    andel = antal_hits / len(termer) if termer else 0.0
    return antal_hits, round(100.0 * andel, 2)


def _precision_og_recall_at_k(
    rangerede_koder: list[str],
    relevante_koder: set[str],
    k: int = TOP_K,
) -> tuple[float, float]:
    top_k = rangerede_koder[:k]
    if not top_k:
        return 0.0, 0.0
    traef = sum(1 for kode in top_k if kode in relevante_koder)
    precision = traef / len(top_k)
    recall = traef / len(relevante_koder) if relevante_koder else 0.0
    return precision, recall


def _primaer_metadata(raadata: dict[str, Any]) -> tuple[str, str]:
    erfaringer: list[dict[str, Any]] = raadata.get("erfaringer", [])
    if not erfaringer:
        return "ukendt", "ukendt"
    return str(erfaringer[0]["rolle"]), str(erfaringer[0]["branche"])


def traen_og_evaluer(
    data_mappe: Path | str = STANDARD_DATA_MAPPE,
    artefakt_sti: Path | str = STANDARD_ARTEFAKT_STI,
    evaluerings_sti: Path | str = STANDARD_EVALUERINGS_STI,
    cv_mappe: Path | str | None = None,
) -> dict[str, object]:
    """Træner logistisk regression på train-opgaver og evaluerer på test-opgaver.

    Findes der en CV-fil for en konsulent i cv_mappe (standard: data_mappe/cv_filer), bygges
    profilen ud fra den, og SharePoint-baselinen søger i den samme tekst. Facit kommer stadig
    fra generatoren og spiller historiske godkendelser.
    """
    data_dir = Path(data_mappe)
    artefakt_fil = Path(artefakt_sti)
    evaluering_fil = Path(evaluerings_sti)

    konsulenter_raa: list[dict[str, Any]] = json.loads(
        (data_dir / "konsulenter.json").read_text(encoding="utf-8")
    )
    opgaver_raa: list[dict[str, Any]] = json.loads(
        (data_dir / "opgaver.json").read_text(encoding="utf-8")
    )

    cv_dir = data_dir / "cv_filer" if cv_mappe is None else Path(cv_mappe)
    profilkilde = "cv_filer" if cv_dir.is_dir() else "konsulenter.json"

    def kandidat(k: dict[str, Any]) -> tuple[str, dict[str, Any], AnonymiseretProfil]:
        kode = str(k["konsulent_kode"])
        cv_fil = cv_dir / f"{kode}.txt"
        if profilkilde == "cv_filer" and cv_fil.is_file():
            tekst = cv_fil.read_text(encoding="utf-8")
            return kode, {**k, "cv_tekst": tekst}, _profil_fra_cv(k, tekst)
        return kode, k, _til_anonymiseret_profil(k)

    # Kun aktive konsulenter indgår, sorteret deterministisk på konsulent_kode.
    aktive_kandidater: list[tuple[str, dict[str, Any], AnonymiseretProfil]] = sorted(
        (kandidat(k) for k in konsulenter_raa if k.get("status") == "aktiv"),
        key=lambda post: post[0],
    )

    train_opgaver = [o for o in opgaver_raa if o.get("split") == "train"]
    test_opgaver = [o for o in opgaver_raa if o.get("split") == "test"]
    if not train_opgaver or not test_opgaver:
        raise ValueError("Datasættet skal indeholde både train- og test-opgaver")

    train_koder = {str(o["opgave_kode"]) for o in train_opgaver}
    test_koder = {str(o["opgave_kode"]) for o in test_opgaver}
    if train_koder & test_koder:
        raise ValueError("Der må ikke være overlap mellem train- og test-opgaver")

    # Byg træningsdata udelukkende på train-opgaver (nul leakage, nul person-ID).
    x_train: list[list[float]] = []
    y_train: list[int] = []
    for opgave in train_opgaver:
        kravprofil = _til_kravprofil(opgave)
        relevante = {str(kode) for kode in opgave["relevante_konsulent_koder"]}
        for kode, _, profil in aktive_kandidater:
            if not kravprofil.opfyldes_af(profil):
                continue
            x_train.append(feature_vektor(kravprofil, profil))
            y_train.append(1 if kode in relevante else 0)

    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    max_iter=1000,
                    random_state=SEED,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)

    scaler: StandardScaler = pipeline.named_steps["scaler"]
    classifier: LogisticRegression = pipeline.named_steps["classifier"]
    scaler_mean = [float(v) for v in scaler.mean_.tolist()]
    scaler_scale = [float(v) for v in scaler.scale_.tolist()]
    coefficients = [float(v) for v in classifier.coef_[0].tolist()]
    intercept = float(classifier.intercept_[0])

    # Evaluering på de 6 usete test-opgaver mod begge baselines.
    noegleords_scorer = NoegleordsScorer()
    y_test_alle: list[int] = []
    y_prob_alle: list[float] = []
    y_test_kandidatfelt: list[int] = []
    y_prob_kandidatfelt: list[float] = []
    arbejdsform_indeks = FEATURE_NAVN.index("arbejdsform_match")

    sp_p5_liste: list[float] = []
    sp_r5_liste: list[float] = []
    nk_p5_liste: list[float] = []
    nk_r5_liste: list[float] = []
    ml_p5_liste: list[float] = []
    ml_r5_liste: list[float] = []

    per_opgave: list[dict[str, object]] = []
    top5_mainframe_test: dict[str, dict[str, object]] = {}

    for opgave in test_opgaver:
        opgave_kode = str(opgave["opgave_kode"])
        kravprofil = _til_kravprofil(opgave)
        relevante = {str(kode) for kode in opgave["relevante_konsulent_koder"]}
        soegestreng = str(opgave["soegestreng_sharepoint"])

        kvalificerede = [
            (kode, raadata, profil)
            for kode, raadata, profil in aktive_kandidater
            if kravprofil.opfyldes_af(profil)
        ]

        # 1. SharePoint KQL-baseline: flest matchede søgeord, tie-break på konsulent_kode.
        sp_rader: list[tuple[int, float, str, dict[str, Any]]] = []
        for kode, raadata, _ in kvalificerede:
            hits, sp_score = _sharepoint_kql_score(soegestreng, str(raadata["cv_tekst"]))
            sp_rader.append((hits, sp_score, kode, raadata))
        sp_rader.sort(key=lambda post: (-post[0], post[2]))
        sp_p5, sp_r5 = _precision_og_recall_at_k([p[2] for p in sp_rader], relevante)

        # 2. NoegleordsScorer-baseline: eksakt match på domænefelter.
        nk_rader: list[tuple[float, str, dict[str, Any]]] = []
        for kode, raadata, profil in kvalificerede:
            nk_score = noegleords_scorer.score(kravprofil, profil).score
            nk_rader.append((nk_score, kode, raadata))
        nk_rader.sort(key=lambda post: (-post[0], post[1]))
        nk_p5, nk_r5 = _precision_og_recall_at_k([p[1] for p in nk_rader], relevante)

        # 3. ML-model (LogisticRegression på de 8 par-features).
        x_test_opgave = [feature_vektor(kravprofil, profil) for _, _, profil in kvalificerede]
        sandsynligheder = (
            [float(p) for p in pipeline.predict_proba(x_test_opgave)[:, 1].tolist()]
            if x_test_opgave
            else []
        )
        ml_rader: list[tuple[float, str, dict[str, Any]]] = []
        for (kode, raadata, _), vektor, prob in zip(
            kvalificerede, x_test_opgave, sandsynligheder, strict=True
        ):
            label = 1 if kode in relevante else 0
            y_test_alle.append(label)
            y_prob_alle.append(prob)
            if vektor[arbejdsform_indeks] >= 1.0:
                y_test_kandidatfelt.append(label)
                y_prob_kandidatfelt.append(prob)
            ml_rader.append((prob, kode, raadata))
        ml_rader.sort(key=lambda post: (-post[0], post[1]))
        ml_p5, ml_r5 = _precision_og_recall_at_k([p[1] for p in ml_rader], relevante)

        sp_p5_liste.append(sp_p5)
        sp_r5_liste.append(sp_r5)
        nk_p5_liste.append(nk_p5)
        nk_r5_liste.append(nk_r5)
        ml_p5_liste.append(ml_p5)
        ml_r5_liste.append(ml_r5)

        per_opgave.append(
            {
                "opgave_kode": opgave_kode,
                "titel": str(opgave["titel"]),
                "antal_kvalificerede": len(kvalificerede),
                "antal_relevante": len(relevante),
                "sharepoint_kql": {
                    "precision_at_5": round(sp_p5, 4),
                    "recall_at_5": round(sp_r5, 4),
                },
                "noegleords_scorer": {
                    "precision_at_5": round(nk_p5, 4),
                    "recall_at_5": round(nk_r5, 4),
                },
                "ml": {
                    "precision_at_5": round(ml_p5, 4),
                    "recall_at_5": round(ml_r5, 4),
                },
            }
        )

        if opgave_kode in FREMHAEVEDE_OPGAVER:
            top5_mainframe_test[opgave_kode] = {
                "titel": str(opgave["titel"]),
                "oensket_rolle": str(opgave["oensket_rolle"]),
                "branche": str(opgave["branche"]),
                "ml": [
                    {
                        "konsulent_kode": kode,
                        "score": round(100.0 * prob, 2),
                        "sandsynlighed": round(prob, 4),
                        "relevant": kode in relevante,
                        "primaer_rolle": _primaer_metadata(raadata)[0],
                        "primaer_branche": _primaer_metadata(raadata)[1],
                    }
                    for prob, kode, raadata in ml_rader[:TOP_K]
                ],
                "sharepoint_kql": [
                    {
                        "konsulent_kode": kode,
                        "antal_soegematch": hits,
                        "score": sp_score,
                        "relevant": kode in relevante,
                        "primaer_rolle": _primaer_metadata(raadata)[0],
                        "primaer_branche": _primaer_metadata(raadata)[1],
                    }
                    for hits, sp_score, kode, raadata in sp_rader[:TOP_K]
                ],
                "noegleords_scorer": [
                    {
                        "konsulent_kode": kode,
                        "score": nk_score,
                        "relevant": kode in relevante,
                        "primaer_rolle": _primaer_metadata(raadata)[0],
                        "primaer_branche": _primaer_metadata(raadata)[1],
                    }
                    for nk_score, kode, raadata in nk_rader[:TOP_K]
                ],
            }

    snit_sp_p5 = sum(sp_p5_liste) / len(sp_p5_liste)
    snit_sp_r5 = sum(sp_r5_liste) / len(sp_r5_liste)
    snit_nk_p5 = sum(nk_p5_liste) / len(nk_p5_liste)
    snit_nk_r5 = sum(nk_r5_liste) / len(nk_r5_liste)
    snit_ml_p5 = sum(ml_p5_liste) / len(ml_p5_liste)
    snit_ml_r5 = sum(ml_r5_liste) / len(ml_r5_liste)

    roc_auc = float(roc_auc_score(y_test_alle, y_prob_alle)) if len(set(y_test_alle)) >= 2 else 0.0
    brier_score = float(brier_score_loss(y_test_alle, y_prob_alle)) if y_test_alle else 0.0
    roc_auc_kandidatfelt = (
        float(roc_auc_score(y_test_kandidatfelt, y_prob_kandidatfelt))
        if len(set(y_test_kandidatfelt)) >= 2
        else 0.0
    )
    brier_score_kandidatfelt = (
        float(brier_score_loss(y_test_kandidatfelt, y_prob_kandidatfelt))
        if y_test_kandidatfelt
        else 0.0
    )
    kalibrering_bins = _kalibrerings_bins(y_test_kandidatfelt, y_prob_kandidatfelt, antal_bins=5)
    delta_vs_sp = snit_ml_p5 - snit_sp_p5
    delta_vs_nk = snit_ml_p5 - snit_nk_p5

    eval_summary: dict[str, object] = {
        "train_opgaver": len(train_opgaver),
        "test_opgaver": len(test_opgaver),
        "train_eksempler": len(y_train),
        "test_eksempler": len(y_test_alle),
        "kandidatfelt_eksempler": len(y_test_kandidatfelt),
        "precision_at_5": round(snit_ml_p5, 4),
        "recall_at_5": round(snit_ml_r5, 4),
        "sharepoint_kql_precision_at_5": round(snit_sp_p5, 4),
        "sharepoint_kql_recall_at_5": round(snit_sp_r5, 4),
        "noegleords_scorer_precision_at_5": round(snit_nk_p5, 4),
        "noegleords_scorer_recall_at_5": round(snit_nk_r5, 4),
        "delta_precision_at_5_vs_sharepoint": round(delta_vs_sp, 4),
        "delta_precision_at_5_vs_noegleord": round(delta_vs_nk, 4),
        "roc_auc": round(roc_auc, 4),
        "brier_score": round(brier_score, 4),
        "roc_auc_kandidatfelt": round(roc_auc_kandidatfelt, 4),
        "brier_score_kandidatfelt": round(brier_score_kandidatfelt, 4),
    }

    artefakt: dict[str, object] = {
        "model_version": MODEL_VERSION,
        "seed": SEED,
        "feature_names": list(FEATURE_NAVN),
        "scaler_mean": scaler_mean,
        "scaler_scale": scaler_scale,
        "coefficients": coefficients,
        "intercept": intercept,
        "eval_summary": eval_summary,
    }

    evaluering: dict[str, object] = {
        "model_version": MODEL_VERSION,
        "profilkilde": profilkilde,
        "seed": SEED,
        "feature_names": list(FEATURE_NAVN),
        "koefficienter": {
            navn: round(koeff, 6) for navn, koeff in zip(FEATURE_NAVN, coefficients, strict=True)
        },
        "intercept": round(intercept, 6),
        "datasplit": {
            "antal_aktive_konsulenter": len(aktive_kandidater),
            "train_opgaver": len(train_opgaver),
            "test_opgaver": len(test_opgaver),
            "train_eksempler": len(y_train),
            "train_positive": sum(y_train),
            "test_eksempler": len(y_test_alle),
            "test_positive": sum(y_test_alle),
        },
        "sharepoint_kql": {
            "precision_at_5": round(snit_sp_p5, 4),
            "recall_at_5": round(snit_sp_r5, 4),
        },
        "noegleords_scorer": {
            "precision_at_5": round(snit_nk_p5, 4),
            "recall_at_5": round(snit_nk_r5, 4),
        },
        "ml": {
            "precision_at_5": round(snit_ml_p5, 4),
            "recall_at_5": round(snit_ml_r5, 4),
            "roc_auc": round(roc_auc, 4),
            "brier_score": round(brier_score, 4),
        },
        "roc_auc": round(roc_auc, 4),
        "brier_score": round(brier_score, 4),
        "roc_auc_kandidatfelt": round(roc_auc_kandidatfelt, 4),
        "brier_score_kandidatfelt": round(brier_score_kandidatfelt, 4),
        "kandidatfelt": {
            "eksempler": len(y_test_kandidatfelt),
            "positive": sum(y_test_kandidatfelt),
            "roc_auc": round(roc_auc_kandidatfelt, 4),
            "brier_score": round(brier_score_kandidatfelt, 4),
            "kalibrering_bins": kalibrering_bins,
        },
        "delta_precision_at_5_vs_sharepoint": round(delta_vs_sp, 4),
        "delta_precision_at_5_vs_noegleord": round(delta_vs_nk, 4),
        "per_opgave": per_opgave,
        "top5_mainframe_test": top5_mainframe_test,
    }

    artefakt_fil.parent.mkdir(parents=True, exist_ok=True)
    evaluering_fil.parent.mkdir(parents=True, exist_ok=True)
    artefakt_fil.write_text(
        json.dumps(artefakt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    evaluering_fil.write_text(
        json.dumps(evaluering, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return evaluering


def _kalibrerings_bins(
    y_sand: list[int], y_prob: list[float], antal_bins: int = 5
) -> list[dict[str, object]]:
    """Opdeler sandsynligheder i ens intervaller for at sammenligne forudsagt og faktisk rate."""
    bins: list[dict[str, object]] = []
    for i in range(antal_bins):
        nedre = i / antal_bins
        oevre = (i + 1) / antal_bins
        indekser = [
            idx
            for idx, p in enumerate(y_prob)
            if (nedre <= p <= oevre if i == antal_bins - 1 else nedre <= p < oevre)
        ]
        if not indekser:
            continue
        snit_prob = sum(y_prob[idx] for idx in indekser) / len(indekser)
        faktisk_rate = sum(y_sand[idx] for idx in indekser) / len(indekser)
        bins.append(
            {
                "interval": f"{nedre:.1f}-{oevre:.1f}",
                "antal": len(indekser),
                "forudsagt_snit": round(snit_prob, 4),
                "faktisk_rate": round(faktisk_rate, 4),
            }
        )
    return bins


if __name__ == "__main__":
    rapport = traen_og_evaluer()
    sp: dict[str, float] = rapport["sharepoint_kql"]  # type: ignore[assignment]
    nk: dict[str, float] = rapport["noegleords_scorer"]  # type: ignore[assignment]
    ml: dict[str, float] = rapport["ml"]  # type: ignore[assignment]
    print(f"Model: {rapport['model_version']} (seed={rapport['seed']})")
    print(f"SharePoint KQL:     P@5={sp['precision_at_5']:.3f}, R@5={sp['recall_at_5']:.3f}")
    print(f"NoegleordsScorer:   P@5={nk['precision_at_5']:.3f}, R@5={nk['recall_at_5']:.3f}")
    print(
        f"LogisticRegression: P@5={ml['precision_at_5']:.3f}, R@5={ml['recall_at_5']:.3f}, "
        f"ROC-AUC={rapport['roc_auc']:.3f}, Brier={rapport['brier_score']:.4f}"
    )
    print(
        f"Kandidatfelt (ikke-trivielle): "
        f"ROC-AUC={rapport['roc_auc_kandidatfelt']:.3f}, "
        f"Brier={rapport['brier_score_kandidatfelt']:.4f}"
    )
    print(f"Delta P@5 vs SharePoint: {float(rapport['delta_precision_at_5_vs_sharepoint']):+.3f}")
