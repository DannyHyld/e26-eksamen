"""Pointmodellen i V3 mod gemte svar fra forsøget og mod konstruerede tilfælde.

De gemte svar ligger i tests/fixtures/v3_gemte_svar.json uden CV-tekst. CV'erne læses fra de
syntetiske filer og renses her, præcis som forsøget gjorde. Forventet score er forsøgets egen
beregning, så testen viser, at backend regner som match_v3.py.
"""

import json
from pathlib import Path

import pytest

from infrastructure.acl.rensning import rens_personoplysninger
from infrastructure.llm.v3_point import UgyldigtSvar, beregn, fortolk

RODEN = Path(__file__).resolve().parents[2]
GEMTE = json.loads((RODEN / "tests/fixtures/v3_gemte_svar.json").read_text(encoding="utf-8"))


def besked_og_svar(noegle: str) -> tuple[dict, dict]:
    post = GEMTE[noegle]
    raa = (RODEN / f"data/synthetic/cv_filer/{post['konsulent_kode']}.txt").read_text(
        encoding="utf-8"
    )
    besked = {
        "kandidat": post["kandidat"],
        "opgave": post["opgave"],
        "dato": post["dato"],
        "cv": rens_personoplysninger(raa).tekst,
    }
    return besked, json.loads(json.dumps(post["svar"]))


@pytest.mark.parametrize("noegle", sorted(GEMTE))
def test_gemte_svar_giver_samme_score_som_forsoeget(noegle):
    besked, svar = besked_og_svar(noegle)

    data, _ = fortolk(json.dumps(svar, ensure_ascii=False), besked["cv"])
    resultat = beregn(besked, data)

    forventet = GEMTE[noegle]["forventet"]
    assert resultat.score == forventet["match_score"]
    assert resultat.delpoint == forventet["delpoint"]
    assert list(resultat.afklar_skal) == forventet["afklar_skal"]


def test_to_kandidater_med_samme_score_fra_forsoeget():
    # OPG-30: CONS-170 og CONS-205 fik begge 80 point med forskellig fordeling.
    a = beregn(*besked_og_svar("OPG-30_CONS-170"))
    b = beregn(*besked_og_svar("OPG-30_CONS-205"))

    assert a.score == b.score == 80.0
    assert a.delpoint["boer"] > b.delpoint["boer"]
    assert a.delpoint["rolle"] < b.delpoint["rolle"]


def test_cv_over_4000_tegn_bruges_helt_og_citat_efter_tegn_4000_godkendes():
    # V2 fik kun de første 4.000 tegn. CONS-205's svar citerer fra slutningen af et CV på 10.820.
    besked, svar = besked_og_svar("OPG-30_CONS-205")
    cv = besked["cv"]
    citater = [k["citat"] for k in svar["krav"]]
    citater += [svar[n]["citat"] for n in ("rolle", "branche", "bidrag")]

    assert len(cv) > 4000
    assert any(c and cv.index(c) > 4000 for c in citater)
    assert beregn(besked, svar).score == 80.0


def test_uafklaret_skal_krav_markeres():
    besked, svar = besked_og_svar("OPG-29_CONS-256")

    assert beregn(besked, svar).afklar_skal == ("S1",)


def lille_besked(skal=(), boer=("Python",), branche="Bank") -> dict:
    return {
        "kandidat": "K1",
        "dato": "2026-12-11",
        "cv": "I 2026 udviklede jeg en datapipeline i Python for en bank. Jeg ledte teamet.",
        "opgave": {
            "rolle": "Udvikler",
            "branche": branche,
            "titel": "Datapipeline",
            "tekst": "",
            "skal": [{"id": f"S{i}", "type": t, "vaerdi": v} for i, (t, v) in enumerate(skal, 1)],
            "boer": [
                {"id": f"B{i}", "type": "teknologi", "vaerdi": v} for i, v in enumerate(boer, 1)
            ],
        },
    }


