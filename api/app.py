from flask import Flask

from api.health import health_bp


def create_app() -> Flask:
    # En fabriksfunktion lader testene lave en frisk app uden at starte en server.
    app = Flask(__name__)
    app.register_blueprint(health_bp)
    return app
