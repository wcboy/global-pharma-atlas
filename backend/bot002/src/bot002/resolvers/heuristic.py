import argparse
import json
import logging
import re
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

from bot002.config import BOT002_DATA_ROOT
from bot002.etl.dim_drug_cleaning import filter_meaningless_dim_drugs

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Common salt suffixes and words to strip during normalization
SALTS_AND_STOPWORDS = [
    r"\bhydrochloride\b",
    r"\bsodium\b",
    r"\bpotassium\b",
    r"\bmaleate\b",
    r"\bsulfate\b",
    r"\bmesylate\b",
    r"\bchloride\b",
    r"\bbromide\b",
    r"\bacetate\b",
    r"\btartrate\b",
    r"\bcalcium\b",
    r"\bhydrate\b",
    r"\bbesylate\b",
    r"\bbesilate\b",
    r"\bcamsylate\b",
    r"\besylate\b",
    r"\bfumarate\b",
    r"\bgluconate\b",
    r"\blactate\b",
    r"\bnitrate\b",
    r"\bpamoate\b",
    r"\bphosphate\b",
    r"\bsuccinate\b",
    r"\bhydrobromide\b",
    r"\bacid\b",
    r"\bmonohydrate\b",
    r"\bdihydrate\b",
    r"\btrihydrate\b",
    r"\bxinafoate\b",
    r"\btosylate\b",
    r"\boxalate\b",
    r"\bcitrate\b",
]

# Mapping structure for regional files
# Keys: country code
# Values: dict with 'name_col' (required), 'atc_col' (optional), 'lang' (optional),
#         'atc_extract_col' (optional - column containing embedded ATC codes)
COUNTRY_MAPPINGS = {
    "IT": {"name_col": "IT_Active_Ingredient"},
    "AU": {"name_col": "AU_Brand_Name", "atc_col": "AU_ATC_Code"},
    "FR": {"name_col": "FR_Drug_Name", "atc_col": "FR_ATC5_Code"},
    "DE": {
        "name_col": "DE_generic_name_en"
    },  # Use product-level generic name (brand+dose), NOT Festbetrag group
    "UK": {"name_col": "generic_name_uk"},
    "US": {"name_col": "generic_name_us"},
    "CN": {"name_col": "generic_name_cn", "lang": "zh", "atc_extract_col": "CN_drug_code"},
    "TW": {"name_col": "TW_Ingredient", "atc_col": "TW_ATC_Code"},
    "JP": {"name_col": "JP_IngredientName", "lang": "jp"},
    "KR": {"name_col": "KR_Ingredient_Name"},
}


def extract_atc_from_cn_drug_code(drug_code):
    """Extract embedded ATC code from Chinese drug code.
    Format: X + ATC-4 (5 chars) + letter_id + numeric_suffix (western drugs)
            Z + ... (traditional Chinese medicine, no ATC)
    Example: XC08CAL042A001... -> ATC-4 = C08CA, letter_id = L

    The letter after ATC-4 is an NMPA sub-classification that uniquely
    identifies a specific drug within the ATC-4 group. We return ATC-4
    (since ATC-5 extraction always fails — char 6 is a letter, not a digit).

    Returns: ATC-4 code string, or None for TCM/invalid codes.
    """
    if not drug_code or not isinstance(drug_code, str):
        return None
    drug_code = drug_code.strip()
    if not drug_code.startswith("X"):
        return None  # Z-prefix = TCM, not in WHO ATC
    # ATC-5 (7 chars): X + [A-Z]\d{2}[A-Z]{2}\d{2} — never matches CN codes
    # because char 6 is always a letter, not a digit. Skip this attempt.
    # Extract ATC-4 (5 chars): e.g. X + C08CA + ...
    m = re.match(r"^X([A-Z]\d{2}[A-Z]{2})", drug_code)
    if m:
        return m.group(1)
    return None


