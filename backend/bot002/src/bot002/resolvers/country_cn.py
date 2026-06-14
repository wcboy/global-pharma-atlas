"""
resolver_CN — Entity Resolution for China (国家医保集采).

Strategy (per CN_contract.yaml):
  1. TCM pre-filter: Z-prefix drug_code or TCM keywords → TCM_UNMAPPED
  2. cn_drug_name_dict.json → Drug_ID direct lookup
  3. ATC extraction from CN_drug_code (X-prefix → ATC-4)
  4. LLM dict fallback (global_unmapped_llm_dict.json → INN → match)
  5. heuristic_matcher.match_row() for remaining

Target: chemical match_rate >= 70% (from 1.1%)
"""

import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

# ── TCM detection ────────────────────────────────────────────────────────────

# Chinese salt/chemistry prefixes that indicate a CHEMICAL drug (not TCM)
_CN_CHEMICAL_PREFIXES = (
    "盐酸",
    "磷酸",
    "硫酸",
    "枸橼酸",
    "酒石酸",
    "硝酸",
    "醋酸",
    "苯甲酸",
    "草酸",
    "乳酸",
    "葡萄糖酸",
    "马来酸",
    "富马酸",
    "甲磺酸",
    "苯磺酸",
    "氢溴酸",
    "氯化",
    "碳酸",
    "琥珀酸",
    "丙酸",
    "重组",
    "注射用",
    "复方",
)

# TCM dosage form suffixes (more specific than 片/胶囊 which are also used for chemicals)
_TCM_DOSAGE_SUFFIXES = re.compile(r"(丸|散|膏|丹|汤|合剂|糖浆|酊|露|酒|茶|饮|冲剂|滴丸|煎膏|药酒)$")

# TCM ingredient keywords (appear mid-name)
_TCM_KEYWORDS = re.compile(
    r"(当归|黄芪|人参|甘草|白术|茯苓|柴胡|半夏|桂枝|川芎|芍药|地黄"
    r"|麻黄|附子|石膏|生姜|大枣|杏仁|薏苡|山药|枸杞|银花|连翘|板蓝根"
    r"|牛黄|麝香|灵芝|鹿茸|阿胶|冬虫夏草|三七|丹参|天麻|龙骨|牡蛎)"
)


def is_tcm_row(row: dict) -> bool:
    """
    Determine if a CN row represents Traditional Chinese Medicine.

    Priority:
      1. CN_drug_code Z-prefix → True  (definitive: NMPA Z = TCM)
      2. CN_drug_code X-prefix → False (definitive: NMPA X = chemical/bio)
      3. Name-based heuristic (fallback for missing codes)
    """
    code = str(row.get("CN_drug_code") or "").strip()

    # Tier 1: drug_code prefix is definitive
    if code.startswith("Z"):
        return True
    if code.startswith("X"):
        return False

    # Tier 2: name-based heuristic (only when code is missing)
    name = str(row.get("generic_name_cn") or "")
    if not name:
        return False

    # Chemical salt prefixes → not TCM
    if any(name.startswith(p) for p in _CN_CHEMICAL_PREFIXES):
        return False

    # TCM dosage form suffixes
    if _TCM_DOSAGE_SUFFIXES.search(name):
        return True

    # TCM ingredient keywords
    if _TCM_KEYWORDS.search(name):
        return True

    return False


# ── Name preprocessing ───────────────────────────────────────────────────────

# NOTE: 碳酸 intentionally excluded — 碳酸氢钠/碳酸钙/碳酸锂 are real ingredient names
_CN_SALT_PREFIXES = [
    "硫酸氢",  # must come before 硫酸 (e.g. 硫酸氢氯吡格雷)
    "盐酸",
    "磷酸",
    "硫酸",
    "枸橼酸",
    "酒石酸",
    "硝酸",
    "醋酸",
    "苯甲酸",
    "草酸",
    "乳酸",
    "葡萄糖酸",
    "马来酸",
    "富马酸",
    "甲磺酸",
    "苯磺酸",
    "氢溴酸",
    "琥珀酸",
    "丙酸",
]