def lille_svar(besked: dict, sidst=2026, status="dokumenteret", trin=2) -> dict:
    citat = "I 2026 udviklede jeg en datapipeline i Python for en bank."
    krav = []
    for k in besked["opgave"]["skal"] + besked["opgave"]["boer"]:
        oplyst = status != "ikke_oplyst"
        krav.append(
            {
                "id": k["id"],
                "status": status,
                "citat": citat if oplyst else "",
                "sidst": sidst if oplyst else None,
                "sporgsmaal": "" if status == "dokumenteret" and sidst == 2026 else "Hvornår?",
            }
        )
    felt = {"trin": trin, "citat": citat if trin else ""}
    return {
        "kandidat": "K1",
        "krav": krav,
        "rolle": dict(felt),
        "branche": dict(felt),
        "bidrag": dict(felt),
        "begrundelse": "Egen udvikling er dokumenteret.",
        "sporgsmaal": "Hvad leverede du selv?",
        "kundeafklaring": [],
        "risici": [],
    }


def test_kun_boer_krav_faar_hele_teknologivaegten_paa_60():
    besked = lille_besked()

    resultat = beregn(besked, lille_svar(besked))

    assert resultat.score == 100.0
    assert resultat.delpoint == {"boer": 60.0, "rolle": 20.0, "branche": 10.0, "bidrag": 10.0}


@pytest.mark.parametrize(
    ("sidst", "point"), [(2025, 60.0), (2023, 30.0), (2020, 6.0), (None, 30.0)]
)
def test_aktualitet_vaegter_teknologien_efter_seneste_brug(sidst, point):
    besked = lille_besked()

    resultat = beregn(besked, lille_svar(besked, sidst=sidst))

    assert resultat.delpoint["boer"] == point


def test_uden_branche_udgaar_branchen_og_resten_normaliseres():
    besked = lille_besked(branche="")

    resultat = beregn(besked, lille_svar(besked))

    assert "branche" not in resultat.delpoint
    assert resultat.score == 100.0
    assert resultat.delpoint["boer"] == pytest.approx(66.67)


def test_sprogkrav_giver_ingen_point_men_skal_afklares_uden_belaeg():
    besked = lille_besked(skal=(("sprog", "dansk"),), boer=("Python",))
    svar = lille_svar(besked)
    svar["krav"][0] = {
        "id": "S1",
        "status": "ikke_oplyst",
        "citat": "",
        "sidst": None,
        "sporgsmaal": "Taler du dansk?",
    }

    resultat = beregn(besked, svar)

    assert resultat.afklar_skal == ("S1",)
    assert "skal" not in resultat.delpoint


@pytest.mark.parametrize(
    ("aendring", "fejl"),
    [
        (lambda s: s.update(kandidat="K2"), "kandidatetiket"),
        (lambda s: s["krav"].pop(), "ikke besvaret"),
        (lambda s: s["krav"][0].update(citat="Et citat, der ikke står i CV'et."), "ordret"),
        (lambda s: s["krav"][0].update(citat="x" * 181), "for langt"),
        (lambda s: s["krav"][0].update(sidst=2030), "år"),
        (lambda s: s["krav"][0].update(status="maaske"), "status"),
        (lambda s: s["rolle"].update(trin=3), "trin"),
        (lambda s: s.update(begrundelse=" "), "tekst"),
        (lambda s: s.pop("risici"), "felt"),
    ],
)
def test_ugyldige_svar_afvises(aendring, fejl):
    besked = lille_besked()
    svar = lille_svar(besked)
    aendring(svar)

    with pytest.raises(UgyldigtSvar, match=fejl):
        beregn(besked, svar)


def test_ugyldig_json_afvises():
    with pytest.raises(UgyldigtSvar, match="JSON"):
        fortolk('{"kandidat": "K1",', "cv")


def test_formatkontrol_fjerner_kodeblok_og_gendanner_citat_med_andre_mellemrum():
    cv = "Jeg **byggede** en API\ni Python."
    raa = (
        '```json\n{"krav": [], "rolle": {"trin": 2, "citat": "Jeg byggede en API i Python."}}\n```'
    )

    data, rettelser = fortolk(raa, cv)

    assert data["rolle"]["citat"] == "Jeg **byggede** en API\ni Python."
    assert rettelser == ["Kodeblok fjernet", "Citat gendannet fra CV'et"]
