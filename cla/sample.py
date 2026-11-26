"""Synthetic OSFI-shaped data and a fake CKAN client, for tests and offline demos.

Numbers here are made up. They only mimic the structure of the real returns
(bilingual column names, data point codes and labels, text values with commas).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

M4_FIELDS = ["Calendar Year/Annee civile", "Calendar Month/Mois civil", "Id",
             "Total All Banks/Total Industry Groups/FIs", "Total Banques/Total des groupe sectoriel/IFFs",
             "Industry Group", "Groupe Sectoriel", "Return/Releve", "Return Title", "Titre du releve",
             "Data Point Address/Adresse de point de donnee", "Data Point Address Label",
             "Libelle de l'adresse du point de donnees", "FI Inactive Date/Date d'inactivite IFF",
             "Measure Value/Valeur de mesure"]
E3_FIELDS = ["Fiscal Year/Annee fiscale", "Fiscal Quarter", "Trimestre fiscal"] + M4_FIELDS[2:]

M4_POINTS = {
    "0533": ("M4, assets, loans, non-mortgage loans, less allowance for expected credit losses, to individuals for non-business purposes, total", None),
    "0571": ("M4, assets, loans, non-mortgage loans, less allowance for expected credit losses, to individuals and others for business purposes, foreign currency", 0.3),
    "0572": ("M4, assets, loans, non-mortgage loans, less allowance for expected credit losses, to individuals and others for business purposes, total", 1.0),
    "2117": ("Consolidated monthly balance sheet: assets, loans, mortgages less allowance for impairment, non-residential, total", 0.3),
    "0545": ("M4, assets, loans, mortgages, less allowance for expected credit losses, non-residential, total", 0.35),
    "0544": ("M4, assets, loans, mortgages, less allowance for expected credit losses, non-residential, foreign currency", 0.1),
    "0563": ("Consolidated monthly balance sheet: assets, total assets, foreign currency", 1.2),
    "1045": ("Consolidated monthly balance sheet: assets, total assets, total", 4.5),
}
E3_POINTS = {
    "3005": "E3, Allowances for expected credit losses, loans, non-mortgage loans, to individuals for non-business purposes, Stage I, Expected Credit Losses",
    "3016": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage I, Expected Credit Losses",
    "3035": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage II, Expected Credit Losses",
    "3054": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage III, Expected Credit Losses",
    "3019": "E3, Allowances for expected credit losses, total, Stage I, Expected Credit Losses",
    "3038": "E3, Allowances for expected credit losses, total, Stage II, Expected Credit Losses",
    "3057": "E3, Allowances for expected credit losses, total, Stage III, Expected Credit Losses",
    "3313": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage I, recorded investment",
    "3364": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage II, recorded investment",
    "3415": "E3, Allowances for expected credit losses, loans, mortgage loans, non-residential, Stage III, recorded investment",
    "3316": "E3, Allowances for expected credit losses, total, Stage I, recorded investment",
    "3367": "E3, Allowances for expected credit losses, total, Stage II, recorded investment",
    "3418": "E3, Allowances for expected credit losses, total, Stage III, recorded investment",
}
BANKS = [("1000000", "Total All Banks", "All Banks"),
         ("2001", "Bank of Montreal", "Domestic Banks"),
         ("2002", "Royal Bank of Canada", "Domestic Banks"),
         ("2003", "The Toronto-Dominion Bank", "Domestic Banks"),
         ("2004", "The Bank of Nova Scotia", "Domestic Banks"),
         ("2005", "Canadian Imperial Bank of Commerce", "Domestic Banks"),
         ("2006", "National Bank of Canada", "Domestic Banks"),
         ("2007", "Example Regional Bank", "Domestic Banks")]
SIZE = {"2001": 150, "2002": 230, "2003": 200, "2004": 170, "2005": 120, "2006": 70, "2007": 15}


def _fmt(v: float) -> str:
    return f"{v:,.2f}"


def make_m4(start="2015-01-01", end="2026-10-01", seed=7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    months = pd.date_range(start, end, freq="MS")
    rows = []
    paths = {}
    for bid, _, _ in BANKS[1:]:
        g = rng.normal(0.006, 0.01, len(months))
        level = SIZE[bid] * 1e6 * np.exp(np.cumsum(g))  # thousands of dollars
        if bid == "2001":  # an acquisition style jump, so the quality check has something to flag
            level[months >= "2023-02-01"] *= 1.35
        paths[bid] = level
    paths["1000000"] = sum(paths.values()) * 1.15
    for bid, name, grp in BANKS:
        for i, m in enumerate(months):
            for code, (label, mult) in M4_POINTS.items():
                if code == "2117" and m.year > 2017:
                    continue  # old, pre IFRS 9 version of the line, no longer reported
                base = paths[bid][i]
                v = base * (mult if mult is not None else 0.4)
                rows.append([str(m.year), m.strftime("%B %Y"), bid, name, name, grp, grp, "M4",
                             "Consolidated Balance Sheet", "Bilan consolidé", code, label, label, "9999-12-31", _fmt(v)])
    df = pd.DataFrame(rows, columns=M4_FIELDS)
    df.insert(0, "_id", range(1, len(df) + 1))
    return df


def make_e3(start_fy=2018, end_fy=2026, seed=11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for bid, name, grp in BANKS:
        scale = (SIZE.get(bid, 1000)) * 1e3
        for fy in range(start_fy, end_fy + 1):
            for q in range(1, 5):
                s1 = scale * rng.uniform(0.9, 1.1)
                s2 = scale * rng.uniform(0.6, 1.0)
                s3 = scale * rng.uniform(0.4, 0.8)
                l1, l2, l3 = scale * 400 * rng.uniform(0.95, 1.05), scale * 40 * rng.uniform(0.8, 1.2), scale * 4 * rng.uniform(0.7, 1.3)
                vals = {"3005": s1 * 0.3, "3016": s1 * 0.1, "3035": s2 * 0.1, "3054": s3 * 0.12,
                        "3019": s1, "3038": s2, "3057": s3,
                        "3313": l1 * 0.1, "3364": l2 * 0.12, "3415": l3 * 0.15,
                        "3316": l1, "3367": l2, "3418": l3}
                for code, label in E3_POINTS.items():
                    rows.append([str(fy), f"Q{q} - {fy}", f"T{q} - {fy}", bid, name, name, grp, grp, "E3",
                                 "Return of Allowances for Expected Credit Losses", "Relevé", code, label, label,
                                 "9999-12-31", _fmt(vals[code])])
    df = pd.DataFrame(rows, columns=E3_FIELDS)
    df.insert(0, "_id", range(1, len(df) + 1))
    return df


def sample_rates(start="2015-01-01", end="2026-10-01") -> pd.DataFrame:
    d = pd.date_range(start, end, freq="MS")
    r = np.clip(1.0 + 2.5 * np.sin(np.linspace(0, 3.5, len(d))), 0.25, 5.0)
    return pd.DataFrame({"date": d, "policy_rate": r.round(2)})


class FakeCkan:
    """Answers datastore_search calls from in-memory frames, like the real API."""

    def __init__(self, tables: dict[str, pd.DataFrame], page_cap: int = 100):
        self.tables = tables
        self.page_cap = page_cap  # the real server returns at most this many rows per call
        self.calls = 0

    def search(self, resource_id, limit=100, offset=0, sort=None, filters=None, fields=None, distinct=None, **_):
        self.calls += 1
        df = self.tables[resource_id]
        if filters:
            for k, v in filters.items():
                df = df[df[k].astype(str).isin([str(x) for x in (v if isinstance(v, list) else [v])])]
        if fields:
            df = df[fields.split(",")]
            if str(distinct).lower() == "true":
                df = df.drop_duplicates()
        if sort == "_id desc":
            df = df.sort_values("_id", ascending=False)
        page = df.iloc[offset: offset + min(limit, self.page_cap)]
        cols = [c for c in self.tables[resource_id].columns if c != "_id"]
        return {"fields": [{"id": "_id", "type": "int"}] + [{"id": c, "type": "text"} for c in cols],
                "records": page.to_dict("records"), "total": len(df)}
