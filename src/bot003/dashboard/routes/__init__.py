"""Register all dashboard route blueprints on a Flask app."""

from . import archive, compare, drugs, health, pricing
from . import map as map_route


def register_all(app) -> None:
    app.register_blueprint(health.bp)
    app.register_blueprint(drugs.bp)
    app.register_blueprint(pricing.bp)
    app.register_blueprint(compare.bp)
    app.register_blueprint(map_route.bp)
    app.register_blueprint(archive.bp)


__all__ = ["register_all"]
