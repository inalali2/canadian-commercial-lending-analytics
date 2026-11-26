"""Project settings: data sources, peer banks and the metrics we track.

All OSFI data comes from the Open Government (CKAN) datastore. Field names and
data point labels are resolved at run time by pattern, so small changes in the
published labels do not break the pipeline. Every resolution is logged to
data/processed/resolved_datapoints.csv for review.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
DB_PATH = DATA_PROCESSED / "lending.db"
SQL_DIR = ROOT / "sql"

CKAN_BASE = "https://open.canada.ca/data/en/api/3/action"
OSFI_DATASET = "91ed76b4-a1a2-4f87-9c4c-59cd64f7a9de"

# OSFI returns for banks (resource ids on open.canada.ca)
RESOURCES = {
    "M4": "d0f6040e-671c-4301-a235-e9e7ba164604",  # Consolidated Balance Sheet, monthly
    "E3": "1f86e088-7d29-49c2-94de-ddbfe6559725",  # Allowances for Expected Credit Losses, quarterly
}

# Big Six peer group. Matched against OSFI institution names (case insensitive).
BANKS = {
    "BMO": r"^bank of montreal$",
    "RBC": r"^royal bank of canada$",
    "TD": r"^(the )?toronto-dominion bank$",
    "BNS": r"^(the )?bank of nova scotia$",
    "CIBC": r"^canadian imperial bank of commerce$",
    "NBC": r"^national bank of canada$",
}
# Keyword fallback if an exact name is not found
BANK_KEYWORDS = {
    "BMO": "bank of montreal",
    "RBC": "royal bank",
    "TD": "toronto-dominion",
    "BNS": "nova scotia",
    "CIBC": "imperial bank of commerce",
    "NBC": "national bank of canada",
}
FOCUS_BANK = "BMO"

# Metrics resolved from data point labels (lower case regex).
# "prefer_total" picks the label ending in ", total" when several match.
M4_METRICS = {
    "business_loans": {
        "pattern": r"non-mortgage loans.*for business purposes",
        "exclude": r"non[- ]business",
        "desc": "Non-mortgage loans to individuals and others for business purposes, net of allowances",
    },
    "nonres_mortgages": {
        "pattern": r"mortgages.*non-residential",
        "exclude": r"^$",
        "desc": "Non-residential (commercial) mortgages, net of allowances",
    },
    "total_assets": {
        "pattern": r"total assets, total$",
        "exclude": r"^$",
        "desc": "Total assets",
    },
}

# E3 reports two lines per stage: the allowance ("Expected Credit Losses") and the loan
# amount ("recorded investment"). We take both, for all loans and for commercial real estate.
_E3_SCOPES = {
    "total": ("allowances for expected credit losses, total, ", "all loans", False),
    "cre": ("allowances for expected credit losses, loans, mortgage loans, non-residential, ",
            "non-residential (commercial real estate) mortgages", True),
}
_E3_KINDS = {"ecl": ("expected credit losses", "allowance"), "loans": ("recorded investment", "loan amount")}
_STAGES = {"s1": "stage i", "s2": "stage ii", "s3": "stage iii"}
E3_METRICS = {
    f"{kind}_{scope}_{st}": {
        "pattern": prefix + stage + ", " + suffix,
        "exclude": r"^$",
        "optional": optional or kind == "loans",
        "desc": f"{what.capitalize()}, {stage.title()}, {scope_desc}",
    }
    for scope, (prefix, scope_desc, optional) in _E3_SCOPES.items()
    for kind, (suffix, what) in _E3_KINDS.items()
    for st, stage in _STAGES.items()
}

# Bank of Canada Valet series
BOC_VALET = "https://www.bankofcanada.ca/valet/observations/{series}/json"
BOC_SERIES = {"policy_rate": "V39079"}  # Target for the overnight rate

# Canadian bank fiscal quarters end in Jan, Apr, Jul and Oct (fiscal year ends Oct 31).
FISCAL_QUARTER_END_MONTH = {1: 1, 2: 4, 3: 7, 4: 10}

START_YEAR = 2018  # IFRS 9 era; OSFI line items were redefined around then
