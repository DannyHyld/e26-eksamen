"""API-tests af /ready. Databasen erstattes af en attrap, så testene ikke kræver MySQL."""

import api.health
from api.app import create_app


class AttrapCursor:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql):
        assert sql == "SELECT 1"


class AttrapForbindelse:
    lukket = False

    def cursor(self):
        return AttrapCursor()

    def close(self):
        self.lukket = True


def test_ready_svarer_klar_naar_databasen_svarer(monkeypatch):
    forbindelse = AttrapForbindelse()
    monkeypatch.setattr(api.health, "connect", lambda: forbindelse)

    svar = create_app().test_client().get("/ready")

    assert svar.status_code == 200
    assert svar.get_json() == {"status": "klar"}
    assert forbindelse.lukket


def test_ready_svarer_503_uden_detaljer_naar_databasen_mangler(monkeypatch):
    def fejler():
        raise ConnectionError("db.intern:3306 afviste brugeren app")

    monkeypatch.setattr(api.health, "connect", fejler)

    svar = create_app().test_client().get("/ready")

    assert svar.status_code == 503
    assert svar.get_json() == {"status": "ikke klar"}
    assert "db.intern" not in svar.get_data(as_text=True)


def test_health_roerer_ikke_databasen(monkeypatch):
    def maa_ikke_kaldes():
        raise AssertionError("/health må ikke kalde databasen")

    monkeypatch.setattr(api.health, "connect", maa_ikke_kaldes)

    assert create_app().test_client().get("/health").status_code == 200
