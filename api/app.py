from flask import Flask

from api.fejl import registrer_fejlhaandtering
from api.health import health_bp


def create_app() -> Flask:
    # En fabriksfunktion lader testene lave en frisk app uden at starte en server.
    app = Flask(__name__)
    registrer_fejlhaandtering(app)
    app.register_blueprint(health_bp)
    return app
