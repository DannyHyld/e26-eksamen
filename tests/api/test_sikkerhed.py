"""API-tests af nøgler og roller."""

import pytest

from tests.api.conftest import BI_NOEGLE, SEARCHER_NOEGLE, bearer


def test_searcher_med_rigtig_noegle_faar_adgang(klient):
    svar = klient.get("/test/kun-searcher", headers=bearer(SEARCHER_NOEGLE))

    assert svar.status_code == 200
    assert svar.get_json() == {"ok": True}


def test_kald_uden_noegle_afvises_med_401(klient):
    svar = klient.get("/test/kun-searcher")

    assert svar.status_code == 401
    assert svar.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header",
    ["Bearer forkert-noegle", f"Basic {SEARCHER_NOEGLE}", "Bearer ", SEARCHER_NOEGLE],
    ids=["forkert noegle", "forkert type", "tom noegle", "uden Bearer"],
)
def test_ugyldig_noegle_afvises_med_401(klient, header):
    svar = klient.get("/test/kun-searcher", headers={"Authorization": header})

    assert svar.status_code == 401


def test_gyldig_noegle_med_forkert_rolle_afvises_med_403(klient):
    svar = klient.get("/test/kun-searcher", headers=bearer(BI_NOEGLE))

    assert svar.status_code == 403


def test_rolle_uden_noegle_i_miljoeet_kan_ikke_logge_ind(klient, monkeypatch):
    # Uden nøgle i miljøet må en tom nøgle aldrig give adgang.
    monkeypatch.delenv("API_NOEGLE_SEARCHER")

    svar = klient.get("/test/kun-searcher", headers={"Authorization": "Bearer "})

    assert svar.status_code == 401


def test_svaret_viser_aldrig_noeglen(klient):
    svar = klient.get("/test/kun-searcher", headers=bearer("forkert-noegle"))

    assert SEARCHER_NOEGLE not in svar.get_data(as_text=True)
    assert "forkert-noegle" not in svar.get_data(as_text=True)