def extract_cn_drug_subkey(drug_code):
    """Extract ATC-4 + NMPA letter for finer disambiguation.
    Example: XC08CAL042A001... -> 'C08CA_L'
    Returns: 'ATC4_LETTER' or None.
    """
    if not drug_code or not isinstance(drug_code, str):
        return None
    drug_code = drug_code.strip()
    if not drug_code.startswith("X") or len(drug_code) < 7:
        return None
    m = re.match(r"^X([A-Z]\d{2}[A-Z]{2})([A-Z])", drug_code)
    if m:
        return f"{m.group(1)}_{m.group(2)}"
    return None


def normalize_name(name, lang="en"):
    if pd.isna(name):
        return ""

    name = str(name).lower()

    # Extract INN from "salt (as INN)" patterns
    # e.g. "amlodipine besylate (as amlodipine)" → use "amlodipine" directly
    as_match = re.search(r"\(as\s+(.+?)\)", name, re.I)
    if as_match:
        name = as_match.group(1).lower()
        return " ".join(name.split())

    # Remove contents in parentheses e.g., "Aspirin (acetylsalicylic acid)" -> "Aspirin"
    name = re.sub(r"\(.*?\)", "", name)

    # Strip common punctuation
    name = re.sub(r"[,.;:]", " ", name)

    # Remove common salts (for English/Latin script names mostly)
    if lang == "en":
        for salt_pattern in SALTS_AND_STOPWORDS:
            name = re.sub(salt_pattern, " ", name)

    # Normalize slashes (often used for combination drugs)
    name = name.replace("/", " / ")
    name = name.replace("+", " / ")

    # German-specific normalization (for DE_fixed_amount_group column)
    # New format: "53,17 -0,01 5-Fluorouracil, Gruppe 1" → need to strip leading prices first
    name = re.sub(r"^[\d,\.]+\s+[+-]?[\d,\.]+\s+", "", name)  # strip "53,17 -0,01 "
    # Strip "Gruppe N" suffix (with or without number)
    name = re.sub(r",?\s*gruppe\s*\d*\s*$", "", name)
    name = re.sub(r"\bgkv-spitzenverband\b.*$", "", name)  # Remove page header noise
    name = re.sub(
        r"^[\d]+(\.\d+)?\s*(mg|ml|g|µg)?\s*(ftbl|stabl|ijlg|ifij)?\s*", "", name
    )  # Remove dosage/form prefixes
    name = re.sub(r"\bkombinationen\b.*$", "", name)  # "DA Kombinationen von..." → strip
    name = re.sub(r",\s*andere.*$", "", name)  # "Antianämika, andere, Gruppe 1" → "Antianämika"
    name = re.sub(r"\bseite\s+\d+.*$", "", name)  # Remove "Seite X von Y" page refs

    # Strip excess whitespace
    name = " ".join(name.split())

    return name


