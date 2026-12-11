from flask import Blueprint, jsonify

from infrastructure.database import connect

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    # Rører ikke databasen, så Docker og Azure kan se at processen lever,
    # selv hvis MySQL er nede et øjeblik.
    return jsonify(status="ok")


@health_bp.get("/ready")
def ready():
    # Svarer først ja, når MySQL svarer. Så sender Azure kun trafik til en instans, der
    # kan arbejde, og driften kan se, om fejlen sidder i appen eller i databasen.
    try:
        forbindelse = connect()
        try:
            with forbindelse.cursor() as cursor:
                cursor.execute("SELECT 1")
        finally:
            forbindelse.close()
    except Exception:
        # Ingen detaljer i svaret: en fejlbesked fra databasen kan afsløre værtsnavne og brugere.
        return jsonify(status="ikke klar"), 503
    return jsonify(status="klar")
