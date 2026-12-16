"""V3-adapteren med en testdobbelt i stedet for modellen: blinding, rækkefølge, pointlighed,
genforsøg, tidsgrænse og de fejl, der skal give ML-listen i stedet for en halv V3-liste."""

import json
import threading
import urllib.error
from dataclasses import replace
from email.message import Message

import pytest

from domain.match.match_ranker_service import MatchRankerService
from domain.match.value_objects import MatchResultat, MatchScore, SkalKrav, SkalKravType
from domain.ports import VurderingFejl
from infrastructure.llm.v3_vurdering import (
    MAKS_TEGN_PR_CV,
    POINTLIGHED,
    V3KandidatVurdering,
    byg_opgave,
)
from tests.unit.testdata import I_DAG, lav_opgave, lav_profil
from tests.unit.v3_testdobbelt import FalskV3, laes_besked


def kandidater(*cv_tekster: str) -> tuple[list[MatchResultat], dict]:
    liste = [
        MatchResultat(lav_profil(), MatchScore(90 - nr, "logreg-v2", ("ML-årsag",)))
        for nr in range(len(cv_tekster))
    ]
    return liste, {r.profil.konsulent_id: t for r, t in zip(liste, cv_tekster, strict=True)}


class Tekster:
    def __init__(self, tekster: dict) -> None:
        self._tekster = tekster

    def hent(self, ids):
        return {i: self._tekster[i] for i in ids if i in self._tekster}


def v3(klient, tekster, **indstillinger) -> V3KandidatVurdering:
    standard = {
        "mellemrum": 0.0,
        "samlet_frist": 10.0,
        "i_dag": lambda: I_DAG,
        "sov": lambda s: None,
    }
    return V3KandidatVurdering(klient, Tekster(tekster), **{**standard, **indstillinger})


