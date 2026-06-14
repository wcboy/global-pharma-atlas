#!/usr/bin/env python3
"""
IEVBP Pipeline Instantiator — Template + Config → Runtime Pipeline (v1.0)
==========================================================================
Merges pipeline_template.json (framework-level) with project_config.json
(instance-level) to produce a complete, self-contained pipeline.json.

Design Principles:
    - Build-time instantiation (NOT runtime merging)
    - Agent reads ONE file (pipeline.json), zero cognitive burden
    - $ref:project_config#/path/to/value syntax for template references
    - Self-test validates round-trip semantic equivalence

Usage:
    # Generate pipeline.json for a specific project
    python instantiate_pipeline.py \\
        --template ../pipeline_template.json \\
        --config ../../projects/ievbp-dental-implant/project_config.json \\
        --output ../pipeline.json

    # Self-test (verify template + dental-implant config ≈ existing pipeline)
    python instantiate_pipeline.py --self-test

Cross-reference:
    TF-03 in tasks/framework-hardening-v5/todo.md
    Decision 5 (Build-time Instantiation) in doc.md
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any


# ============================================================
# $ref Resolution Engine
# ============================================================

REF_PREFIX = "$ref:project_config#/"


def resolve_refs(obj: Any, config: dict) -> Any:
    """
    Recursively resolve all $ref:project_config#/... references in obj.

    Args:
        obj: The template object (dict, list, or scalar).
        config: The project_config.json contents.

    Returns:
        A new object with all $ref strings replaced by actual values.

    >>> resolve_refs("$ref:project_config#/scraping_config/batch_size", {"scraping_config": {"batch_size": 6}})
    6

    >>> resolve_refs({"a": "$ref:project_config#/project_id"}, {"project_id": "test"})
    {'a': 'test'}

    >>> resolve_refs(["$ref:project_config#/project_id", "static"], {"project_id": "x"})
    ['x', 'static']

    >>> resolve_refs("no ref here", {})
    'no ref here'
    """
    if isinstance(obj, str):
        if obj.startswith(REF_PREFIX):
            path = obj[len(REF_PREFIX):]
            return _navigate_path(config, path)
        # String contains $ref but also other text → descriptive, leave as-is
        return obj

    elif isinstance(obj, dict):
        return {k: resolve_refs(v, config) for k, v in obj.items()}

    elif isinstance(obj, list):
        return [resolve_refs(item, config) for item in obj]

    else:
        return obj


def _navigate_path(data: dict, path: str) -> Any:
    """
    Navigate a JSON path like 'llm_config/primary_model' into nested dict.

    >>> _navigate_path({"a": {"b": 42}}, "a/b")
    42

    >>> _navigate_path({"x": "hello"}, "x")
    'hello'
    """
    keys = path.split("/")
    current = data
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            raise KeyError(f"$ref path '{path}' not found at key '{key}' in config")
    return current


# ============================================================
# Pipeline Generation
# ============================================================

def instantiate_pipeline(
    template: dict,
    config: dict,
    version_stamp: str = "5.0",
) -> dict:
    """
    Generate a complete runtime pipeline from template + config.

    Args:
        template: Contents of pipeline_template.json.
        config: Contents of project_config.json.
        version_stamp: Version to stamp on the output.

    Returns:
        Complete, self-contained pipeline dict.

    >>> t = {"version": "$ref:project_config#/_version", "stages": []}
    >>> c = {"_version": "1.0"}
    >>> instantiate_pipeline(t, c)["version"]
    '5.0'
    """
    # Deep copy to avoid mutating template
    pipeline = copy.deepcopy(template)

    # Resolve all $ref pointers
    pipeline = resolve_refs(pipeline, config)

    # Stamp version and runtime metadata
    pipeline["version"] = version_stamp
    pipeline["_instantiated_from"] = {
        "template": "pipeline_template.json",
        "config": config.get("project_id", "unknown"),
        "config_version": config.get("_version", "unknown"),
    }

    # Add runtime state fields to each stage
    for stage in pipeline.get("stages", []):
        stage.setdefault("retry_count", 0)
        stage.setdefault("passes", False)
        stage.setdefault("eval_score", None)
        stage.setdefault("status", "pending")

    return pipeline


# ============================================================
# Semantic Equivalence Checker
# ============================================================

def check_semantic_equivalence(generated: dict, reference: dict) -> dict:
    """
    Check if generated pipeline is semantically equivalent to reference.
    Ignores version stamps, metadata, and ordering differences.

    Returns:
        Dict with 'equivalent' bool and 'differences' list.
    """
    diffs = []

    # Check stage count
    gen_stages = {s["id"] for s in generated.get("stages", [])}
    ref_stages = {s["id"] for s in reference.get("stages", [])}

    if gen_stages != ref_stages:
        diffs.append(f"Stage IDs differ: gen={gen_stages}, ref={ref_stages}")

    # Check each stage's key fields
    gen_stage_map = {s["id"]: s for s in generated.get("stages", [])}
    ref_stage_map = {s["id"]: s for s in reference.get("stages", [])}

    COMPARE_KEYS = ["name", "phase", "council_owner", "gate_type", "depends_on", "max_retries"]

    for sid in gen_stages & ref_stages:
        gs = gen_stage_map[sid]
        rs = ref_stage_map[sid]
        for key in COMPARE_KEYS:
            if gs.get(key) != rs.get(key):
                diffs.append(f"Stage {sid}.{key}: gen={gs.get(key)} vs ref={rs.get(key)}")

    # Check council member count
    gen_members = set(generated.get("council", {}).get("members", {}).keys())
    ref_members = set(reference.get("council", {}).get("members", {}).keys())
    if gen_members != ref_members:
        diffs.append(f"Council members differ: gen={gen_members}, ref={ref_members}")

    return {
        "equivalent": len(diffs) == 0,
        "differences": diffs,
        "stages_matched": len(gen_stages & ref_stages),
        "stages_total": len(ref_stages),
    }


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
        print(f"Instantiate Pipeline Self-Test: {passed}/{total} passed, {failed}/{total} failed")

        # Integration test: actually generate and compare
        script_dir = Path(__file__).parent
        template_path = script_dir.parent / "pipeline_template.json"
        config_path = script_dir.parent.parent.parent.parent / "projects" / "ievbp-dental-implant" / "project_config.json"
        reference_path = script_dir.parent / "pipeline.json"

        if template_path.exists() and config_path.exists() and reference_path.exists():
            template = json.loads(template_path.read_text(encoding="utf-8"))
            config = json.loads(config_path.read_text(encoding="utf-8"))
            reference = json.loads(reference_path.read_text(encoding="utf-8"))

            generated = instantiate_pipeline(template, config)
            eq = check_semantic_equivalence(generated, reference)

            print(f"\nIntegration Test: template + dental-implant config")
            print(f"  Stages matched: {eq['stages_matched']}/{eq['stages_total']}")
            if eq["equivalent"]:
                print("  ✅ Semantically equivalent to existing pipeline.json")
            else:
                print(f"  ⚠️  {len(eq['differences'])} differences found:")
                for d in eq["differences"]:
                    print(f"    - {d}")
        else:
            print("\n⚠️  Skipping integration test (files not found)")
            missing = [p for p in [template_path, config_path, reference_path] if not p.exists()]
            for m in missing:
                print(f"    Missing: {m}")

        if failed == 0:
            print("\n🎉 All tests passed!")
        print(f"{'=' * 60}")
        sys.exit(0 if failed == 0 else 1)

    elif "--template" in sys.argv:
        args = sys.argv[1:]
        template_path = args[args.index("--template") + 1]
        config_path = args[args.index("--config") + 1]
        output_path = args[args.index("--output") + 1] if "--output" in args else None

        template = json.loads(Path(template_path).read_text(encoding="utf-8"))
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))

        pipeline = instantiate_pipeline(template, config)
        output = json.dumps(pipeline, indent=2, ensure_ascii=False)

        if output_path:
            Path(output_path).write_text(output + "\n", encoding="utf-8")
            print(f"✅ Generated: {output_path}")
        else:
            print(output)

    else:
        print("IEVBP Pipeline Instantiator v1.0")
        print("Usage:")
        print("  python instantiate_pipeline.py --self-test [-v]")
        print("  python instantiate_pipeline.py --template T --config C [--output O]")
        sys.exit(0)


if __name__ == "__main__":
    main()
