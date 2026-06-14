"""CLI: dump the FastAPI OpenAPI spec to a JSON file.

Usage:
    python -m bot050.api.export_openapi --output openapi.json

Used by the frontend type-generation pipeline (M6) -- we'll feed this
into ``openapi-typescript`` to produce ``frontend/src/types/api.ts``.
CI runs the same command and diffs the file to catch contract drift.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bot050.api.main import create_app
from bot050.api.schemas.common import ErrorResponse


def export(output: Path) -> None:
    app = create_app()
    spec = app.openapi()
    # Ensure ErrorResponse is in components.schemas even if no route
    # references it directly (it's emitted only via exception handlers).
    components = spec.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    if "ErrorResponse" not in schemas:
        schemas["ErrorResponse"] = ErrorResponse.model_json_schema()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Export BOT050 OpenAPI spec.")
    p.add_argument("--output", type=Path, required=True)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv if argv is not None else sys.argv[1:])
    export(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