class HeuristicMatcher:
    def __init__(self, root_df, synonym_dict_path=None):
        self.root_df = filter_meaningless_dim_drugs(root_df)
        # Pre-compute normalized English names
        self.root_df["norm_generic_name_en"] = self.root_df["generic_name_en"].apply(
            lambda x: normalize_name(x, "en")
        )

        # Build indexes for faster exact matching
        self.atc_index = {}
        for idx, row in self.root_df.iterrows():
            if pd.notna(row["atc_code"]) and row["atc_code"].strip():
                # If a drug has multiple ATC codes (maybe separated by comma), index all
                atcs = [a.strip() for a in str(row["atc_code"]).split(";")]
                for atc in atcs:
                    if atc:
                        if atc not in self.atc_index:
                            self.atc_index[atc] = []
                        self.atc_index[atc].append(row)

        self.name_index_en = {}
        for idx, row in self.root_df.iterrows():
            norm_name = row["norm_generic_name_en"]
            if norm_name:
                self.name_index_en[norm_name] = row

        # Also build indexes for specific languages if available
        self.name_index_cn = self._build_single_name_index("generic_name_cn", "zh")
        self.name_index_jp = self._build_single_name_index(
            "brand_name_jp", "jp"
        )  # brand name is all we have for JP in root

        # List of candidate string for fuzzy matching
        self.fuzzy_candidates = self.root_df["norm_generic_name_en"].dropna().unique().tolist()

        # Load synonym dictionary (normalized_name → Drug_ID)
        self.synonym_index = {}
        if synonym_dict_path is None:
            # Default path: data/02_dictionaries/resolver/drug_synonym_dict.json (via BOT002_DATA_ROOT)
            synonym_dict_path = (
                BOT002_DATA_ROOT / "02_dictionaries" / "resolver" / "drug_synonym_dict.json"
            )
        if Path(synonym_dict_path).exists():
            with open(synonym_dict_path, encoding="utf-8") as f:
                self.synonym_index = json.load(f)
            logger.info(f"Loaded {len(self.synonym_index)} synonym entries")
        else:
            logger.warning(f"Synonym dict not found at {synonym_dict_path}, skipping")

    def _build_single_name_index(self, col_name, lang):
        idx_map = {}
        if col_name in self.root_df.columns:
            for _, row in self.root_df.iterrows():
                val = row[col_name]
                if pd.notna(val) and str(val).strip():
                    norm_val = normalize_name(val, lang)
                    idx_map[norm_val] = row
        return idx_map

    def match_row(self, row, country_code):
        mapping = COUNTRY_MAPPINGS.get(
            country_code, {"name_col": f"generic_name_{country_code.lower()}"}
        )

        name_col = mapping.get("name_col")
        atc_col = mapping.get("atc_col")
        atc_extract_col = mapping.get("atc_extract_col")  # For CN embedded ATC
        lang = mapping.get("lang", "en")

        raw_name = str(row[name_col]) if name_col in row and pd.notna(row[name_col]) else ""
        raw_atc = str(row[atc_col]) if atc_col and atc_col in row and pd.notna(row[atc_col]) else ""

        # Extract embedded ATC from drug code (CN)
        if not raw_atc and atc_extract_col and atc_extract_col in row:
            extracted = extract_atc_from_cn_drug_code(str(row[atc_extract_col]))
            if extracted:
                raw_atc = extracted

        norm_name = normalize_name(raw_name, lang)

        # Tier 1: ATC Code Exact Match (or extracted ATC)
        if raw_atc:
            # Try exact ATC-5 match first
            if raw_atc in self.atc_index:
                candidates = self.atc_index[raw_atc]
                if len(candidates) == 1:
                    return {
                        "Match_Type": "ATC_Exact",
                        "Drug_ID": candidates[0]["Drug_ID"],
                        "Confidence": 1.0,
                        "Matched_Name": candidates[0]["generic_name_en"],
                    }
                else:
                    for cand in candidates:
                        if norm_name and norm_name == cand["norm_generic_name_en"]:
                            return {
                                "Match_Type": "ATC_Exact_Disambiguated",
                                "Drug_ID": cand["Drug_ID"],
                                "Confidence": 1.0,
                                "Matched_Name": cand["generic_name_en"],
                            }
                    return {
                        "Match_Type": "ATC_Multiple_Candidates",
                        "Drug_ID": candidates[0]["Drug_ID"],
                        "Confidence": 0.8,
                        "Matched_Name": candidates[0]["generic_name_en"],
                    }
            # Fallback: try ATC-4 prefix match with mandatory name disambiguation
            elif len(raw_atc) == 5:  # ATC-4 level (5 chars like C08CA)
                hits = [k for k in self.atc_index if k.startswith(raw_atc)]
                if hits:
                    # Collect all candidate drugs under this ATC-4 prefix
                    all_candidates = []
                    for h in hits:
                        all_candidates.extend(self.atc_index[h])
                    unique_drugs = {c["Drug_ID"] for c in all_candidates}

                    # If only one Drug_ID under this prefix, safe to accept
                    if len(unique_drugs) == 1:
                        cand = all_candidates[0]
                        return {
                            "Match_Type": "ATC_Prefix_Single",
                            "Drug_ID": cand["Drug_ID"],
                            "Confidence": 0.85,
                            "Matched_Name": cand["generic_name_en"],
                        }

                    # Multiple drugs share this prefix — require name disambiguation
                    if norm_name and len(norm_name) > 2:
                        best_score = 0
                        best_cand = None
                        for cand in all_candidates:
                            score = fuzz.token_set_ratio(norm_name, cand["norm_generic_name_en"])
                            if score > best_score:
                                best_score = score
                                best_cand = cand
                        if best_cand is not None and best_score >= 85:
                            return {
                                "Match_Type": f"ATC_Prefix_Disambiguated ({best_score})",
                                "Drug_ID": best_cand["Drug_ID"],
                                "Confidence": best_score / 100.0,
                                "Matched_Name": best_cand["generic_name_en"],
                            }
                    # No disambiguation possible — do NOT guess, fall through to Unmatched

        # Select the correct exact match index based on language
        exact_index = self.name_index_en
        if lang == "zh" and norm_name in self.name_index_cn:
            cand = self.name_index_cn[norm_name]
            return {
                "Match_Type": "Name_Exact_CN",
                "Drug_ID": cand["Drug_ID"],
                "Confidence": 1.0,
                "Matched_Name": cand["generic_name_en"],
            }
        elif lang == "jp" and norm_name in self.name_index_jp:
            # Very unlikely to hit exact brand name match reliably, but try anyway
            cand = self.name_index_jp[norm_name]
            return {
                "Match_Type": "Brand_Exact_JP",
                "Drug_ID": cand["Drug_ID"],
                "Confidence": 0.9,
                "Matched_Name": cand["generic_name_en"],
            }

        # Tier 2: Exact Name Match (English/Latin)
        if norm_name in exact_index:
            cand = exact_index[norm_name]
            return {
                "Match_Type": "Name_Exact_EN",
                "Drug_ID": cand["Drug_ID"],
                "Confidence": 1.0,
                "Matched_Name": cand["generic_name_en"],
            }

        # Tier 2.5: Synonym Dictionary Lookup
        if norm_name and norm_name in self.synonym_index:
            syn_drug_id = self.synonym_index[norm_name]
            syn_matches = self.root_df[self.root_df["Drug_ID"] == syn_drug_id]
            if len(syn_matches) > 0:
                cand = syn_matches.iloc[0]
                return {
                    "Match_Type": "Synonym_Exact",
                    "Drug_ID": syn_drug_id,
                    "Confidence": 0.98,
                    "Matched_Name": cand["generic_name_en"],
                }

        # Tier 3: Fuzzy Match (Only for English/Latin basis, threshold = 92)
        if lang == "en" and norm_name and len(norm_name) > 3:
            # Use token_sort_ratio instead of token_set_ratio to avoid
            # subset bias (e.g. "valsartan" matching "valsartan and nebivolol" at 100)
            best_match = process.extractOne(
                norm_name,
                self.fuzzy_candidates,
                scorer=fuzz.token_sort_ratio,
                processor=None,  # already normalized
            )

            if best_match:
                matched_str, score, _ = best_match
                # Length guard: reject matches where name lengths differ >2x
                # This prevents short names from falsely matching long combo names
                len_ratio = min(len(norm_name), len(matched_str)) / max(
                    len(norm_name), len(matched_str), 1
                )
                if score >= 92 and len_ratio >= 0.4:
                    cand = exact_index[matched_str]
                    return {
                        "Match_Type": f"Fuzzy_Name ({score:.1f})",
                        "Drug_ID": cand["Drug_ID"],
                        "Confidence": score / 100.0,
                        "Matched_Name": cand["generic_name_en"],
                    }

        # No Match found
        return {"Match_Type": "Unmatched", "Drug_ID": None, "Confidence": 0.0, "Matched_Name": None}


