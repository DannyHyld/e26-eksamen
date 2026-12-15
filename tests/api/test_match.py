"""API-tests af opgaver, match og shortlister mod en rigtig MySQL. Syntetiske data."""

import json
import re

import pytest

from api.app import create_app
from domain.match.value_objects import MatchScore
from infrastructure.llm.kandidat_vurdering import standard_prompt
from tests.api.conftest import BI_NOEGLE, SEARCHER_NOEGLE, bearer

pytestmark = pytest.mark.integration

SEARCHER = bearer(SEARCHER_NOEGLE)
UKENDT_ID = "00000000-0000-4000-8000-000000000000"


def indlaes(api, tekst: str, teknologi: str) -> str:
    erfaring = {
        "rolle": "Udvikler",
        "rolle_aar": 6,
        "teknologi": teknologi,
        "teknologi_aar": 4,
        "branche": "Bank",
        "arbejdsform": "kodede",
    }
    data = {
        "cv_tekst": tekst,
        "kilde_reference": f"syntetisk/cv/{tekst}.txt",
        "erfaringer": [erfaring],
        "sprog": ["dansk"],
        "sikkerhedsgodkendt": True,
    }
    return api.post("/konsulenter", json=data, headers=SEARCHER).get_json()["konsulent_id"]


def opgave_data(**aendringer) -> dict:
    data = {
        "titel": "Mainframe-migrering i bank",
        "oensket_rolle": "Udvikler",
        "branche": "Bank",
        "skal_krav": [{"type": "teknologi", "vaerdi": "COBOL"}],
        "boer_krav": ["DB2"],
    }
    data.update(aendringer)
    return data


def opret_opgave(api, **aendringer) -> str:
    svar = api.post("/opgaver", json=opgave_data(**aendringer), headers=SEARCHER)
    assert svar.status_code == 201
    return svar.get_json()["opgave_id"]


def match(api, opgave_id: str):
    return api.post(f"/opgaver/{opgave_id}/match", headers=SEARCHER)


def ny_shortlist(api, *teknologier: str) -> tuple[list[str], str]:
    konsulenter = [indlaes(api, f"cv-{i}", t) for i, t in enumerate(teknologier)]
    return konsulenter, match(api, opret_opgave(api)).get_json()["shortlist_id"]


def afvis(api, shortlist_id: str, data: dict):
    return api.post(f"/shortlister/{shortlist_id}/afvis", json=data, headers=SEARCHER)


def godkend(api, shortlist_id: str):
    return api.post(f"/shortlister/{shortlist_id}/godkend", headers=SEARCHER)


def raekker(forbindelse, sql: str) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql)
        resultat = list(cursor.fetchall())
    forbindelse.commit()
    return resultat


def haendelsestyper(forbindelse) -> list[str]:
    return [r[0] for r in raekker(forbindelse, "SELECT haendelsestype FROM domaenehaendelser")]


# Opgaver


@pytest.mark.parametrize(
    "aendring",
    [
        {"skal_krav": [{"type": "farve", "vaerdi": "blaa"}]},
        {"titel": ""},
        {"titel": "x" * 121},
        {"oensket_rolle": "  "},
        {"branche": "x" * 61},
        {"boer_krav": "DB2"},
        {"beskrivelse": 5},
        {"beskrivelse": ["COBOL"]},
        {"beskrivelse": "x" * 10_001},
    ],
    ids=[
        "ukendt kravtype",
        "tom titel",
        "lang titel",
        "tom rolle",
        "lang branche",
        "boer ikke liste",
        "beskrivelse som tal",
        "beskrivelse som liste",
        "lang beskrivelse",
    ],
)
def test_ugyldig_opgave_giver_400(api, forbindelse, aendring):
    assert api.post("/opgaver", json=opgave_data(**aendring), headers=SEARCHER).status_code == 400


def test_beskrivelse_paa_10000_tegn_accepteres(api, forbindelse):
    data = opgave_data(beskrivelse="x" * 10_000)
    assert api.post("/opgaver", json=data, headers=SEARCHER).status_code == 201


def test_opgave_uden_json_giver_400(api, forbindelse):
    assert api.post("/opgaver", data="ikke json", headers=SEARCHER).status_code == 400


# Adgang

RUTER = [
    ("post", "/opgaver"),
    ("post", f"/opgaver/{UKENDT_ID}/match"),
    ("get", f"/shortlister/{UKENDT_ID}"),
    ("post", f"/shortlister/{UKENDT_ID}/godkend"),
    ("post", f"/shortlister/{UKENDT_ID}/afvis"),
]


@pytest.mark.parametrize(("metode", "adresse"), RUTER)
def test_alle_nye_ruter_kraever_noegle(api, forbindelse, metode, adresse):
    assert getattr(api, metode)(adresse, json={}).status_code == 401


@pytest.mark.parametrize(("metode", "adresse"), RUTER)
def test_bi_laeser_har_ikke_adgang_til_nye_ruter(api, forbindelse, metode, adresse):
    assert getattr(api, metode)(adresse, json={}, headers=bearer(BI_NOEGLE)).status_code == 403


