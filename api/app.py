from datetime import UTC, datetime

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from api.analyse import analyse_bp
from api.audit import registrer_audit
from api.cors import registrer_cors
from api.db import registrer_db
from api.demo import demo_bp
from api.fejl import registrer_fejlhaandtering
from api.health import health_bp
from api.konsulenter import konsulenter_bp
from api.match import match_bp
from api.rate_limit import registrer_rate_limit
from domain.ports import MatchScorerPort
from infrastructure.llm.kandidat_vurdering import LLMKlient
from infrastructure.llm.klient import V3Opsaetning, klient_fra_miljoe, v3_fra_miljoe
from infrastructure.ml.ml_scorer import MLMatchScorer


def create_app(
    match_scorer: MatchScorerPort | None = None,
    llm_klient: LLMKlient | None = None,
    v3: V3Opsaetning | None = None,
) -> Flask:
    # En fabriksfunktion lader testene lave en frisk app uden at starte en server.
    app = Flask(__name__)
    # Kun ét led i X-Forwarded-For stoles på: det, Azure-ingressen tilføjer. Så kan en klient ikke
    # snyde rate limiting med en falsk adresse forrest i headeren.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)
    # Indlæser og validerer ML-artefaktet én gang ved opstart (fail-fast og uden per-request I/O).
    app.extensions["match_scorer"] = MLMatchScorer() if match_scorer is None else match_scorer
    # Trin 2 er valgfrit. Uden en klient bygges shortlisten på ML-rækkefølgen.
    app.extensions["llm_klient"] = klient_fra_miljoe() if llm_klient is None else llm_klient
    app.extensions["v3"] = v3_fra_miljoe() if v3 is None else v3
    # Uret kommer udefra, så "siden 2019" i et CV giver det samme antal år i testene hvert år.
    app.config["UR"] = lambda: datetime.now(UTC)
    registrer_fejlhaandtering(app)
    registrer_db(app)
    registrer_audit(app)
    registrer_cors(app)
    registrer_rate_limit(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(konsulenter_bp)
    app.register_blueprint(match_bp)
    app.register_blueprint(analyse_bp)
    app.register_blueprint(demo_bp)
    return app
