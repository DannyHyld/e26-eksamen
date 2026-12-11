"""Audit-log: hvem gjorde hvad, på hvilken ressource, og hvordan gik det.

Alle kald til beskyttede ruter logges, også dem, der blev afvist med 401 eller 403. Der logges
aldrig persondata eller nøgler, kun rollen, ruten, ID'et og statuskoden (rapportens afsnit 4.7).
"""

from flask import Flask, Response, current_app, g, request

from api.db import db

ROLLE_UKENDT = "ukendt"


def registrer_audit(app: Flask) -> None:
    @app.after_request
    def skriv_audit(svar: Response) -> Response:
        # AUDIT_AKTIV kan slås fra i de API-tests, der ikke har en database.
        if not g.get("beskyttet") or not current_app.config.get("AUDIT_AKTIV", True):
            return svar
        # Rutens skabelon, fx "PATCH /konsulenter/<uuid:konsulent_id>/status", ikke den
        # konkrete adresse. Så havner der aldrig data fra adressen i handlingen.
        rute = request.url_rule.rule if request.url_rule else request.path
        ressource_type, ressource_id = g.get("ressource", ("", None))
        try:
            forbindelse = db()
            with forbindelse.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO audit_log (aktoer_id, handling, ressource_type, ressource_id,"
                    " statuskode) VALUES (%s, %s, %s, %s, %s)",
                    (
                        g.get("rolle", ROLLE_UKENDT),
                        f"{request.method} {rute}"[:60],
                        ressource_type,
                        None if ressource_id is None else str(ressource_id),
                        svar.status_code,
                    ),
                )
            forbindelse.commit()
        except Exception:
            # En fejl i loggen må ikke vælte svaret til brugeren, men driften skal se den.
            app.logger.exception("Kunne ikke skrive til audit_log")
        return svar
