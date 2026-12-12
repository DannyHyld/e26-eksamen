"""API-tests af analyse-oversigten mod en rigtig MySQL. Syntetiske data."""

import pytest

from tests.api.conftest import BI_NOEGLE, SEARCHER_NOEGLE, bearer
from tests.api.test_match import afvis, ny_shortlist

pytestmark = pytest.mark.integration

BI = bearer(BI_NOEGLE)


def test_oversigten_taeller_profiler_shortlister_og_afvisninger(api, forbindelse):
    konsulenter, shortlist_id = ny_shortlist(api, "COBOL", "COBOL")
    afvis(api, shortlist_id, {"konsulent_id": konsulenter[0], "aarsag": "For lidt hands-on"})
    api.post(f"/shortlister/{shortlist_id}/godkend", headers=bearer(SEARCHER_NOEGLE))

    oversigt = api.get("/analyse/oversigt", headers=BI).get_json()

    assert oversigt["konsulenter"] == {"aktiv": 2, "inaktiv": 0, "frameldt": 0}
    assert oversigt["opgaver"] == 1
    assert oversigt["shortlister"] == {"aaben": 0, "godkendt": 1}
    assert oversigt["kandidater"] == {"foreslaaet": 0, "afvist": 1, "godkendt": 1}
    assert oversigt["afvisningsaarsager"] == [{"aarsag": "For lidt hands-on", "antal": 1}]
    [model] = oversigt["modelversioner"]
    assert model["model_version"].startswith("logreg-") and model["shortlister"] == 1
    assert oversigt["m1_median_minutter_til_godkendt_shortlist"] is not None


def test_tom_database_giver_nuller_og_ingen_m1(api, forbindelse):
    oversigt = api.get("/analyse/oversigt", headers=BI).get_json()

    assert oversigt["opgaver"] == 0
    assert oversigt["m1_median_minutter_til_godkendt_shortlist"] is None


def test_oversigten_kraever_noegle(api, forbindelse):
    assert api.get("/analyse/oversigt").status_code == 401


def test_searcher_maa_ogsaa_laese_oversigten(api, forbindelse):
    assert api.get("/analyse/oversigt", headers=bearer(SEARCHER_NOEGLE)).status_code == 200


def test_forkert_noegle_afvises(api, forbindelse):
    assert api.get("/analyse/oversigt", headers=bearer("forkert-noegle")).status_code == 401
