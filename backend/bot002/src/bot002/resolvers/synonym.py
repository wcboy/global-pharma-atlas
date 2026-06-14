"""
USAN to INN synonym bridge (Tier 0 matching).

US drugs often use USAN names while Dim_Drug stores WHO INN names.
This bridge resolves known divergences before calling HeuristicMatcher.

Format: {normalized_usan_or_alias: canonical_inn}
All keys are lowercase, stripped.
"""

# fmt: off
USAN_TO_INN = {
    # USAN / US-preferred → WHO INN
    "acetaminophen":        "paracetamol",
    "leuprolide":           "leuprorelin",
    "epinephrine":          "adrenaline",
    "norepinephrine":       "noradrenaline",
    "lidocaine":            "lignocaine",
    "aluminum":             "aluminium",
    "albuterol":            "salbutamol",
    "ipratropium bromide":  "ipratropium",
    "methylprednisolone":   "methylprednisolone",  # same but common variant
    "doxorubicin":          "doxorubicin",
    "furosemide":           "furosemide",
    "meperidine":           "pethidine",
    "methadone":            "methadone",
    "propoxyphene":         "dextropropoxyphene",
    "pamidronate":          "pamidronic acid",
    "zoledronate":          "zoledronic acid",
    "ibandronate":          "ibandronic acid",
    "alendronate":          "alendronic acid",
    "risedronate":          "risedronic acid",
    "estrogen":             "estrogen",
    "estradiol":            "estradiol",
    "estriol":              "estriol",
    "progestins":           "progestogen",
    "epoetin alfa":         "epoetin alfa",
    "filgrastim":           "filgrastim",
    "sargramostim":         "molgramostim",
    "pegfilgrastim":        "pegfilgrastim",
    "darbepoetin alfa":     "darbepoetin alfa",
    "adalimumab":           "adalimumab",
    "infliximab":           "infliximab",
    "etanercept":           "etanercept",
    "rituximab":            "rituximab",
    "trastuzumab":          "trastuzumab",
    "bevacizumab":          "bevacizumab",
    "cetuximab":            "cetuximab",
    "pertuzumab":           "pertuzumab",
    "pembrolizumab":        "pembrolizumab",
    "nivolumab":            "nivolumab",
    "ipilimumab":           "ipilimumab",
    "atezolizumab":         "atezolizumab",
    "ixekizumab":           "ixekizumab",
    "secukinumab":          "secukinumab",
    "ustekinumab":          "ustekinumab",
    "dupilumab":            "dupilumab",
    "benralizumab":         "benralizumab",
    "mepolizumab":          "mepolizumab",
    "omalizumab":           "omalizumab",
    "denosumab":            "denosumab",
    "ranibizumab":          "ranibizumab",
    "aflibercept":          "aflibercept",
    "abatacept":            "abatacept",
    "natalizumab":          "natalizumab",
    "vedolizumab":          "vedolizumab",
    "golimumab":            "golimumab",
    "certolizumab pegol":   "certolizumab pegol",
    # Chemo / oncology
    "cisplatin":            "cisplatin",
    "carboplatin":          "carboplatin",
    "oxaliplatin":          "oxaliplatin",
    "paclitaxel":           "paclitaxel",
    "docetaxel":            "docetaxel",
    "irinotecan":           "irinotecan",
    "gemcitabine":          "gemcitabine",
    "pemetrexed":           "pemetrexed",
    "vincristine":          "vincristine",
    "vinblastine":          "vinblastine",
    "etoposide":            "etoposide",
    "methotrexate":         "methotrexate",
    "fluorouracil":         "fluorouracil",
    "capecitabine":         "capecitabine",
    # Antiinfectives
    "amphotericin b":       "amphotericin b",
    "vancomycin":           "vancomycin",
    # Reverse: INN → USAN (for lookup from INN side)
    "paracetamol":          "paracetamol",
    "leuprorelin":          "leuprorelin",
    "adrenaline":           "adrenaline",
    "noradrenaline":        "noradrenaline",
    "lignocaine":           "lignocaine",
    "salbutamol":           "salbutamol",
    "pethidine":            "pethidine",
}
# fmt: on

# Also allow reverse lookups: INN → INN (passthrough for non-US countries)
INN_PASSTHROUGH = {v for v in USAN_TO_INN.values()}


def resolve_usan(name: str) -> str:
    """
    Given a drug name (possibly USAN), return the WHO INN equivalent.
    If no mapping found, return the original name unchanged.
    """
    if not name:
        return name
    key = name.strip().lower()
    return USAN_TO_INN.get(key, name)


def get_all_aliases(inn: str) -> list:
    """Return all USAN aliases that map to this INN."""
    target = inn.strip().lower()
    return [k for k, v in USAN_TO_INN.items() if v == target and k != target]
