"""API-tests af, at fejl giver de statuskoder, tabel 4.3 i rapporten lover."""

import pytest
from flask import Flask

from api.app import create_app
from domain import fejl

FORVENTET = [
    (fejl.ShortlistFuldFejl, 409),
    (fejl.DubletKandidatFejl, 409),
    (fejl.AlleredeGodkendtFejl, 409),
    (fejl.InaktivKandidatFejl, 409),
    (fejl.KonfliktVedOpdatering, 409),
    (fejl.KandidatIkkePaaShortlistFejl, 404),
    (fejl.InaktivProfilFejl, 422),
    (fejl.ManglendeSkalKravFejl, 422),
    (fejl.TomShortlistFejl, 422),
    (fejl.ManglendeAfvisningsAarsagFejl, 422),
    (fejl.ProfilFrameldtFejl, 422),
    (fejl.OpbevaringsfristIkkeUdloebetFejl, 422),
]


def app_der_kaster(undtagelse: Exception) -> Flask:
    app = create_app()

    @app.get("/test/fejl")
    def kast():
        raise undtagelse

    return app


@pytest.mark.parametrize(
    ("fejltype", "statuskode"), FORVENTET, ids=lambda v: getattr(v, "__name__", v)
)
def test_domaenefejl_giver_den_lovede_statuskode(fejltype, statuskode):
    svar = app_der_kaster(fejltype("syntetisk besked")).test_client().get("/test/fejl")

    assert svar.status_code == statuskode
    assert svar.get_json() == {"fejl": fejltype.__name__, "besked": "syntetisk besked"}


def test_alle_domaenefejl_har_en_statuskode():
    # Fanger en ny fejlklasse, som ingen har givet en statuskode.
    alle = set(fejl.DomaeneFejl.__subclasses__())

    assert alle == {fejltype for fejltype, _ in FORVENTET}


def test_ugyldig_vaerdi_giver_400():
    svar = (
        app_der_kaster(ValueError("MatchScore skal ligge mellem 0 og 100"))
        .test_client()
        .get("/test/fejl")
    )

    assert svar.status_code == 400
    assert svar.get_json()["fejl"] == "UgyldigVaerdi"


def test_uventet_fejl_giver_500_uden_detaljer():
    svar = app_der_kaster(RuntimeError("hemmelig intern sti")).test_client().get("/test/fejl")

    assert svar.status_code == 500
    assert "hemmelig" not in svar.get_data(as_text=True)


def test_ukendt_adresse_svarer_i_json():
    svar = create_app().test_client().get("/findes-ikke")

    assert svar.status_code == 404
    assert svar.get_json()["fejl"] == "NotFound"
