"""Flask application factory for Rajasthan Climate Intelligence."""

from pathlib import Path

from flask import Flask


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(PROJECT_ROOT=Path(__file__).resolve().parents[1])

    if test_config:
        app.config.update(test_config)

    from app.routes.home import home
    from app.routes.lulc import lulc
    from app.routes.overview import overview

    app.register_blueprint(home)
    app.register_blueprint(overview, url_prefix="/overview")
    app.register_blueprint(lulc, url_prefix="/lulc")

    return app