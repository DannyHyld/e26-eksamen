"""API-tests af CORS. Ingen database: kun headers på /health og preflight."""

import pytest

from api.app import create_app


@pytest.fixture
def klient_med_cors(monkeypatch):
    monkeypatch.setenv(
        "CORS_TILLADTE_OPRINDELSER", "https://eksempel.lovable.app,https://*.lovableproject.com"
    )
    app = create_app()
    app.config["AUDIT_AKTIV"] = False
    return app.test_client()


@pytest.mark.parametrize(
    "oprindelse", ["https://eksempel.lovable.app", "https://abc123.lovableproject.com"]
)
def test_tilladt_oprindelse_faar_cors_headers(klient_med_cors, oprindelse):
    svar = klient_med_cors.get("/health", headers={"Origin": oprindelse})

    assert svar.headers["Access-Control-Allow-Origin"] == oprindelse
    assert "Authorization" in svar.headers["Access-Control-Allow-Headers"]


def test_ukendt_oprindelse_faar_ingen_cors_headers(klient_med_cors):
    svar = klient_med_cors.get("/health", headers={"Origin": "https://ond.example.com"})

    assert "Access-Control-Allow-Origin" not in svar.headers


def test_preflight_kraever_ikke_noegle_og_giver_headers(klient_med_cors):
    svar = klient_med_cors.options(
        "/konsulenter",
        headers={
            "Origin": "https://eksempel.lovable.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )

    assert svar.status_code == 200
    assert svar.headers["Access-Control-Allow-Origin"] == "https://eksempel.lovable.app"


def test_uden_variablen_sendes_ingen_cors_headers(monkeypatch):
    monkeypatch.delenv("CORS_TILLADTE_OPRINDELSER", raising=False)
    klient = create_app().test_client()

    svar = klient.get("/health", headers={"Origin": "https://eksempel.lovable.app"})

    assert "Access-Control-Allow-Origin" not in svar.headers


def test_vary_saettes_ogsaa_for_ukendte_oprindelser(klient_med_cors):
    svar = klient_med_cors.get("/health", headers={"Origin": "https://ond.example.com"})

    assert "Origin" in svar.headers.get("Vary", "")


def test_interfacet_maa_laese_retry_after(klient_med_cors):
    svar = klient_med_cors.get("/health", headers={"Origin": "https://eksempel.lovable.app"})

    assert svar.headers["Access-Control-Expose-Headers"] == "Retry-After"
