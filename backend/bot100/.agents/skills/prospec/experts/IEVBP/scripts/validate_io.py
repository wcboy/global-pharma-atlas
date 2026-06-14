#!/usr/bin/env python3
"""
IEVBP I/O Schema Validator — Stage Gate Enforcement (v1.0)
===========================================================
Validates JSON data files against their JSON Schema contracts.
Used as a mandatory gate between pipeline stages.

Usage:
    # Validate a single file against its schema
    python validate_io.py --data region_list.json --schema schemas/region_list.schema.json

    # Validate all deliverables for a stage
    python validate_io.py --stage S0_SCOPE_CONFIRMATION --project-dir /path/to/project

    # Self-test (validate existing project artifacts against schemas)
    python validate_io.py --self-test

Cross-reference:
    TF-02 in tasks/framework-hardening-v5/todo.md
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ============================================================
# Validation Result
# ============================================================

@dataclass
class ValidationResult:
    """Result of a single schema validation.

    >>> r = ValidationResult(path="test.json", schema_path="test.schema.json", valid=True)
    >>> r.valid
    True

    >>> r = ValidationResult(path="bad.json", schema_path="test.schema.json", valid=False, errors=["missing 'en'"])
    >>> len(r.errors)
    1
    """
    path: str
    schema_path: str
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        status = "✅ PASS" if self.valid else "❌ FAIL"
        lines = [f"{status} {self.path} (schema: {self.schema_path})"]
        for e in self.errors:
            lines.append(f"  ERROR: {e}")
        for w in self.warnings:
            lines.append(f"  WARN:  {w}")
        return "\n".join(lines)


# ============================================================
# Schema Validator (Pure Python, no external deps)
# ============================================================

class SchemaValidator:
    """Lightweight JSON Schema validator (Draft 2020-12 subset).

    Supports: type, required, properties, items, minItems, minLength,
    minimum, maximum, pattern, enum, format, additionalProperties,
    patternProperties, uniqueItems.

    Does NOT support: $ref, allOf, anyOf, oneOf, if/then/else.
    For full compliance, use `jsonschema` library.

    >>> v = SchemaValidator({"type": "string"})
    >>> v.validate("hello")
    []

    >>> v = SchemaValidator({"type": "string"})
    >>> len(v.validate(42)) > 0
    True

    >>> v = SchemaValidator({"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}})
    >>> v.validate({"a": 1})
    []

    >>> v = SchemaValidator({"type": "object", "required": ["a"]})
    >>> errs = v.validate({})
    >>> any("required" in e for e in errs)
    True

    >>> v = SchemaValidator({"type": "array", "items": {"type": "string"}, "minItems": 1})
    >>> v.validate(["hello"])
    []

    >>> v = SchemaValidator({"type": "array", "minItems": 1})
    >>> len(v.validate([])) > 0
    True

    >>> v = SchemaValidator({"type": "string", "enum": ["a", "b"]})
    >>> v.validate("a")
    []
    >>> len(v.validate("c")) > 0
    True

    >>> v = SchemaValidator({"type": "string", "pattern": "^[a-z]+$"})
    >>> v.validate("hello")
    []
    >>> len(v.validate("Hello123")) > 0
    True
    """

    def __init__(self, schema: dict):
        self.schema = schema

    def validate(self, data: Any, path: str = "$") -> list[str]:
        """Validate data against schema. Returns list of error strings."""
        return self._validate_node(data, self.schema, path)

    def _validate_node(self, data: Any, schema: dict, path: str) -> list[str]:
        errors = []

        # Skip meta keys
        if not isinstance(schema, dict):
            return errors

        # Type check
        if "type" in schema:
            expected = schema["type"]
            if not self._check_type(data, expected):
                errors.append(f"{path}: expected type '{expected}', got '{type(data).__name__}'")
                return errors  # No point checking further if type is wrong

        # Enum check
        if "enum" in schema:
            if data not in schema["enum"]:
                errors.append(f"{path}: value '{data}' not in enum {schema['enum']}")

        # String constraints
        if isinstance(data, str):
            if "minLength" in schema and len(data) < schema["minLength"]:
                errors.append(f"{path}: string length {len(data)} < minLength {schema['minLength']}")
            if "pattern" in schema:
                import re
                if not re.match(schema["pattern"], data):
                    errors.append(f"{path}: string '{data[:50]}' does not match pattern '{schema['pattern']}'")

        # Numeric constraints
        if isinstance(data, (int, float)) and not isinstance(data, bool):
            if "minimum" in schema and data < schema["minimum"]:
                errors.append(f"{path}: value {data} < minimum {schema['minimum']}")
            if "maximum" in schema and data > schema["maximum"]:
                errors.append(f"{path}: value {data} > maximum {schema['maximum']}")

        # Object constraints
        if isinstance(data, dict):
            if "required" in schema:
                for req_key in schema["required"]:
                    if req_key not in data:
                        errors.append(f"{path}: missing required property '{req_key}'")

            if "properties" in schema:
                for prop_key, prop_schema in schema["properties"].items():
                    if prop_key in data:
                        errors.extend(self._validate_node(data[prop_key], prop_schema, f"{path}.{prop_key}"))

            if schema.get("additionalProperties") is False:
                known_keys = set(schema.get("properties", {}).keys())
                for key in data:
                    if key not in known_keys:
                        errors.append(f"{path}: additional property '{key}' not allowed")

            if "patternProperties" in schema:
                import re
                for pat, pat_schema in schema["patternProperties"].items():
                    for key in data:
                        if re.match(pat, key):
                            errors.extend(self._validate_node(data[key], pat_schema, f"{path}.{key}"))

        # Array constraints
        if isinstance(data, list):
            if "minItems" in schema and len(data) < schema["minItems"]:
                errors.append(f"{path}: array length {len(data)} < minItems {schema['minItems']}")

            if "items" in schema:
                for i, item in enumerate(data):
                    errors.extend(self._validate_node(item, schema["items"], f"{path}[{i}]"))

            if schema.get("uniqueItems") and len(data) != len(set(json.dumps(d, sort_keys=True) for d in data)):
                errors.append(f"{path}: array items are not unique")

        return errors

    @staticmethod
    def _check_type(data: Any, expected: str) -> bool:
        TYPE_MAP = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "array": list,
            "object": dict,
            "null": type(None),
        }
        if expected not in TYPE_MAP:
            return True  # unknown type, pass
        expected_types = TYPE_MAP[expected]
        if expected in ("integer", "number"):
            # bool is subclass of int in Python, exclude it
            if isinstance(data, bool):
                return False
        return isinstance(data, expected_types)


# ============================================================
# Public API
# ============================================================

def validate(data_path: str | Path, schema_path: str | Path) -> ValidationResult:
    """Validate a JSON data file against a JSON Schema file.

    >>> import tempfile, os
    >>> # Create temp schema and data
    >>> schema = {"type": "array", "items": {"type": "object", "required": ["en", "zh"], "properties": {"en": {"type": "string"}, "zh": {"type": "string"}}}, "minItems": 1}
    >>> data = [{"en": "beijing", "zh": "北京"}]
    >>> with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as sf:
    ...     json.dump(schema, sf); schema_f = sf.name
    >>> with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as df:
    ...     json.dump(data, df); data_f = df.name
    >>> result = validate(data_f, schema_f)
    >>> result.valid
    True
    >>> os.unlink(schema_f); os.unlink(data_f)
    """
    data_path = Path(data_path)
    schema_path = Path(schema_path)
    errors: list[str] = []

    # Load files
    if not data_path.exists():
        return ValidationResult(str(data_path), str(schema_path), False, [f"Data file not found: {data_path}"])
    if not schema_path.exists():
        return ValidationResult(str(data_path), str(schema_path), False, [f"Schema file not found: {schema_path}"])

    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return ValidationResult(str(data_path), str(schema_path), False, [f"JSON parse error: {e}"])

    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return ValidationResult(str(data_path), str(schema_path), False, [f"Schema parse error: {e}"])

    # Validate
    validator = SchemaValidator(schema)
    errors = validator.validate(data)

    return ValidationResult(
        path=str(data_path),
        schema_path=str(schema_path),
        valid=len(errors) == 0,
        errors=errors,
    )


def validate_stage_deliverables(
    stage_id: str,
    project_dir: str | Path,
    schemas_dir: str | Path,
) -> list[ValidationResult]:
    """Validate all deliverables for a given stage against known schemas.

    This maps stage IDs to their expected outputs and schemas.
    """
    STAGE_SCHEMA_MAP = {
        "S0_SCOPE_CONFIRMATION": [
            ("region_list.json", "region_list.schema.json"),
        ],
        "S3_LLM_EXTRACTION": [
            # Per-province files validated individually
        ],
        "S4_DATABASE_CONSTRUCTION": [
            ("data/analysis/data_profile_S4.json", "data_profile.schema.json"),
        ],
    }

    project_dir = Path(project_dir)
    schemas_dir = Path(schemas_dir)
    results = []

    mappings = STAGE_SCHEMA_MAP.get(stage_id, [])
    for data_rel, schema_name in mappings:
        data_path = project_dir / data_rel
        schema_path = schemas_dir / schema_name
        results.append(validate(data_path, schema_path))

    # S3: validate all *_extracted.json files
    if stage_id == "S3_LLM_EXTRACTION":
        extracted_dir = project_dir / "data" / "extracted"
        schema_path = schemas_dir / "policy_fields.schema.json"
        if extracted_dir.exists():
            for f in sorted(extracted_dir.glob("*_extracted.json")):
                results.append(validate(f, schema_path))

    return results


# ============================================================
# CLI
# ============================================================

def main():
    if "--self-test" in sys.argv:
        import doctest
        results = doctest.testmod(verbose="-v" in sys.argv)
        total = results.attempted
        failed = results.failed
        passed = total - failed
        print(f"\n{'=' * 60}")
        print(f"Validate I/O Self-Test: {passed}/{total} passed, {failed} failed")

        # Integration: validate real project artifacts
        script_dir = Path(__file__).parent
        schemas_dir = script_dir.parent / "schemas"
        project_dir = script_dir.parent.parent.parent.parent / "projects" / "ievbp-dental-implant"

        if schemas_dir.exists() and project_dir.exists():
            print(f"\nIntegration Test: validating real artifacts")
            print(f"  Project: {project_dir}")
            print(f"  Schemas: {schemas_dir}")

            # region_list.json
            rl = project_dir / "region_list.json"
            if rl.exists():
                r = validate(rl, schemas_dir / "region_list.schema.json")
                print(f"\n  {r.summary()}")

            # data_profile_S4.json
            dp = project_dir / "data" / "analysis" / "data_profile_S4.json"
            if dp.exists():
                r = validate(dp, schemas_dir / "data_profile.schema.json")
                print(f"\n  {r.summary()}")

            # Sample extracted files
            ext_dir = project_dir / "data" / "extracted"
            if ext_dir.exists():
                ext_files = sorted(ext_dir.glob("*_extracted.json"))[:3]
                for ef in ext_files:
                    r = validate(ef, schemas_dir / "policy_fields.schema.json")
                    print(f"\n  {r.summary()}")

            # Negative test: intentionally bad data
            import tempfile
            bad_data = {"not_a_list": True}
            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
                json.dump(bad_data, f)
                bad_path = f.name
            r = validate(bad_path, schemas_dir / "region_list.schema.json")
            print(f"\n  [Negative Test] {r.summary()}")
            Path(bad_path).unlink()

        if failed == 0:
            print(f"\n🎉 All tests passed!")
        print(f"{'=' * 60}")
        sys.exit(0 if failed == 0 else 1)

    elif "--data" in sys.argv and "--schema" in sys.argv:
        args = sys.argv[1:]
        data_path = args[args.index("--data") + 1]
        schema_path = args[args.index("--schema") + 1]
        result = validate(data_path, schema_path)
        print(result.summary())
        sys.exit(0 if result.valid else 1)

    elif "--stage" in sys.argv:
        args = sys.argv[1:]
        stage_id = args[args.index("--stage") + 1]
        project_dir = args[args.index("--project-dir") + 1] if "--project-dir" in args else "."
        schemas_dir = Path(__file__).parent.parent / "schemas"
        results = validate_stage_deliverables(stage_id, project_dir, schemas_dir)
        all_pass = True
        for r in results:
            print(r.summary())
            if not r.valid:
                all_pass = False
        print(f"\n{'✅ ALL PASS' if all_pass else '❌ SOME FAILED'} ({len(results)} files checked)")
        sys.exit(0 if all_pass else 1)

    else:
        print("IEVBP I/O Schema Validator v1.0")
        print("Usage:")
        print("  python validate_io.py --self-test [-v]")
        print("  python validate_io.py --data FILE --schema SCHEMA")
        print("  python validate_io.py --stage STAGE_ID [--project-dir DIR]")
        sys.exit(0)


if __name__ == "__main__":
    main()
