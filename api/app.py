from flask import Flask

from api.audit import registrer_audit
from api.db import registrer_db
from api.fejl import registrer_fejlhaandtering
from api.health import health_bp
from api.konsulenter import konsulenter_bp
from api.match import match_bp
from domain.ports import MatchScorerPort
from infrastructure.ml.ml_scorer import MLMatchScorer


def create_app(match_scorer: MatchScorerPort | None = None) -> Flask:
    # En fabriksfunktion lader testene lave en frisk app uden at starte en server.
    app = Flask(__name__)
    # Indlæser og validerer ML-artefaktet én gang ved opstart (fail-fast og uden per-request I/O).
    app.extensions["match_scorer"] = MLMatchScorer() if match_scorer is None else match_scorer
    registrer_fejlhaandtering(app)
    registrer_db(app)
    registrer_audit(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(konsulenter_bp)
    app.register_blueprint(match_bp)
    return app