# Common Chinese dosage form suffixes to strip for matching.
# Sorted LONGEST FIRST within each group to avoid partial matches
# (e.g. 口服溶液 must match before 溶液, 肠溶胶囊 before 胶囊).
_CN_DOSAGE_FORM_SUFFIX = re.compile(
    r"(雾化吸入用溶液|雾化吸入溶液"  # inhalation solutions
    r"|吸入粉雾剂|吸入气雾剂|鼻喷雾剂"  # inhaler devices
    r"|口服混悬液|口服溶液|口服液"  # oral liquids
    r"|肠溶缓释胶囊|缓释胶囊|肠溶胶囊"  # capsule variants
    r"|薄膜衣片|缓释片|控释片|肠溶片|分散片|咀嚼片|泡腾片|糖衣片"  # tablet variants
    r"|干混悬剂|混悬液"  # suspensions
    r"|注射液|注射用|滴眼液|洗眼液|滴鼻液|滴耳液"  # injections + drops
    r"|软膏|乳膏|凝胶|喷雾剂|气雾剂"  # topicals
    r"|溶液|搽剂|洗剂|酊剂"  # misc liquid
    r"|片|胶囊|颗粒|滴丸|栓剂|贴剂|散剂)$"  # single-char generics
)

# Trailing Chinese salt suffixes (e.g. 头孢呋辛钠 → 头孢呋辛)
_CN_TRAILING_SALT = re.compile(r"(氨丁三醇|二钠|三钠|钠|钙|镁|钾|铋|铵|锌|铁)$")


def strip_cn_salt_prefix(name: str) -> str:
    """Strip common Chinese chemical salt prefixes from a drug name."""
    for prefix in _CN_SALT_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix) :]
    return name


def strip_cn_dosage_suffix(name: str) -> str:
    """Strip trailing Chinese dosage form suffix."""
    return _CN_DOSAGE_FORM_SUFFIX.sub("", name)


def strip_cn_trailing_salt(name: str) -> str:
    """Strip trailing salt form suffix (钠/钙/镁 etc.)."""
    return _CN_TRAILING_SALT.sub("", name)


def generate_cn_variants(cn_name: str) -> list[str]:
    """Generate multiple stripped variants of a CN drug name for matching.

    Returns a list of unique non-empty variants, most-stripped last.
    """
    variants = [cn_name]
    s = cn_name

    # Strip leading prefixes
    for pfx in ("注射用", "复方", "吸入用", "外用"):
        if s.startswith(pfx):
            s = s[len(pfx) :]
            variants.append(s)

    # Strip salt prefix
    s2 = strip_cn_salt_prefix(s)
    if s2 != s:
        variants.append(s2)
        s = s2

    # Strip dosage suffix
    s3 = strip_cn_dosage_suffix(s)
    if s3 != s:
        variants.append(s3)
        s = s3

    # Strip trailing salt
    s4 = strip_cn_trailing_salt(s)
    if s4 != s and len(s4) >= 2:
        variants.append(s4)

    # Also: original with only dosage stripped (no prefix strip)
    ds = strip_cn_dosage_suffix(cn_name)
    if ds != cn_name and ds not in variants:
        variants.append(ds)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            unique.append(v)
    return unique


# ── Resolve functions ────────────────────────────────────────────────────────


