"""Fælles opsætning af API-testene.

Testene laver deres egne nøgler i miljøet, så de aldrig afhænger af nøglerne i .env.
En lille testrute gør det muligt at teste nøgler og fejl, før de rigtige endpoints findes.
"""

import pytest
from flask import Blueprint, jsonify

from api.app import create_app
from api.sikkerhed import kraev_rolle

SEARCHER_NOEGLE = "test-noegle-searcher-0123456789"
BI_NOEGLE = "test-noegle-bi-laeser-0123456789"

_test_bp = Blueprint("test", __name__)


@_test_bp.get("/test/kun-searcher")
@kraev_rolle("searcher")
def kun_searcher():
    return jsonify(ok=True)


@pytest.fixture(autouse=True)
def ingen_rigtig_llm(monkeypatch):
    # En lokal .env kan slå trin 2 til mod en rigtig udbyder. Testene må aldrig kalde den, så
    # trin 2 er slået fra, medmindre en test selv giver appen en falsk LLM.
    monkeypatch.setenv("LLM_UDBYDER", "ingen")


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("API_NOEGLE_SEARCHER", SEARCHER_NOEGLE)
    monkeypatch.setenv("API_NOEGLE_BI_LAESER", BI_NOEGLE)
    # Fast grænse, så en lav værdi i en lokal .env aldrig giver 429 i testene.
    monkeypatch.setenv("RATE_LIMIT_PR_MINUT", "120")
    app = create_app()
    # Testene af nøgler og fejl har ingen database, så audit-loggen er slået fra her.
    # Testene af endpoints slår den til igen og tjekker rækkerne i audit_log.
    app.config["AUDIT_AKTIV"] = False
    app.register_blueprint(_test_bp)
    return app


@pytest.fixture
def klient(app):
    return app.test_client()


@pytest.fixture
def api(app, forbindelse):
    """Klient til endpoint-testene mod MySQL. Databasen er klar, så audit-loggen er slået til."""
    app.config["AUDIT_AKTIV"] = True
    return app.test_client()


def bearer(noegle: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {noegle}"}
