#!/usr/bin/env python3
"""
Validate auto-update script coverage before execution.

Some legacy modules still use ``check_update.py``. Others were imported with
their original project entrypoint names, and a few countries currently have
local RAW source data plus ETL support but no remote auto-updater yet. This
validator reports those states separately so stale directory names do not look
like broken scripts.
"""

import sys
from pathlib import Path
from typing import Dict

BOT_DIR = Path(__file__).parent.parent
DATA_ROOT = BOT_DIR / "data"
SCRIPTS_DIR = BOT_DIR / "scripts" / "auto_update"

MODULE_SPECS: dict[str, dict[str, list[str]]] = {
    "AU_PBS_XML": {
        "script_dirs": ["AU_PBS_XML"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/AU/*-xml-V3.zip"],
    },
    "IT_AIFA_DRUG": {
        "script_dirs": ["IT_AIFA_DRUG"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/IT/data/*.csv"],
    },
    "TW_NHI_DRUG": {
        "script_dirs": ["TW_NHI_DRUG"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/TW/*.csv"],
    },
    "FR_MEDICAM_ATC": {
        "script_dirs": ["FR_MEDICAM_ATC"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/FR/www.assurance-maladie.ameli.fr/**/*.xlsx"],
    },
    "FR_UCD_HISTO_PRIX": {
        "script_dirs": ["FR_UCD_HISTO_PRIX"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/FR/**/*ucd_histo_prix*.dbf"],
    },
    "BfArM_Festbetraege": {
        "script_dirs": ["BfArM_Festbetraege", "BfArM_Festbetraege_AutoUpdate"],
        "entrypoints": ["check_update.py", "festbetraege_updater.py"],
        "raw_patterns": ["RAW_DATA/DE/**/*.pdf"],
    },
    "US_CMS_DRUG": {
        "script_dirs": ["US_CMS_DRUG"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/US/**/*.csv", "RAW_DATA/US/**/*.xlsx"],
    },
    "KR_HIRA": {
        "script_dirs": ["KR_HIRA"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/KR/hira_scraped/*.xls", "RAW_DATA/KR/hira_scraped/*.xlsx"],
    },
    "CN_PROCUREMENT": {
        "script_dirs": ["CN_PROCUREMENT"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/CN/*.xlsx"],
    },
    "UK_NHS_TARIFF": {
        "script_dirs": ["UK_NHS_TARIFF", "NHS_DrugTariff_Scraper", "UK_Drug_Tariff_PDF"],
        "entrypoints": ["check_update.py", "scraper.py", "uk_tariff_scraper.py"],
        "raw_patterns": ["RAW_DATA/UK/tariff*.csv"],
    },
    "JP_MHLW": {
        "script_dirs": ["JP_MHLW"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/JP/Washed/*.csv", "RAW_DATA/JP/Washed/*.xls"],
    },
    "CA_BC_PDDF": {
        "script_dirs": ["CA_BC_PDDF"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/CA/pddf/*.csv"],
    },
    "TR_ILACFIYATI": {
        "script_dirs": ["TR_ILACFIYATI", "TR_IlacFiyati_Scraper"],
        "entrypoints": ["check_update.py", "scraper.py"],
        "raw_patterns": ["RAW_DATA/TR/*.csv"],
    },
    "US_NADAC_MEDICAID": {
        "script_dirs": ["US_NADAC_MEDICAID"],
        "entrypoints": ["check_update.py"],
        "raw_patterns": ["RAW_DATA/US/-NADAC/*.csv"],
    },
}

EXPECTED_MODULES = list(MODULE_SPECS)


def _module_spec(module_name: str) -> dict[str, list[str]]:
    return MODULE_SPECS.get(
        module_name,
        {
            "script_dirs": [module_name],
            "entrypoints": ["check_update.py"],
            "raw_patterns": [],
        },
    )


def _find_entrypoint(spec: dict[str, list[str]]) -> tuple[Path | None, str | None]:
    for script_dir in spec["script_dirs"]:
        module_dir = SCRIPTS_DIR / script_dir
        if not module_dir.is_dir():
            continue
        for entrypoint in spec["entrypoints"]:
            if (module_dir / entrypoint).is_file():
                return module_dir, entrypoint
    return None, None


def _any_script_dir_exists(spec: dict[str, list[str]]) -> bool:
    return any((SCRIPTS_DIR / script_dir).is_dir() for script_dir in spec["script_dirs"])


def _raw_data_exists(spec: dict[str, list[str]]) -> bool:
    for pattern in spec.get("raw_patterns", []):
        if any(DATA_ROOT.glob(pattern)):
            return True
    return False


def validate_module(module_name: str) -> Dict:
    """
    Check if module's auto-update script exists.

    Args:
        module_name: Name of the auto-update module

    Returns:
        Dict with module name and status
    """
    spec = _module_spec(module_name)
    module_dir, entrypoint = _find_entrypoint(spec)
    raw_data_exists = _raw_data_exists(spec)

    status = "MISSING"
    if module_dir and entrypoint:
        status = "OK"
    elif raw_data_exists:
        status = "RAW_ONLY"

    result = {
        "module": module_name,
        "dir_exists": _any_script_dir_exists(spec),
        "check_script_exists": bool(entrypoint),
        "raw_data_exists": raw_data_exists,
        "script_dir": module_dir.name if module_dir else None,
        "entrypoint": entrypoint,
        "status": status,
    }
    if status == "RAW_ONLY":
        result["note"] = "local RAW source exists, remote auto-updater is not configured"
    elif status == "MISSING":
        result["note"] = "no runnable updater entrypoint and no local RAW source match"
    return result


def main() -> int:
    """Run validation and print results."""
    print("=" * 60)
    print("BOT001 Auto-Update Script Validation")
    print("=" * 60)

    results = [validate_module(m) for m in EXPECTED_MODULES]

    for r in results:
        if r["status"] == "OK":
            icon = "✅"
            detail = f"{r['script_dir']}/{r['entrypoint']}"
        elif r["status"] == "RAW_ONLY":
            icon = "⚠️"
            detail = r["note"]
        else:
            icon = "❌"
            detail = r["note"]
        print(f"{icon} {r['module']}: {r['status']} ({detail})")

    missing = [r for r in results if r["status"] == "MISSING"]
    raw_only = [r for r in results if r["status"] == "RAW_ONLY"]

    print("-" * 60)
    if missing:
        print(f"⚠️ {len(missing)} modules have missing scripts")
        for m in missing:
            print(f"   - {m['module']}")
        return 1

    if raw_only:
        print(f"⚠️ {len(raw_only)} modules have local RAW data but no remote auto-updater")
        for r in raw_only:
            print(f"   - {r['module']}")

    print("✅ no module is missing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
