"""Valget mellem ML, ML + V2 og ML + V3 gennem API'et mod MySQL med testdobbelter for modellerne.

Ingen test kalder en rigtig udbyder. V3 får FalskV3, der svarer som modellen ville.
"""

import pytest

from api.app import create_app
from infrastructure.llm.klient import V3Opsaetning
from tests.api.conftest import SEARCHER_NOEGLE
from tests.api.test_match import SEARCHER, FalskLLM, indlaes, opgave_data
from tests.unit.test_v3_vurdering import http_fejl
from tests.unit.v3_testdobbelt import FalskV3, laes_besked

pytestmark = pytest.mark.integration

ERFAREN = "Erfaren udvikler med COBOL i bank. Jeg kodede selv batchjob."
NY = "Udvikler med COBOL i bank. Jeg hjalp teamet med test."


def app(monkeypatch, v3_klient=None, llm=None):
    monkeypatch.setenv("API_NOEGLE_SEARCHER", SEARCHER_NOEGLE)
    v3 = None if v3_klient is None else V3Opsaetning(v3_klient, samlet_frist=10.0, mellemrum=0.0)
    return create_app(llm_klient=llm, v3=v3).test_client()


def opgave(api, **aendringer) -> str:
    svar = api.post("/opgaver", json=opgave_data(**aendringer), headers=SEARCHER)
    assert svar.status_code == 201
    return svar.get_json()["opgave_id"]


def match(api, opgave_id: str, metode: str | None = None):
    if metode is None:
        return api.post(f"/opgaver/{opgave_id}/match", headers=SEARCHER)
    return api.post(f"/opgaver/{opgave_id}/match", json={"metode": metode}, headers=SEARCHER)


def test_uden_metode_virker_kaldet_som_foer(monkeypatch, forbindelse):
    api = app(monkeypatch)
    indlaes(api, NY, "COBOL")

    svar = match(api, opgave(api))

    data = svar.get_json()
    assert svar.status_code == 201
    assert (data["metode_oensket"], data["metode_leveret"], data["metode_aarsag"]) == (
        "ml",
        "ml",
        "",
    )
    assert data["kandidater"][0]["trin2_score"] is None


def test_ml_v3_rangerer_efter_v3_og_gemmer_begge_scores(monkeypatch, forbindelse):
    api = app(monkeypatch, v3_klient=FalskV3())
    indlaes(api, NY, "COBOL")
    erfaren = indlaes(api, ERFAREN, "COBOL")

    svar = match(api, opgave(api), "ml+v3")

    data = svar.get_json()
    assert svar.status_code == 201
    assert data["metode_leveret"] == "ml+v3"
    assert data["metode_aarsag"] == ""
    kandidater = data["kandidater"]
    assert kandidater[0]["konsulent_id"] == erfaren
    assert kandidater[0]["trin2_score"] > kandidater[1]["trin2_score"]
    assert all(0 <= k["score"] <= 100 for k in kandidater)
    assert all(k["model_version"].endswith("/trin2-v3") for k in kandidater)

    vist = api.get(f"/shortlister/{data['shortlist_id']}", headers=SEARCHER).get_json()
    assert vist["metode_leveret"] == "ml+v3"
    assert [k["trin2_score"] for k in vist["kandidater"]] == [k["trin2_score"] for k in kandidater]


def test_kundens_beskrivelse_sendes_til_v3_uden_ml_score(monkeypatch, forbindelse):
    model = FalskV3()
    api = app(monkeypatch, v3_klient=model)
    indlaes(api, ERFAREN, "COBOL")

    match(api, opgave(api, beskrivelse="Konsulenten skal selv kode batchjob."), "ml+v3")

    besked = laes_besked(model.beskeder[0])
    assert besked["opgave"]["tekst"] == "Konsulenten skal selv kode batchjob."
    assert set(besked) == {"kandidat", "opgave", "dato", "cv"}


def test_ml_v3_uden_opsaetning_giver_ml_listen_med_aarsag(monkeypatch, forbindelse):
    api = app(monkeypatch)
    indlaes(api, NY, "COBOL")

    data = match(api, opgave(api), "ml+v3").get_json()

    assert data["metode_leveret"] == "ml"
    assert data["metode_aarsag"] == "V3 er ikke slået til på serveren"


