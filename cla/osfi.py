"""Download OSFI bank returns from the Open Government (CKAN) datastore.

Two steps:
1. Build a catalog of data point codes and labels from the latest records.
2. Resolve each metric to its code by label pattern, then download only those codes.
"""
from __future__ import annotations

import json
import re
import time

import pandas as pd
import requests

from . import config

PAGE = 32000


class CkanClient:
    def __init__(self, base: str = config.CKAN_BASE, session: requests.Session | None = None):
        self.base = base
        self.s = session or requests.Session()
        self.s.headers["User-Agent"] = "canadian-commercial-lending-analytics/1.0"

    def search(self, resource_id: str, **params) -> dict:
        params = {"resource_id": resource_id, **params}
        if "filters" in params and not isinstance(params["filters"], str):
            params["filters"] = json.dumps(params["filters"])
        for attempt in range(4):
            try:
                r = self.s.get(f"{self.base}/datastore_search", params=params, timeout=120)
                r.raise_for_status()
                body = r.json()
                if not body.get("success"):
                    raise RuntimeError(body.get("error"))
                return body["result"]
            except (requests.RequestException, RuntimeError):
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("unreachable")


def resolve_fields(field_names: list[str]) -> dict[str, str]:
    """Map logical names to the actual (bilingual) CKAN column names."""
    def pick(*keys: str) -> str | None:
        for f in field_names:
            low = f.lower()
            if all(k in low for k in keys):
                return f
        return None

    m = {
        "year": pick("calendar year") or pick("fiscal year"),
        "month": pick("calendar month"),
        "quarter": pick("fiscal quarter"),
        "id": next((f for f in field_names if f == "Id"), None),
        "name": pick("total all banks"),
        "group": next((f for f in field_names if f == "Industry Group"), None),
        "code": pick("data point address/"),
        "label": next((f for f in field_names if f == "Data Point Address Label"), None) or pick("data point address label"),
        "value": pick("measure value"),
    }
    missing = [k for k in ("year", "id", "name", "code", "label", "value") if not m[k]]
    if missing:
        raise KeyError(f"Could not find OSFI columns for {missing}. Columns seen: {field_names}")
    return m


def build_catalog(client: CkanClient, resource_id: str, sample: int = 10000) -> tuple[pd.DataFrame, dict]:
    res = client.search(resource_id, limit=sample, sort="_id desc")
    fields = [f["id"] for f in res["fields"]]
    fmap = resolve_fields(fields)
    df = pd.DataFrame(res["records"])
    cat = (df[[fmap["code"], fmap["label"]]]
           .rename(columns={fmap["code"]: "code", fmap["label"]: "label"})
           .drop_duplicates("code").sort_values("code").reset_index(drop=True))
    return cat, fmap


def resolve_metrics(catalog: pd.DataFrame, metrics: dict, return_name: str) -> pd.DataFrame:
    """Pick one data point code per metric. Raises with candidate labels if none match."""
    rows = []
    labels = catalog["label"].fillna("").str.lower()
    for metric, spec in metrics.items():
        hit = catalog[labels.str.contains(spec["pattern"], regex=True)
                      & ~labels.str.contains(spec["exclude"], regex=True)]
        if hit.empty:
            raise LookupError(
                f"{return_name}: no data point matched '{metric}' ({spec['pattern']}). "
                "Run `python -m cla.cli discover` and update the pattern in cla/config.py.")
        if len(hit) > 1:
            totals = hit[hit["label"].str.lower().str.rstrip().str.endswith("total")]
            hit = totals if not totals.empty else hit
        # the aggregate line has the shortest label among the remaining candidates
        chosen = hit.loc[hit["label"].str.len().idxmin()]
        rows.append({"return": return_name, "metric": metric, "code": chosen["code"],
                     "label": chosen["label"], "candidates": len(hit), "description": spec["desc"]})
    return pd.DataFrame(rows)


def download(client: CkanClient, resource_id: str, codes: list[str], fmap: dict) -> pd.DataFrame:
    try:
        return _download(client, resource_id, codes, fmap)
    except Exception:
        # older CKAN versions do not accept a list in filters: fetch one code at a time
        parts = [_download(client, resource_id, c, fmap) for c in codes]
        return pd.concat(parts, ignore_index=True)


def _download(client: CkanClient, resource_id: str, codes, fmap: dict) -> pd.DataFrame:
    frames, offset = [], 0
    while True:
        res = client.search(resource_id, filters={fmap["code"]: codes}, limit=PAGE, offset=offset)
        recs = res["records"]
        frames.append(pd.DataFrame(recs))
        offset += len(recs)
        if not recs or offset >= res.get("total", offset):
            break
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def tidy(raw: pd.DataFrame, fmap: dict, resolved: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Standard long format: inst_id, institution, group, date, metric, value."""
    code_to_metric = dict(zip(resolved["code"], resolved["metric"]))
    df = pd.DataFrame({
        "inst_id": raw[fmap["id"]].astype(str),
        "institution": raw[fmap["name"]].astype(str).str.strip(),
        "group": raw[fmap["group"]].astype(str) if fmap.get("group") else "",
        "code": raw[fmap["code"]].astype(str),
        "value": pd.to_numeric(raw[fmap["value"]].astype(str).str.replace(",", "", regex=False),
                               errors="coerce"),
    })
    if freq == "M":
        df["date"] = pd.to_datetime(raw[fmap["month"]].astype(str).str.strip(), format="%B %Y", errors="coerce")
    else:
        fy = pd.to_numeric(raw[fmap["year"]], errors="coerce")
        q = raw[fmap["quarter"]].astype(str).str.extract(r"Q\s*(\d)")[0].astype(float)
        month = q.map(config.FISCAL_QUARTER_END_MONTH)
        df["date"] = pd.to_datetime(dict(year=fy, month=month, day=1), errors="coerce")
    df["metric"] = df["code"].map(code_to_metric)
    df = df.dropna(subset=["metric", "date"])
    return df[["inst_id", "institution", "group", "date", "metric", "value"]]


def map_banks(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Attach a short bank code (BMO, RBC ...) and flag the all banks total."""
    names = pd.Series(df["institution"].unique())
    low = names.str.lower()
    mapping, log = {}, []
    for code, pat in config.BANKS.items():
        hit = names[low.str.match(pat)]
        how = "exact"
        if hit.empty:
            hit = names[low.str.contains(config.BANK_KEYWORDS[code], regex=False)]
            how = "keyword"
        if hit.empty:
            log.append({"bank": code, "institution": None, "match": "not found"})
            continue
        if len(hit) > 1:  # pick the largest entity by total value
            sizes = df[df["institution"].isin(hit)].groupby("institution")["value"].max()
            hit = pd.Series([sizes.idxmax()])
            how += " (largest of several)"
        mapping[hit.iloc[0]] = code
        log.append({"bank": code, "institution": hit.iloc[0], "match": how})
    df = df.copy()
    df["bank"] = df["institution"].map(mapping)
    is_total = df["institution"].str.lower().str.contains("total all banks") | (df["inst_id"] == "1000000")
    df.loc[is_total, "bank"] = "ALL"
    return df, pd.DataFrame(log)


def labels_matching(catalog: pd.DataFrame, words: list[str]) -> pd.DataFrame:
    pat = "|".join(re.escape(w.lower()) for w in words)
    return catalog[catalog["label"].str.lower().str.contains(pat, regex=True)]