def process_file(raw_file_path, root_df, output_dir):
    file_path = Path(raw_file_path)
    file_name = file_path.name
    country_code = file_name.split("_")[1].split(".")[0][:2]  # handle 002_FR(2).csv -> FR

    logger.info(f"Processing {file_name} for country {country_code}")

    try:
        # Load raw file
        df = pd.read_csv(file_path, dtype=str)
        logger.info(f"Loaded {len(df)} rows from {file_name}")
    except Exception as e:
        logger.error(f"Failed to read {file_name}: {e}")
        return

    logger.info("Initializing HeuristicMatcher...")
    matcher = HeuristicMatcher(root_df)
    logger.info("HeuristicMatcher initialized.")

    # Check if necessary columns exist
    mapping = COUNTRY_MAPPINGS.get(
        country_code, {"name_col": f"generic_name_{country_code.lower()}"}
    )
    name_col = mapping.get("name_col")
    if name_col not in df.columns:
        logger.warning(
            f"Expected name column '{name_col}' not found in {file_name}. Will search for generic_name_*"
        )
        # Try finding a proxy
        potential_cols = [
            c
            for c in df.columns
            if "generic" in c.lower() or "ingredient" in c.lower() or "name" in c.lower()
        ]
        if potential_cols:
            COUNTRY_MAPPINGS[country_code] = {"name_col": potential_cols[0]}
            logger.info(f"Fell back to column: {potential_cols[0]}")
    logger.info("Applying match_row on unique values to save compute time")

    # Extract unique combinations of name and ATC to match once
    match_cols = [name_col]
    atc_col = mapping.get("atc_col")
    atc_extract_col = mapping.get("atc_extract_col")

    if atc_col and atc_col in df.columns:
        match_cols.append(atc_col)
    if atc_extract_col and atc_extract_col in df.columns:
        match_cols.append(atc_extract_col)

    unique_df = df[match_cols].drop_duplicates()
    logger.info(f"Reduced {len(df)} rows to {len(unique_df)} unique items for matching")

    unique_matches = unique_df.apply(lambda row: matcher.match_row(row, country_code), axis=1)
    unique_matches_df = pd.DataFrame(unique_matches.tolist())

    # Combine the unique query keys with their results
    unique_merged = pd.concat([unique_df.reset_index(drop=True), unique_matches_df], axis=1)

    # Merge back to original full df
    logger.info("Merging matches back to original dataframe...")
    df_result = df.merge(unique_merged, on=match_cols, how="left")

    # Segregate
    mapped_df = df_result[df_result["Drug_ID"].notna()]
    unmapped_df = df_result[df_result["Drug_ID"].isna()]

    # Report stats
    total = len(df_result)
    mapped_count = len(mapped_df)
    logger.info(
        f"Stats for {country_code}: {mapped_count}/{total} matched ({(mapped_count / total) * 100:.1f}%)"
    )

    # Save outputs
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    mapped_out = out_dir / f"mapped_staging_{country_code}.csv"
    unmapped_out = out_dir / f"unmapped_staging_{country_code}.csv"

    mapped_df.to_csv(mapped_out, index=False)
    unmapped_df.to_csv(unmapped_out, index=False)
    logger.info(f"Saved {mapped_out} and {unmapped_out}")


def main():
    parser = argparse.ArgumentParser(description="Deterministic Matcher for Phase 2")
    parser.add_argument("--root_csv", type=str, required=True, help="Path to 001_ROOT_EXPANDED.csv")
    parser.add_argument(
        "--input_csv", type=str, required=True, help="Path to raw regional file (e.g., 002_IT.csv)"
    )
    parser.add_argument(
        "--output_dir",
        type=str,
        default="../04_staging",
        help="Output directory for mapped/unmapped files",
    )

    args = parser.parse_args()

    logger.info(f"Loading root reference data from {args.root_csv}")
    root_df = pd.read_csv(args.root_csv, dtype=str)

    process_file(args.input_csv, root_df, args.output_dir)


if __name__ == "__main__":
    main()
