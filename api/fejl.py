"""Oversætter fejl til HTTP-svar ét sted.

Domænet kaster domænefejl uden at kende HTTP. Her bestemmes statuskoden, så alle ruter
svarer ens, og ingen route selv skal huske tabel 4.3 i rapporten.
"""

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from application.fejl import IkkeFundetFejl, IngenEgnedeKandidaterFejl
from domain import fejl

# 409: handlingen strider mod listens nuværende tilstand. 404: det, man peger på, findes ikke.
# Øvrige domænefejl giver 422: forespørgslen er forstået, men bryder en forretningsregel.
STATUSKODER: dict[type[fejl.DomaeneFejl], int] = {
    fejl.ShortlistFuldFejl: 409,
    fejl.DubletKandidatFejl: 409,
    fejl.AlleredeGodkendtFejl: 409,
    fejl.InaktivKandidatFejl: 409,
    fejl.KonfliktVedOpdatering: 409,
    fejl.KandidatIkkePaaShortlistFejl: 404,
    fejl.InaktivProfilFejl: 422,
    fejl.ManglendeSkalKravFejl: 422,
    fejl.TomShortlistFejl: 422,
    fejl.ManglendeAfvisningsAarsagFejl: 422,
    fejl.ProfilFrameldtFejl: 422,
    fejl.OpbevaringsfristIkkeUdloebetFejl: 422,
}


def _svar(statuskode: int, navn: str, besked: str):
    svar = jsonify(fejl=navn, besked=besked)
    svar.status_code = statuskode
    return svar


def registrer_fejlhaandtering(app: Flask) -> None:
    @app.errorhandler(fejl.DomaeneFejl)
    def domaenefejl(e: fejl.DomaeneFejl):
        return _svar(STATUSKODER.get(type(e), 422), type(e).__name__, str(e))

    @app.errorhandler(IkkeFundetFejl)
    def ikke_fundet(e: IkkeFundetFejl):
        return _svar(404, "IkkeFundet", str(e))

    @app.errorhandler(IngenEgnedeKandidaterFejl)
    def ingen_kandidater(e: IngenEgnedeKandidaterFejl):
        return _svar(422, "IngenEgnedeKandidater", str(e))

    @app.errorhandler(ValueError)
    def ugyldig_vaerdi(e: ValueError):
        # Value objects kaster ValueError ved ugyldige værdier, fx en score over 100.
        return _svar(400, "UgyldigVaerdi", str(e))

    @app.errorhandler(HTTPException)
    def http_fejl(e: HTTPException):
        # Flasks egne fejl som 404 og 405 svarer også i JSON i stedet for HTML.
        return _svar(e.code or 500, type(e).__name__, e.description or "")

    @app.errorhandler(Exception)
    def uventet_fejl(e: Exception):
        # Detaljerne logges til drift, men sendes aldrig til klienten, så interne stier,
        # SQL eller data ikke lækker.
        app.logger.exception("Uventet fejl")
        return _svar(500, "InternFejl", "Der skete en uventet fejl")
