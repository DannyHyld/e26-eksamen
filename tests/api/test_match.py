"""API-tests af opgaver, match og shortlister mod en rigtig MySQL. Syntetiske data."""

import pytest

from tests.api.conftest import BI_NOEGLE, SEARCHER_NOEGLE, bearer

pytestmark = pytest.mark.integration

SEARCHER = bearer(SEARCHER_NOEGLE)


def indlaes(api, tekst: str, teknologi: str) -> str:
    svar = api.post(
        "/konsulenter",
        json={
            "cv_tekst": tekst,
            "kilde_reference": f"syntetisk/cv/{tekst}.txt",
            "erfaringer": [
                {
                    "rolle": "Udvikler",
                    "rolle_aar": 6,
                    "teknologi": teknologi,
                    "teknologi_aar": 4,
                    "branche": "Bank",
                    "arbejdsform": "kodede",
                }
            ],
            "sprog": ["dansk"],
            "sikkerhedsgodkendt": True,
        },
        headers=SEARCHER,
    )
    return svar.get_json()["konsulent_id"]


def opret_opgave(api, **aendringer) -> str:
    data = {
        "titel": "Mainframe-migrering i bank",
        "oensket_rolle": "Udvikler",
        "branche": "Bank",
        "skal_krav": [{"type": "teknologi", "vaerdi": "COBOL"}],
        "boer_krav": ["DB2"],
    }
    data.update(aendringer)
    svar = api.post("/opgaver", json=data, headers=SEARCHER)
    assert svar.status_code == 201
    return svar.get_json()["opgave_id"]


def match(api, opgave_id: str):
    return api.post(f"/opgaver/{opgave_id}/match", headers=SEARCHER)


def haendelsestyper(forbindelse) -> list[str]:
    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT haendelsestype FROM domaenehaendelser ORDER BY id")
        typer = [r[0] for r in cursor.fetchall()]
    forbindelse.commit()
    return typer


def test_ugyldig_opgave_giver_400(api, forbindelse):
    svar = api.post(
        "/opgaver",
        json={
            "titel": "Opgave",
            "oensket_rolle": "Udvikler",
            "branche": "Bank",
            "skal_krav": [{"type": "farve", "vaerdi": "blaa"}],
        },
        headers=SEARCHER,
    )

    assert svar.status_code == 400


def test_bi_laeser_maa_ikke_oprette_opgaver(api, forbindelse):
    assert api.post("/opgaver", json={}, headers=bearer(BI_NOEGLE)).status_code == 403


def test_match_giver_kun_kandidater_med_skal_krav_og_gemmer_haendelserne(api, forbindelse):
    cobol = indlaes(api, "cv-cobol", "COBOL")
    indlaes(api, "cv-java", "Java")
    opgave_id = opret_opgave(api)

    svar = match(api, opgave_id)

    assert svar.status_code == 201
    [kandidat] = svar.get_json()["kandidater"]
    assert kandidat["konsulent_id"] == cobol
    assert kandidat["model_version"] == "noegleord-v1"
    assert "Fandt 'COBOL'" in kandidat["aarsager"]
    assert haendelsestyper(forbindelse)[-2:] == ["ShortlistOprettet", "MatchRangeringUdfoert"]


def test_match_to_gange_giver_200_og_samme_shortlist(api, forbindelse):
    indlaes(api, "cv-cobol", "COBOL")
    opgave_id = opret_opgave(api)
    foerste = match(api, opgave_id).get_json()

    anden = match(api, opgave_id)

    assert anden.status_code == 200
    assert anden.get_json()["shortlist_id"] == foerste["shortlist_id"]


def test_match_paa_ukendt_opgave_giver_404(api, forbindelse):
    assert match(api, "00000000-0000-4000-8000-000000000000").status_code == 404


def test_afvis_og_godkend_gennem_api(api, forbindelse):
    a = indlaes(api, "cv-a", "COBOL")
    b = indlaes(api, "cv-b", "COBOL")
    shortlist_id = match(api, opret_opgave(api)).get_json()["shortlist_id"]

    afvist = api.post(
        f"/shortlister/{shortlist_id}/afvis",
        json={"konsulent_id": b, "aarsag": "Forkert branche"},
        headers=SEARCHER,
    )
    godkendt = api.post(f"/shortlister/{shortlist_id}/godkend", headers=SEARCHER)
    igen = api.post(f"/shortlister/{shortlist_id}/godkend", headers=SEARCHER)

    assert afvist.status_code == 200
    assert godkendt.status_code == 200
    beslutninger = {k["konsulent_id"]: k["beslutning"] for k in godkendt.get_json()["kandidater"]}
    assert beslutninger == {a: "godkendt", b: "afvist"}
    assert godkendt.get_json()["godkendt_af"] == "searcher"
    assert igen.status_code == 409
    assert igen.get_json()["fejl"] == "AlleredeGodkendtFejl"


def test_afvisning_uden_aarsag_giver_422_og_ukendt_kandidat_404(api, forbindelse):
    konsulent = indlaes(api, "cv-a", "COBOL")
    shortlist_id = match(api, opret_opgave(api)).get_json()["shortlist_id"]
    adresse = f"/shortlister/{shortlist_id}/afvis"

    uden_aarsag = api.post(
        adresse, json={"konsulent_id": konsulent, "aarsag": " "}, headers=SEARCHER
    )
    ukendt = api.post(
        adresse,
        json={"konsulent_id": "00000000-0000-4000-8000-000000000000", "aarsag": "Forkert rolle"},
        headers=SEARCHER,
    )

    assert uden_aarsag.status_code == 422
    assert ukendt.status_code == 404


def test_kandidat_der_er_blevet_inaktiv_stopper_godkendelsen(api, forbindelse):
    konsulent = indlaes(api, "cv-a", "COBOL")
    shortlist_id = match(api, opret_opgave(api)).get_json()["shortlist_id"]
    api.patch(f"/konsulenter/{konsulent}/status", json={"status": "inaktiv"}, headers=SEARCHER)

    svar = api.post(f"/shortlister/{shortlist_id}/godkend", headers=SEARCHER)

    assert svar.status_code == 409
    assert svar.get_json()["fejl"] == "InaktivKandidatFejl"


def test_tom_shortlist_kan_ikke_godkendes(api, forbindelse):
    shortlist = match(api, opret_opgave(api)).get_json()

    svar = api.post(f"/shortlister/{shortlist['shortlist_id']}/godkend", headers=SEARCHER)

    assert shortlist["kandidater"] == []
    assert svar.status_code == 422
    assert svar.get_json()["fejl"] == "TomShortlistFejl"


def test_shortlist_kan_vises(api, forbindelse):
    indlaes(api, "cv-a", "COBOL")
    shortlist_id = match(api, opret_opgave(api)).get_json()["shortlist_id"]

    svar = api.get(f"/shortlister/{shortlist_id}", headers=SEARCHER)

    assert svar.status_code == 200
    assert svar.get_json()["status"] == "aaben"
