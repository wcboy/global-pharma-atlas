"""Format-specific serializers for ExportBundle.

Each module here owns exactly one output format and accepts an
``ExportBundle`` from :mod:`bot050.services.export_service`. Keep them
pure — no DB, no HTTP — so the route can compose them freely and tests
can drive them on hand-built bundles.
"""
