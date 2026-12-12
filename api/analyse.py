"""Analyse-endpoint til BI-rollen. Kun læsning af optællinger, ingen ændringer."""

from flask import Blueprint, jsonify

from api.db import db
from api.sikkerhed import kraev_rolle
from infrastructure.repositories.analyse import hent_oversigt

analyse_bp = Blueprint("analyse", __name__)


@analyse_bp.get("/analyse/oversigt")
# BI-rollen er lavet til den. Searcheren må også læse den, så interfacet kan vise en oversigt.
@kraev_rolle("bi_laeser", "searcher")
def oversigt():
    return jsonify(hent_oversigt(db()))