# Match


def test_match_giver_kun_kandidater_med_skal_krav_og_gemmer_haendelserne(api, forbindelse):
    cobol = indlaes(api, "cv-cobol", "COBOL")
    indlaes(api, "cv-java", "Java")

    svar = match(api, opret_opgave(api))

    assert svar.status_code == 201
    [kandidat] = svar.get_json()["kandidater"]
    assert kandidat["konsulent_id"] == cobol
    assert kandidat["model_version"] == "logreg-v2"
    assert kandidat["aarsager"] and any("cobol" in a.lower() for a in kandidat["aarsager"])
    assert haendelsestyper(forbindelse)[-2:] == ["ShortlistOprettet", "MatchRangeringUdfoert"]


def test_inaktiv_profil_kommer_ikke_med_i_et_match(api, forbindelse):
    aktiv = indlaes(api, "cv-aktiv", "COBOL")
    inaktiv = indlaes(api, "cv-inaktiv", "COBOL")
    api.patch(f"/konsulenter/{inaktiv}/status", json={"status": "inaktiv"}, headers=SEARCHER)

    kandidater = match(api, opret_opgave(api)).get_json()["kandidater"]

    assert [k["konsulent_id"] for k in kandidater] == [aktiv]


def test_match_to_gange_giver_200_samme_shortlist_og_ingen_nye_haendelser(api, forbindelse):
    indlaes(api, "cv-cobol", "COBOL")
    opgave_id = opret_opgave(api)
    foerste = match(api, opgave_id).get_json()

    anden = match(api, opgave_id)

    assert anden.status_code == 200
    assert anden.get_json()["shortlist_id"] == foerste["shortlist_id"]
    assert haendelsestyper(forbindelse).count("ShortlistOprettet") == 1


def test_match_uden_egnede_kandidater_giver_422_og_ingen_shortlist(api, forbindelse):
    indlaes(api, "cv-java", "Java")

    svar = match(api, opret_opgave(api))

    assert svar.status_code == 422
    assert svar.get_json()["fejl"] == "IngenEgnedeKandidater"
    assert raekker(forbindelse, "SELECT COUNT(*) FROM shortlister") == [(0,)]


def test_match_efter_godkendelse_giver_en_ny_shortlist(api, forbindelse):
    # Bevidst valg: en godkendt shortlist er historik, så et nyt match laver en ny liste.
    indlaes(api, "cv-cobol", "COBOL")
    opgave_id = opret_opgave(api)
    foerste = match(api, opgave_id).get_json()["shortlist_id"]
    godkend(api, foerste)

    ny = match(api, opgave_id)

    assert ny.status_code == 201
    assert ny.get_json()["shortlist_id"] != foerste


def test_match_paa_ukendt_opgave_giver_404(api, forbindelse):
    assert match(api, UKENDT_ID).status_code == 404


# Visning


def test_shortlist_kan_vises(api, forbindelse):
    _, shortlist_id = ny_shortlist(api, "COBOL")

    svar = api.get(f"/shortlister/{shortlist_id}", headers=SEARCHER)

    assert svar.status_code == 200
    assert svar.get_json()["status"] == "aaben"


def test_ukendt_shortlist_giver_404(api, forbindelse):
    assert api.get(f"/shortlister/{UKENDT_ID}", headers=SEARCHER).status_code == 404
    assert godkend(api, UKENDT_ID).status_code == 404


# Afvisning og godkendelse


def test_afvis_og_godkend_gennem_api_og_anden_godkendelse_giver_409(api, forbindelse):
    (a, b), shortlist_id = ny_shortlist(api, "COBOL", "COBOL")

    afvist = afvis(api, shortlist_id, {"konsulent_id": b, "aarsag": "Forkert branche"})
    godkendt = godkend(api, shortlist_id)
    igen = godkend(api, shortlist_id)

    assert afvist.status_code == 200
    assert godkendt.status_code == 200
    beslutninger = {k["konsulent_id"]: k["beslutning"] for k in godkendt.get_json()["kandidater"]}
    assert beslutninger == {a: "godkendt", b: "afvist"}
    assert godkendt.get_json()["godkendt_af"] == "searcher"
    assert igen.status_code == 409
    assert igen.get_json()["fejl"] == "AlleredeGodkendtFejl"


def test_samme_afvisning_to_gange_giver_200_og_kun_en_haendelse(api, forbindelse):
    (konsulent,), shortlist_id = ny_shortlist(api, "COBOL")
    data = {"konsulent_id": konsulent, "aarsag": "Forkert branche"}

    foerste = afvis(api, shortlist_id, data)
    anden = afvis(api, shortlist_id, data)

    assert (foerste.status_code, anden.status_code) == (200, 200)
    assert haendelsestyper(forbindelse).count("KandidatAfvist") == 1


