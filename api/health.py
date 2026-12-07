from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    # Rører ikke databasen, så Docker og Azure kan se at processen lever,
    # selv hvis MySQL er nede et øjeblik.
    return jsonify(status="ok")