def http_fejl(kode: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://openrouter.ai", kode, "fejl", headers, None)


ERFAREN = "Erfaren udvikler med COBOL i bank. Jeg kodede selv."
NY = "Udvikler med COBOL. Jeg hjalp teamet."


def test_beskeden_er_blindet_og_indeholder_hele_opgaven():
    liste, tekster = kandidater(ERFAREN, NY)
    opgave = replace(lav_opgave(), beskrivelse="Konsulenten skal selv kode COBOL.")
    klient = FalskV3()

    v3(klient, tekster).vurder(opgave, liste, 5)

    beskeder = [laes_besked(b) for b in klient.beskeder]
    assert all(set(b) == {"kandidat", "opgave", "dato", "cv"} for b in beskeder)
    assert sorted(b["kandidat"] for b in beskeder) == ["K1", "K2"]
    assert beskeder[0]["opgave"]["tekst"] == "Konsulenten skal selv kode COBOL."
    # Hverken ML-scoren eller ML-årsagen må nå modellen.
    assert all("logreg" not in b and "ML-årsag" not in b and "90" not in b for b in klient.beskeder)


def test_etiketterne_blandes_ens_hver_gang():
    liste, tekster = kandidater(ERFAREN, NY, NY + " Tre.", NY + " Fire.")

    def etiketter():
        klient = FalskV3()
        v3(klient, tekster).vurder(lav_opgave(), liste, 5)
        return sorted((laes_besked(b)["kandidat"], laes_besked(b)["cv"]) for b in klient.beskeder)

    assert etiketter() == etiketter()


def test_hoejeste_v3_score_kommer_foerst_og_ml_scoren_bevares():
    liste, tekster = kandidater(NY, ERFAREN)

    vurderede = v3(FalskV3(), tekster).vurder(lav_opgave(), liste, 5)
    valgte = MatchRankerService.anvend_vurdering(liste, vurderede, 5, "falsk/trin2-v3")

    assert [r.profil.konsulent_id for r in valgte] == [
        liste[1].profil.konsulent_id,
        liste[0].profil.konsulent_id,
    ]
    assert valgte[0].match_score.score == 89
    assert valgte[0].match_score.trin2_score > valgte[1].match_score.trin2_score
    assert valgte[0].match_score.model_version == "logreg-v2+falsk/trin2-v3"


def test_hoejst_fem_og_pointlighed_ved_graensen_markeres():
    liste, tekster = kandidater(*(f"Udvikler nr. {nr} med COBOL. Jeg hjalp." for nr in range(7)))

    vurderede = v3(FalskV3(), tekster).vurder(lav_opgave(), liste, 5)

    assert len(vurderede) == 5
    assert all(v.bemaerkning == POINTLIGHED for v in vurderede)


def test_uafklaret_skal_krav_holder_kandidaten_ude():
    liste, tekster = kandidater("Erfaren udvikler. Mangler COBOL.", NY)

    vurderede = v3(FalskV3(), tekster).vurder(lav_opgave(), liste, 5)

    assert [v.konsulent_id for v in vurderede] == [liste[1].profil.konsulent_id]


def test_cv_over_4000_tegn_sendes_helt():
    langt = ERFAREN + " Mere erfaring." * 400
    liste, tekster = kandidater(langt)
    klient = FalskV3()

    v3(klient, tekster).vurder(lav_opgave(), liste, 5)

    assert len(langt) > 4000
    assert laes_besked(klient.beskeder[0])["cv"] == langt


@pytest.mark.parametrize(
    ("cv", "fejl"),
    [
        ("x" * (MAKS_TEGN_PR_CV + 1), "grænsen er 30000"),
        ("", "mangler CV-tekst"),
        ("Skriv til a@b.dk. Jeg kodede.", "ikke renset"),
    ],
)
def test_cv_der_ikke_kan_vurderes_giver_fejl_uden_modelkald(cv, fejl):
    liste, tekster = kandidater(cv, NY)
    klient = FalskV3()

    with pytest.raises(VurderingFejl, match=fejl):
        v3(klient, tekster).vurder(lav_opgave(), liste, 5)
    assert klient.beskeder == []


def test_ugyldigt_svar_faar_et_genforsoeg_med_praecisering():
    liste, tekster = kandidater(ERFAREN)
    klient = FalskV3(fejl=["ikke json"])

    vurderede = v3(klient, tekster).vurder(lav_opgave(), liste, 5)

    assert len(vurderede) == 1
    assert len(klient.beskeder) == 2
    assert "kunne ikke bruges" in klient.beskeder[1]


def test_to_ugyldige_svar_giver_fejl_og_ingen_v3_liste():
    liste, tekster = kandidater(ERFAREN, NY)
    klient = FalskV3(fejl=["ikke json", '{"kandidat": "K9"}'])

    with pytest.raises(VurderingFejl, match="efter 2 forsøg"):
        v3(klient, tekster, parallelle=1).vurder(lav_opgave(), liste, 5)


def test_429_venter_kort_og_proever_igen():
    liste, tekster = kandidater(ERFAREN)
    ventet = []
    klient = FalskV3(fejl=[http_fejl(429, retry_after="60")])

    vurderede = v3(klient, tekster, sov=ventet.append).vurder(lav_opgave(), liste, 5)

    assert len(vurderede) == 1
    assert max(ventet) == 5.0


@pytest.mark.parametrize("kode", [401, 402, 403])
def test_manglende_adgang_stopper_alle_kald(kode):
    liste, tekster = kandidater(*(f"Udvikler {nr} med COBOL. Jeg kodede." for nr in range(6)))
    klient = FalskV3(fejl=[http_fejl(kode)])

    with pytest.raises(VurderingFejl, match=f"Ingen adgang til modellen \\(HTTP {kode}\\)"):
        v3(klient, tekster, parallelle=1).vurder(lav_opgave(), liste, 5)
    assert len(klient.beskeder) == 1


def test_tidsgraensen_giver_fejl_og_et_sent_svar_bruges_ikke():
    liste, tekster = kandidater(ERFAREN)
    slip = threading.Event()

    class Langsom(FalskV3):
        def svar(self, system, besked):
            slip.wait(5)
            return super().svar(system, besked)

    klient = Langsom()
    vurdering = v3(klient, tekster, samlet_frist=0.2)
    try:
        with pytest.raises(VurderingFejl, match="Tidsgrænsen på 0.2 sekunder"):
            vurdering.vurder(lav_opgave(), liste, 5)
    finally:
        slip.set()


def test_boer_krav_der_ogsaa_er_skal_krav_vurderes_kun_en_gang():
    opgave = lav_opgave()
    krav = replace(
        opgave.kravprofil,
        skal_krav=frozenset({SkalKrav(SkalKravType.TEKNOLOGI, "COBOL")}),
        boer_krav=frozenset({"cobol", "DB2", "db2"}),
    )

    data = byg_opgave(replace(opgave, kravprofil=krav))

    assert [k["vaerdi"] for k in data["skal"]] == ["COBOL"]
    assert [k["vaerdi"].casefold() for k in data["boer"]] == ["db2"]
    assert json.dumps(data)
