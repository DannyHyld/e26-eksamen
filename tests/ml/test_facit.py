"""Tests af facit-værktøjet med en lille, opdigtet pulje."""

import csv
import json

import pytest

from ml.facit import maal, pulje


def skriv(mappe, svar: dict[str, str]) -> None:
    noegle = {
        "OPG-T": {
            "etiketter": {"K1": "CONS-1", "K2": "CONS-2", "K3": "CONS-3"},
            "top30": {
                "sharepoint": ["CONS-3", "CONS-9"],
                "noegleord": ["CONS-1", "CONS-3"],
                "ml": ["CONS-1", "CONS-2", "CONS-8"],
            },
        }
    }
    (mappe / "noegle.json").write_text(json.dumps(noegle), encoding="utf-8")
    with (mappe / "vurderinger.csv").open("w", encoding="utf-8-sig", newline="") as fil:
        skriver = csv.writer(fil, delimiter=";")
        skriver.writerow(["opgave", "kandidat", "relevant (ja/nej)"])
        skriver.writerows(["OPG-T", k, v] for k, v in svar.items())


def test_precision_og_recall_regnes_mod_dannys_ja_og_nej(tmp_path):
    skriv(tmp_path, {"K1": "ja", "K2": "Ja", "K3": "nej"})

    resultat = maal(tmp_path)

    assert resultat["precision_at_5_ml"] == 0.4
    assert resultat["precision_at_5_sharepoint"] == 0.0
    assert resultat["recall_at_30_ml"] == 1.0
    assert json.loads((tmp_path / "maaling.json").read_text(encoding="utf-8")) == resultat


def test_manglende_vurdering_stopper_maalingen(tmp_path):
    skriv(tmp_path, {"K1": "ja", "K2": "", "K3": "nej"})

    with pytest.raises(ValueError, match="OPG-T K2"):
        maal(tmp_path)


def test_puljen_samler_top_5_fra_alle_rankere_i_fast_blandet_raekkefoelge():
    top = {
        "sharepoint": ["A", "B", "C", "D", "E", "F"],
        "noegleord": ["A", "G"],
        "ml": ["H"],
    }

    foerste = pulje(top, "OPG-T")

    assert set(foerste) == {"A", "B", "C", "D", "E", "G", "H"}
    assert foerste == pulje(top, "OPG-T")


def test_ukendt_kandidat_i_vurderingerne_stopper_maalingen(tmp_path):
    skriv(tmp_path, {"K1": "ja", "K2": "nej", "K3": "nej", "K9": "ja"})

    with pytest.raises(ValueError, match="OPG-T K9"):
        maal(tmp_path)


def test_en_pulje_med_kun_ml_maaler_kun_ml_og_ingen_recall(tmp_path):
    skriv(tmp_path, {"K1": "ja", "K2": "nej", "K3": "nej"})
    noegle = json.loads((tmp_path / "noegle.json").read_text(encoding="utf-8"))
    noegle["OPG-T"]["rankere"] = ["ml"]
    (tmp_path / "noegle.json").write_text(json.dumps(noegle), encoding="utf-8")

    resultat = maal(tmp_path)

    assert resultat["precision_at_5_ml"] == 0.2
    assert "precision_at_5_sharepoint" not in resultat and "recall_at_30_ml" not in resultat
    assert resultat["bedoemte_rankere"] == ["ml"]
