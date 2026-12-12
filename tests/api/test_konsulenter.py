"""API-tests af konsulent-endpoints mod en rigtig MySQL. Syntetiske data."""

from datetime import UTC, datetime

import pytest

from tests.api.conftest import BI_NOEGLE, SEARCHER_NOEGLE, bearer

pytestmark = pytest.mark.integration

SEARCHER = bearer(SEARCHER_NOEGLE)


def cv(tekst: str = "Syntetisk CV. Udvikler med COBOL i bank.", **ekstra) -> dict:
    data = {
        "cv_tekst": tekst,
        "kilde_reference": "syntetisk/cv/CONS-001.txt",
        "erfaringer": [
            {
                "rolle": "Udvikler",
                "rolle_aar": 6,
                "teknologi": "cobol",
                "teknologi_aar": 4,
                "branche": "Bank",
                "arbejdsform": "kodede",
            }
        ],
        "sprog": ["dansk"],
        "sikkerhedsgodkendt": False,
    }
    data.update(ekstra)
    return data


def audit(forbindelse) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT aktoer_id, handling, statuskode FROM audit_log ORDER BY id")
        raekker = list(cursor.fetchall())
    forbindelse.commit()
    return raekker


def test_nyt_cv_giver_201_og_en_aktiv_profil(api, forbindelse):
    svar = api.post("/konsulenter", json=cv(), headers=SEARCHER)

    assert svar.status_code == 201
    konsulent_id = svar.get_json()["konsulent_id"]
    [profil] = api.get("/konsulenter", headers=SEARCHER).get_json()["konsulenter"]
    assert profil["konsulent_id"] == konsulent_id
    assert profil["erfaringer"][0]["teknologi"] == "COBOL"


def test_samme_cv_igen_giver_200_og_samme_profil(api, forbindelse):
    foerste = api.post("/konsulenter", json=cv(), headers=SEARCHER).get_json()

    anden = api.post(
        "/konsulenter", json=cv("  syntetisk CV.  Udvikler med COBOL i bank. "), headers=SEARCHER
    )

    assert anden.status_code == 200
    assert anden.get_json() == foerste
    assert len(api.get("/konsulenter", headers=SEARCHER).get_json()["konsulenter"]) == 1


def test_persondata_i_cv_gemmes_ikke_og_vises_ikke(api, forbindelse):
    api.post(
        "/konsulenter", json=cv(navn="Syntetisk Navn", email="x@eksempel.dk"), headers=SEARCHER
    )

    svar = api.get("/konsulenter", headers=SEARCHER).get_data(as_text=True)

    assert "Syntetisk Navn" not in svar
    assert "x@eksempel.dk" not in svar


def test_ugyldigt_cv_giver_400(api, forbindelse):
    svar = api.post("/konsulenter", json=cv(erfaringer=[]), headers=SEARCHER)

    assert svar.status_code == 400


def test_kald_uden_noegle_afvises_og_logges(api, forbindelse):
    svar = api.post("/konsulenter", json=cv())

    assert svar.status_code == 401
    assert audit(forbindelse) == [("ukendt", "POST /konsulenter", 401)]


def test_bi_laeser_maa_ikke_indlaese_cv(api, forbindelse):
    assert api.post("/konsulenter", json=cv(), headers=bearer(BI_NOEGLE)).status_code == 403


def test_inaktiv_profil_forsvinder_fra_listen_og_kaldet_logges(api, forbindelse):
    konsulent_id = api.post("/konsulenter", json=cv(), headers=SEARCHER).get_json()["konsulent_id"]

    svar = api.patch(
        f"/konsulenter/{konsulent_id}/status", json={"status": "inaktiv"}, headers=SEARCHER
    )

    assert svar.status_code == 200
    assert svar.get_json()["status"] == "inaktiv"
    assert api.get("/konsulenter", headers=SEARCHER).get_json()["konsulenter"] == []
    assert ("searcher", "PATCH /konsulenter/<uuid:konsulent_id>/status", 200) in audit(forbindelse)


def test_frameldt_profil_kan_ikke_genaktiveres_via_api(api, forbindelse):
    konsulent_id = api.post("/konsulenter", json=cv(), headers=SEARCHER).get_json()["konsulent_id"]
    adresse = f"/konsulenter/{konsulent_id}/status"
    api.patch(adresse, json={"status": "frameldt"}, headers=SEARCHER)

    svar = api.patch(adresse, json={"status": "aktiv"}, headers=SEARCHER)

    assert svar.status_code == 422
    assert svar.get_json()["fejl"] == "ProfilFrameldtFejl"


