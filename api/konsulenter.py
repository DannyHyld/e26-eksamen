"""Endpoints for konsulentprofiler. Ruterne oversætter kun mellem HTTP og use cases."""

from datetime import UTC, datetime
from uuid import UUID

from flask import Blueprint, current_app, g, jsonify, request

from api.db import db
from api.sikkerhed import kraev_rolle
from application.indtag.cv_indtag_service import CVIndtagService
from application.katalog.profilstatus import skift_status
from domain.katalog.value_objects import AnonymiseretProfil
from infrastructure.acl.cv_acl import oversaet_cv
from infrastructure.repositories.cv_kilde_repository import MySQLCVKildeRepository
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository

konsulenter_bp = Blueprint("konsulenter", __name__)


@konsulenter_bp.post("/konsulenter")
@kraev_rolle("searcher")
def indlaes_cv():
    ur = current_app.config["UR"]
    cv = oversaet_cv(_json(), ur().date())
    resultat = CVIndtagService(MySQLCVKildeRepository(db()), ur=ur).indlaes(cv)
    g.ressource = ("KonsulentProfil", resultat.konsulent_id)
    # I2: et CV, der allerede er indlæst, giver 200 med den eksisterende profil, ikke en fejl.
    # Så kan en klient trygt sende det samme CV igen efter en timeout.
    return jsonify(konsulent_id=str(resultat.konsulent_id)), 201 if resultat.ny else 200


@konsulenter_bp.get("/konsulenter")
@kraev_rolle("searcher")
def aktive_konsulenter():
    # Kun aktive profiler, og kun det anonymiserede udsnit (I1).
    profiler = MySQLKonsulentProfilRepository(db()).hent_aktive()
    return jsonify(konsulenter=[_som_json(p.til_anonymiseret_profil()) for p in profiler])


@konsulenter_bp.patch("/konsulenter/<uuid:konsulent_id>/status")
@kraev_rolle("searcher")
def ny_status(konsulent_id: UUID):
    g.ressource = ("KonsulentProfil", konsulent_id)
    status = _json().get("status")
    if not isinstance(status, str):
        raise ValueError("status skal være aktiv, inaktiv eller frameldt")
    profil = skift_status(
        MySQLKonsulentProfilRepository(db()), konsulent_id, status, datetime.now(UTC)
    )
    return jsonify(konsulent_id=str(profil.id), status=profil.status.value)


def _json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Forventede et JSON-objekt")
    return data


def _som_json(profil: AnonymiseretProfil) -> dict:
    return {
        "konsulent_id": str(profil.konsulent_id),
        "erfaringer": [
            {
                "rolle": e.rolle,
                "rolle_aar": e.rolle_aar,
                "teknologi": e.teknologi,
                "teknologi_aar": e.teknologi_aar,
                "branche": e.branche,
                "arbejdsform": e.arbejdsform,
            }
            for e in profil.erfaringer
        ],
        "sikkerhedsgodkendt": profil.sikkerhedsgodkendt,
        "sprog": sorted(profil.sprog),
    }