@pytest.mark.parametrize(
    ("data", "statuskode"),
    [
        ({"aarsag": "Forkert rolle"}, 400),
        ({"konsulent_id": "ikke-et-id", "aarsag": "Forkert rolle"}, 400),
        ({"konsulent_id": 42, "aarsag": "Forkert rolle"}, 400),
        ({"konsulent_id": UKENDT_ID, "aarsag": "Forkert rolle"}, 404),
        ({"konsulent_id": UKENDT_ID, "aarsag": "x" * 256}, 400),
    ],
    ids=["mangler id", "ugyldigt id", "id som tal", "ukendt kandidat", "lang aarsag"],
)
def test_ugyldig_afvisning_giver_fejlkode(api, forbindelse, data, statuskode):
    _, shortlist_id = ny_shortlist(api, "COBOL")

    assert afvis(api, shortlist_id, data).status_code == statuskode


@pytest.mark.parametrize("aarsag", [" ", None, 42], ids=["blank", "mangler", "tal"])
def test_afvisning_uden_aarsag_giver_422(api, forbindelse, aarsag):
    (konsulent,), shortlist_id = ny_shortlist(api, "COBOL")
    data = {"konsulent_id": konsulent}
    if aarsag is not None:
        data["aarsag"] = aarsag

    svar = afvis(api, shortlist_id, data)

    assert svar.status_code == 422
    assert svar.get_json()["fejl"] == "ManglendeAfvisningsAarsagFejl"


def test_afvisning_paa_godkendt_shortlist_giver_409(api, forbindelse):
    (konsulent,), shortlist_id = ny_shortlist(api, "COBOL")
    godkend(api, shortlist_id)

    svar = afvis(api, shortlist_id, {"konsulent_id": konsulent, "aarsag": "Fortrudt"})

    assert svar.status_code == 409


def test_kandidat_der_er_blevet_inaktiv_stopper_godkendelsen(api, forbindelse):
    (konsulent,), shortlist_id = ny_shortlist(api, "COBOL")
    api.patch(f"/konsulenter/{konsulent}/status", json={"status": "inaktiv"}, headers=SEARCHER)

    svar = godkend(api, shortlist_id)

    assert svar.status_code == 409
    assert svar.get_json()["fejl"] == "InaktivKandidatFejl"


def test_shortlist_hvor_alle_er_afvist_kan_ikke_godkendes(api, forbindelse):
    (konsulent,), shortlist_id = ny_shortlist(api, "COBOL")
    afvis(api, shortlist_id, {"konsulent_id": konsulent, "aarsag": "Forkert branche"})

    svar = godkend(api, shortlist_id)

    assert svar.status_code == 422
    assert svar.get_json()["fejl"] == "TomShortlistFejl"


# Audit-log


def test_match_og_godkendelse_skrives_i_audit_loggen(api, forbindelse):
    _, shortlist_id = ny_shortlist(api, "COBOL")
    godkend(api, shortlist_id)

    log = raekker(forbindelse, "SELECT aktoer_id, handling, statuskode FROM audit_log")

    assert ("searcher", "POST /opgaver/<uuid:opgave_id>/match", 201) in log
    assert ("searcher", "POST /shortlister/<uuid:shortlist_id>/godkend", 200) in log


class FastScorer:
    """Stub af MatchScorerPort, så testen ikke afhænger af den trænede model."""

    model_version = "stub-v1"

    def score(self, kravprofil, profil):
        return MatchScore(
            score=42.0, model_version=self.model_version, aarsager=("Fast testscore",)
        )


def test_match_bruger_den_scorer_appen_er_lavet_med(monkeypatch, forbindelse):
    monkeypatch.setenv("API_NOEGLE_SEARCHER", SEARCHER_NOEGLE)
    klient = create_app(match_scorer=FastScorer()).test_client()
    indlaes(klient, "cv-cobol", "COBOL")

    [kandidat] = match(klient, opret_opgave(klient)).get_json()["kandidater"]

    assert kandidat["model_version"] == "stub-v1"
    assert kandidat["aarsager"] == ["Fast testscore"]


class FalskLLM:
    """Falsk LLM til trin 2: vælger den første kandidat i beskeden med en fast begrundelse."""

    model_version = "falsk-llm"

    def svar(self, system, besked):
        etiket = re.search(r'<kandidat id="(K\d+)">', besked).group(1)
        valgt = {
            "kandidat": etiket,
            "begrundelse": "Har selv kodet COBOL.",
            "spoergsmaal": "Hvor meget CICS har du brugt?",
        }
        return json.dumps({"valgte": [valgt]})


def test_match_med_trin_2_bruger_llm_ens_valg_begrundelse_og_spoergsmaal(monkeypatch, forbindelse):
    monkeypatch.setenv("API_NOEGLE_SEARCHER", SEARCHER_NOEGLE)
    klient = create_app(llm_klient=FalskLLM()).test_client()
    indlaes(klient, "cv-cobol", "COBOL")

    [kandidat] = match(klient, opret_opgave(klient)).get_json()["kandidater"]

    assert kandidat["aarsager"][:2] == [
        "Har selv kodet COBOL.",
        "Spørg: Hvor meget CICS har du brugt?",
    ]
    # Promptens version kommer med, så shortlisten kan spores til den prompt, der lavede den.
    assert kandidat["model_version"] == "logreg-v2+falsk-llm/" + standard_prompt().version