def resolve(
    row: dict,
    matcher,
    cn_dict: dict,
    llm_dict: dict,
    cn_name_idx: dict = None,
    athena_dict: dict = None,
    athena_bridge: dict = None,
) -> dict:
    """
    Resolve a single CN row to a Drug_ID.

    Args:
        row: dict with CN columns (generic_name_cn, CN_drug_code, etc.)
        matcher: initialized HeuristicMatcher
        cn_dict: cn_drug_name_dict.json {cn_name: Drug_ID}
        llm_dict: global_unmapped_llm_dict.json {name: inn_en}
        cn_name_idx: ROOT generic_name_cn → Drug_ID reverse index
        athena_dict: cn_athena_dict.json {cn_name: inn_en} from OHDSI Athena NCCD
        athena_bridge: cn_athena_bridge.json {cn_name: Drug_ID} direct ATC-code-matched

    Returns:
        dict with Drug_ID, Match_Type, Confidence, Matched_Name
    """
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_cn, lookup_by_inn

    # Step 0: TCM filter
    if is_tcm_row(row):
        return {
            "Drug_ID": "TCM_UNMAPPED",
            "Match_Type": "TCM_Filter",
            "Confidence": 0.0,
            "Matched_Name": None,
        }

    cn_name = str(row.get("generic_name_cn") or "").strip()

    # Pre-compute all stripped variants
    variants = generate_cn_variants(cn_name) if cn_name else []

    # Step 0.5: ROOT CN name index — try all variants
    if cn_name_idx and variants:
        for i, v in enumerate(variants):
            result = lookup_by_cn(v, cn_name_idx)
            if result:
                if i > 0:  # not the original name
                    result["Match_Type"] = "ROOT_CN_Stripped"
                    result["Confidence"] = 0.92
                return result

    # Step 1: cn_drug_name_dict — try all variants
    for i, v in enumerate(variants):
        if v in cn_dict:
            return {
                "Drug_ID": cn_dict[v],
                "Match_Type": "CN_Dict" if i == 0 else "CN_Dict_Stripped",
                "Confidence": 0.95 if i == 0 else 0.90,
                "Matched_Name": v,
            }

    # Step 2: LLM dict lookup — try all variants
    for i, v in enumerate(variants):
        llm_inn = (llm_dict.get(v) or "").strip()
        if llm_inn:
            result = lookup_by_inn(llm_inn, matcher)
            if result:
                tag = "LLM_Dict_" if i == 0 else "LLM_Dict_Stripped_"
                result["Match_Type"] = tag + result["Match_Type"]
                return result

    # Step 2.5: Athena NCCD dict (cn_name → INN english → lookup)
    if athena_dict:
        for i, v in enumerate(variants):
            athena_inn = (athena_dict.get(v) or "").strip()
            if athena_inn:
                result = lookup_by_inn(athena_inn, matcher)
                if result:
                    tag = "Athena_" if i == 0 else "Athena_Stripped_"
                    result["Match_Type"] = tag + result["Match_Type"]
                    return result

    # Step 2.6: Athena ATC bridge (cn_name → Drug_ID direct via ATC code match)
    if athena_bridge:
        for i, v in enumerate(variants):
            bridge_did = athena_bridge.get(v)
            if bridge_did:
                return {
                    "Drug_ID": bridge_did,
                    "Match_Type": "Athena_ATC_Bridge" if i == 0 else "Athena_ATC_Bridge_Stripped",
                    "Confidence": 0.85,
                    "Matched_Name": v,
                }

    # Step 3: heuristic_matcher.match_row (includes ATC extraction from CN_drug_code)
    result = matcher.match_row(row, "CN")
    if result.get("Drug_ID"):
        return result

    return dict(UNMATCHED_RESULT)


def resolve_batch(
    df: pd.DataFrame,
    matcher,
    cn_dict: dict,
    llm_dict: dict,
) -> pd.DataFrame:
    """
    Resolve all CN rows. Returns df with Drug_ID, Match_Type, Confidence, Matched_Name.
    Includes post-batch conflict detection.
    """
    from bot002.resolvers.base import STAGING_DIR, build_cn_name_index, check_conflicts, load_json

    cn_name_idx = build_cn_name_index()

    # Load Athena NCCD dict (cn_name → INN english)
    athena_path = STAGING_DIR / "cn_athena_dict.json"
    athena_dict = load_json(athena_path) if athena_path.exists() else {}
    if athena_dict:
        logger.info("Loaded Athena CN dict: %d entries", len(athena_dict))

    # Load Athena ATC bridge (cn_name → Drug_ID direct)
    bridge_path = STAGING_DIR / "cn_athena_bridge.json"
    athena_bridge = load_json(bridge_path) if bridge_path.exists() else {}
    if athena_bridge:
        logger.info("Loaded Athena ATC bridge: %d entries", len(athena_bridge))

    results = df.apply(
        lambda row: resolve(
            row, matcher, cn_dict, llm_dict, cn_name_idx, athena_dict, athena_bridge
        ),
        axis=1,
    )
    result_df = pd.DataFrame(results.tolist())
    df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    # Separate TCM from chemical for stats
    tcm_mask = df["Drug_ID"] == "TCM_UNMAPPED"
    chemical = df[~tcm_mask]
    matched = chemical[chemical["Drug_ID"].notna() & (chemical["Drug_ID"] != "TCM_UNMAPPED")]

    logger.info(
        "CN resolve: %d total, %d TCM (%.1f%%), %d chemical matched (%.1f%%)",
        len(df),
        tcm_mask.sum(),
        tcm_mask.mean() * 100,
        len(matched),
        len(matched) / max(len(chemical), 1) * 100,
    )

    # Conflict detection
    df = check_conflicts(df, "generic_name_cn", max_per_id=100, revoke=False)

    return df
