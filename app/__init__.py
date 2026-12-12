"""Flask application factory for the Rajasthan rainfall dashboard."""

from pathlib import Path

from flask import Flask


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(PROJECT_ROOT=Path(__file__).resolve().parents[1])
    if test_config:
        app.config.update(test_config)
    from app.routes.overview import overview

    app.register_blueprint(overview)
    return app
