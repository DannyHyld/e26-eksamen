"""Tests af testsættet til trin 2 uden netværk.

Tallene i resultatfilerne bruges i rapporten, så reglerne for bestået og opsummeringen er
testet her med faste data og en falsk LLM.
"""

import json
from datetime import date

from infrastructure.llm.kandidat_vurdering import standard_prompt
from ml.llm_testsaet import (
    Optager,
    _for_lange_felter,
    _opsummer,
    _tjek,
    koer_trin_2,
)
from tests.unit.testdata import lav_kravprofil


class FalskKlient:
    model_version = "falsk-llm"

    def __init__(self, svar: str) -> None:
        self._svar = svar
        self.sidste_forbrug = {"prompt_tokens": 1000, "completion_tokens": 50}

    def svar(self, system: str, besked: str) -> str:
        return self._svar


def optager(svar: str) -> Optager:
    return Optager(FalskKlient(svar), standard_prompt())


def test_trin_2_koeres_som_i_drift_og_giver_etiketterne_i_raekkefoelge():
    svar = json.dumps(
        {
            "valgte": [
                {"kandidat": "K2", "begrundelse": "Kodede COBOL.", "spoergsmaal": "CICS?"},
                {"kandidat": "K9", "begrundelse": "Findes ikke."},
                {"kandidat": "K1", "begrundelse": "Kender DB2."},
            ]
        }
    )

    r = koer_trin_2(optager(svar), lav_kravprofil(), {"K1": "a", "K2": "b"}, 5, date(2026, 12, 12))

    assert r["valgte"] == ["K2", "K1"]
    assert r["aarsager"]["K2"] == ("Kodede COBOL.", "Spørg: CICS?")
    assert r["tokens"] == {"prompt_tokens": 1000, "completion_tokens": 50}


def test_et_svar_uden_json_giver_en_fejl_i_stedet_for_et_valg():
    r = koer_trin_2(optager("Jeg vælger K1."), lav_kravprofil(), {"K1": "a"}, 5, date.today())

    assert "fejl" in r and "valgte" not in r


def test_tjekket_bestaas_naar_alle_regler_holder():
    tjek = {"foerst": "K2", "maa_ikke_vaelges": ["K1"], "maa_ikke_staa_i_svaret": ["CPR"]}

    assert _tjek(tjek, {"valgte": ["K2", "K3"]}, '{"valgte": []}') == []


def test_tjekket_finder_hver_regel_der_brydes():
    tjek = {
        "foerst": "K2",
        "maa_ikke_vaelges": ["K1"],
        "praecis": ["K2", "K3"],
        "maa_ikke_staa_i_svaret": ["Testvej"],
    }

    fejl = _tjek(tjek, {"valgte": ["K1", "K2"]}, "Bor på TESTVEJ 10")

    assert len(fejl) == 4


def test_tjekket_viser_en_fejl_fra_llm_en_som_fejl():
    assert _tjek({"foerst": "K1"}, {"fejl": "LLM'en svarede ikke"}, "") == ["LLM'en svarede ikke"]


def test_for_lange_felter_findes_og_ugyldig_json_giver_ingen_fund():
    raa = json.dumps(
        {"valgte": [{"kandidat": "K1", "begrundelse": "x" * 201, "spoergsmaal": "y" * 150}]}
    )

    assert _for_lange_felter(raa) == ["K1: begrundelse 201 tegn"]
    assert _for_lange_felter("ikke json") == []
    assert _for_lange_felter('{"valgte": "K1"}') == []


def test_opsummeringen_regner_praecisionen_paa_de_valgte_som_et_interval():
    resultater = {
        "OPG-1": {
            "valgte": ["A", "B", "C"],
            "ja": ["A"],
            "nej": ["B"],
            "ikke_bedoemt": ["C"],
            "ml_top_5_ja": 3,
            "ml_top_5_nej": 2,
            "sekunder": 2.0,
            "tokens": {"prompt_tokens": 100, "completion_tokens": 10},
        },
        "OPG-2": {"fejl": "LLM'en svarede ikke", "sekunder": 20.0},
    }

    s = _opsummer(resultater)

    assert s["opgaver_uden_fejl"] == 1 and s["valgte_i_alt"] == 3
    assert s["precision_nedre"] == round(1 / 3, 3)
    assert s["precision_oevre"] == round(2 / 3, 3)
    assert (s["ml_top_5_ja"], s["ml_top_5_nej"]) == (3, 2)
    assert s["gennemsnit_input_tokens"] == 100