def test_v3_uden_modeladgang_giver_ml_listen_med_aarsag(monkeypatch, forbindelse):
    api = app(monkeypatch, v3_klient=FalskV3(fejl=[http_fejl(401)]))
    indlaes(api, NY, "COBOL")

    svar = match(api, opgave(api), "ml+v3")

    data = svar.get_json()
    assert svar.status_code == 201
    assert data["metode_leveret"] == "ml"
    assert data["metode_aarsag"].startswith("Trin 2 fejlede: Ingen adgang til modellen (HTTP 401)")
    assert data["kandidater"][0]["trin2_score"] is None


def test_metode_ml_kalder_ikke_v3(monkeypatch, forbindelse):
    model = FalskV3()
    api = app(monkeypatch, v3_klient=model)
    indlaes(api, NY, "COBOL")

    data = match(api, opgave(api), "ml").get_json()

    assert data["metode_leveret"] == "ml"
    assert model.beskeder == []


def test_ml_v2_bruger_v2(monkeypatch, forbindelse):
    api = app(monkeypatch, v3_klient=FalskV3(), llm=FalskLLM())
    indlaes(api, NY, "COBOL")

    data = match(api, opgave(api), "ml+v2").get_json()

    assert data["metode_leveret"] == "ml+v2"
    assert data["kandidater"][0]["trin2_score"] is None


def test_uden_metode_bruges_v2_naar_den_er_slaaet_til(monkeypatch, forbindelse):
    api = app(monkeypatch, llm=FalskLLM())
    indlaes(api, NY, "COBOL")

    data = match(api, opgave(api)).get_json()

    assert (data["metode_oensket"], data["metode_leveret"], data["metode_aarsag"]) == (
        "ml+v2",
        "ml+v2",
        "",
    )


def test_ukendt_metode_giver_400(monkeypatch, forbindelse):
    api = app(monkeypatch)

    svar = match(api, opgave(api), "v4")

    assert svar.status_code == 400


@pytest.mark.parametrize(
    "krop",
    [[], 5, {"metode": 5}, {"metode": ""}, {"metode": ["ml"]}, {"metode": "ML"}],
    ids=["liste", "tal", "metode som tal", "tom metode", "metode som liste", "store bogstaver"],
)
def test_forkert_krop_til_match_giver_400_uden_ny_liste(monkeypatch, forbindelse, krop):
    model = FalskV3()
    api = app(monkeypatch, v3_klient=model)
    indlaes(api, NY, "COBOL")
    opgave_id = opgave(api)

    svar = api.post(f"/opgaver/{opgave_id}/match", json=krop, headers=SEARCHER)

    assert svar.status_code == 400
    assert model.beskeder == []
    # Afvisningen må ikke have lavet en liste, så det næste gyldige kald laver en ny (201).
    assert match(api, opgave_id).status_code == 201


def test_framelding_efter_v3_stopper_godkendelsen(monkeypatch, forbindelse):
    api = app(monkeypatch, v3_klient=FalskV3())
    konsulent = indlaes(api, ERFAREN, "COBOL")
    data = match(api, opgave(api), "ml+v3").get_json()
    api.patch(f"/konsulenter/{konsulent}/status", json={"status": "inaktiv"}, headers=SEARCHER)

    svar = api.post(f"/shortlister/{data['shortlist_id']}/godkend", headers=SEARCHER)

    assert svar.status_code == 409


def test_aaben_ml_liste_returneres_uaendret_ved_v3_valg(monkeypatch, forbindelse):
    model = FalskV3()
    api = app(monkeypatch, v3_klient=model)
    indlaes(api, NY, "COBOL")
    opgave_id = opgave(api)
    match(api, opgave_id, "ml")

    svar = match(api, opgave_id, "ml+v3")

    data = svar.get_json()
    assert svar.status_code == 200
    assert data["metode_leveret"] == "ml"
    assert "allerede en åben shortlist" in data["metode_aarsag"]
    assert model.beskeder == []