def test_ukendt_profil_giver_404(api, forbindelse):
    svar = api.patch(
        "/konsulenter/00000000-0000-4000-8000-000000000000/status",
        json={"status": "inaktiv"},
        headers=SEARCHER,
    )

    assert svar.status_code == 404


def test_ukendt_status_giver_400(api, forbindelse):
    konsulent_id = api.post("/konsulenter", json=cv(), headers=SEARCHER).get_json()["konsulent_id"]

    svar = api.patch(
        f"/konsulenter/{konsulent_id}/status", json={"status": "pause"}, headers=SEARCHER
    )

    assert svar.status_code == 400


def test_cv_med_kun_tekst_faar_erfaringerne_trukket_ud(api, forbindelse):
    data = {
        "cv_tekst": "Testkonsulent 017\n\nCOBOL-programmør i banksektoren. Skrev COBOL i seks år.",
        "kilde_reference": "mappe/CONS-017.txt",
    }

    svar = api.post("/konsulenter", json=data, headers=SEARCHER)

    assert svar.status_code == 201
    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT rolle, teknologi, arbejdsform FROM kompetenceerfaringer")
        erfaringer = list(cursor.fetchall())
    forbindelse.commit()
    assert erfaringer == [("udvikler", "COBOL", "kodede")]


def test_cv_med_kun_tekst_uden_teknologier_giver_400(api, forbindelse):
    data = {"cv_tekst": "Glad og samarbejdsvillig.", "kilde_reference": "mappe/CONS-018.txt"}

    assert api.post("/konsulenter", json=data, headers=SEARCHER).status_code == 400


FALSK_CV = (
    "Testkonsulent 017 | konsulent017@example.com | +45 00 00 00 17\n\n"
    "COBOL-programmør i banksektoren. Testkonsulent 017 skrev COBOL i seks år."
)


def tekst_cv(tekst: str = FALSK_CV) -> dict:
    return {"cv_tekst": tekst, "kilde_reference": "mappe/CONS-017.txt"}


def test_falske_personoplysninger_ender_ikke_i_audit_log(api, forbindelse):
    api.post("/konsulenter", json=tekst_cv(), headers=SEARCHER)

    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT * FROM audit_log")
        alt = str(list(cursor.fetchall()))
    forbindelse.commit()
    for spor in ("Testkonsulent", "example.com", "+45 00"):
        assert spor not in alt


def test_fejlsvar_gentager_ikke_cv_teksten(api, forbindelse):
    tekst = "Testkonsulent 018\n\nGlad og samarbejdsvillig."

    svar = api.post("/konsulenter", json=tekst_cv(tekst), headers=SEARCHER)

    assert svar.status_code == 400
    assert "Testkonsulent" not in svar.get_data(as_text=True)
    assert "samarbejdsvillig" not in svar.get_data(as_text=True)


@pytest.mark.parametrize(
    "data",
    [
        {"cv_tekst": 42, "kilde_reference": "mappe/CONS-017.txt"},
        {"cv_tekst": FALSK_CV},
        {"cv_tekst": "COBOL " * 20_000, "kilde_reference": "mappe/CONS-017.txt"},
    ],
    ids=["tekst som tal", "uden reference", "for lang tekst"],
)
def test_ugyldigt_tekst_cv_giver_400(api, forbindelse, data):
    assert api.post("/konsulenter", json=data, headers=SEARCHER).status_code == 400


def test_samme_tekst_cv_to_gange_giver_201_og_saa_200(api, forbindelse):
    foerste = api.post("/konsulenter", json=tekst_cv(), headers=SEARCHER)
    anden = api.post("/konsulenter", json=tekst_cv(), headers=SEARCHER)

    assert (foerste.status_code, anden.status_code) == (201, 200)
    assert foerste.get_json()["konsulent_id"] == anden.get_json()["konsulent_id"]


def test_aar_i_et_tekst_cv_regnes_ud_fra_appens_ur(app, api, forbindelse):
    app.config["UR"] = lambda: datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    data = {"cv_tekst": "Udvikler. Har skrevet Java siden 2019.", "kilde_reference": "mappe/X.txt"}

    api.post("/konsulenter", json=data, headers=SEARCHER)

    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT teknologi_aar FROM kompetenceerfaringer")
        aar = list(cursor.fetchall())
    forbindelse.commit()
    assert aar == [(7,)]
