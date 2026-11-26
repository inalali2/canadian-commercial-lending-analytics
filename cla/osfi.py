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


def build_catalog(client: CkanClient, resource_id: str) -> tuple[pd.DataFrame, dict]:
    """Every distinct data point (code and label) in the return, with the years it covers.

    OSFI changed codes and wording over time (for example when IFRS 9 replaced
    "allowance for impairment" with "allowance for expected credit losses"), so the
    year range lets us pick the version that is reported today.
    """
    head = client.search(resource_id, limit=1)
    fmap = resolve_fields([f["id"] for f in head["fields"]])
    cols = [fmap["code"], fmap["label"], fmap["year"]]
    # Only recent years are needed to find the lines reported today, which keeps the list small.
    recent = [str(y) for y in range(pd.Timestamp.today().year - 1, pd.Timestamp.today().year + 1)]
    frames = _page_all(client, resource_id, fields=",".join(cols), distinct="true",
                       filters={fmap["year"]: recent})
    if not frames:  # year filter not accepted: fall back to the whole history
        frames = _page_all(client, resource_id, fields=",".join(cols), distinct="true")
    df = pd.concat(frames, ignore_index=True)
    df = df.rename(columns={fmap["code"]: "code", fmap["label"]: "label", fmap["year"]: "year"})
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    cat = (df.groupby(["code", "label"], as_index=False)["year"].agg(first_year="min", last_year="max")
             .sort_values("code").reset_index(drop=True))
    return cat, fmap


def _page_all(client: CkanClient, resource_id: str, **params) -> list[pd.DataFrame]:
    """Read every page. The server may cap the page size below what we ask for,
    so keep going until an empty page or the reported total is reached."""
    frames, offset, page_size = [], 0, 0
    while True:
        try:
            res = client.search(resource_id, limit=PAGE, offset=offset, **params)
        except Exception:
            if offset == 0:
                return []
            raise
        recs = res["records"]
        if not recs:
            break
        frames.append(pd.DataFrame(recs))
        offset += len(recs)
        page_size = max(page_size, len(recs))
        if len(recs) < page_size:  # a short page is the last page
            break
        if offset % 5000 < len(recs):
            print(f"      ... {offset:,} rows")
    return frames


def resolve_metrics(catalog: pd.DataFrame, metrics: dict, return_name: str) -> pd.DataFrame:
    """Pick one data point code per metric. Raises with candidate labels if none match."""
    rows = []
    labels = catalog["label"].fillna("").str.lower()
    for metric, spec in metrics.items():
        hit = catalog[labels.str.contains(spec["pattern"], regex=True)
                      & ~labels.str.contains(spec["exclude"], regex=True)]
        if hit.empty and spec.get("optional"):
            print(f"[{return_name}]   {metric:<18} -> not found, skipped (optional)")
            continue
        if hit.empty:
            raise LookupError(
                f"{return_name}: no data point matched '{metric}' ({spec['pattern']}). "
                "Run `python -m cla.cli discover` and update the pattern in cla/config.py.")
        if len(hit) > 1 and "last_year" in hit:
            hit = hit[hit["last_year"] == hit["last_year"].max()]  # currently reported version
        if len(hit) > 1:
            totals = hit[hit["label"].str.lower().str.rstrip().str.endswith("total")]
            hit = totals if not totals.empty else hit
        # the aggregate line has the shortest label among the remaining candidates
        chosen = hit.loc[hit["label"].str.len().idxmin()]
        rows.append({"return": return_name, "metric": metric, "code": chosen["code"],
                     "label": chosen["label"], "candidates": len(hit), "description": spec["desc"],
                     "first_year": chosen.get("first_year"), "last_year": chosen.get("last_year")})
    return pd.DataFrame(rows)


def download(client: CkanClient, resource_id: str, codes: list[str], fmap: dict) -> pd.DataFrame:
    try:
        return _download(client, resource_id, codes, fmap)
    except Exception:
        # older CKAN versions do not accept a list in filters: fetch one code at a time
        parts = [_download(client, resource_id, c, fmap) for c in codes]
        return pd.concat(parts, ignore_index=True)


def _download(client: CkanClient, resource_id: str, codes, fmap: dict) -> pd.DataFrame:
    years = [str(y) for y in range(config.START_YEAR, pd.Timestamp.today().year + 1)]
    frames = _page_all(client, resource_id, filters={fmap["code"]: codes, fmap["year"]: years})
    if not frames:
        frames = _page_all(client, resource_id, filters={fmap["code"]: codes})
    if not frames:
        raise RuntimeError(f"No records returned for {codes}")
    return pd.concat(frames, ignore_index=True)


def tidy(raw: pd.DataFrame, fmap: dict, resolved: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Standard long format: inst_id, institution, group, date, metric, value."""
    code_to_metric = dict(zip(resolved["code"], resolved["metric"]))
    df = pd.DataFrame({
        "rec_id": pd.to_numeric(raw["_id"], errors="coerce") if "_id" in raw else range(len(raw)),
        "inst_id": raw[fmap["id"]].astype(str),
        "institution": raw[fmap["name"]].astype(str).str.strip(),
        "group": raw[fmap["group"]].astype(str) if fmap.get("group") else "",
        "code": raw[fmap["code"]].astype(str),
        "value": pd.to_numeric(raw[fmap["value"]].astype(str).str.replace(",", "", regex=False),
                               errors="coerce"),
    })
    if freq == "M":
        src = raw[fmap["month"]] if fmap.get("month") else raw[fmap["year"]]
        df["date"] = parse_month(src, raw[fmap["year"]])
    else:
        src = raw[fmap["quarter"]]
        df["date"] = parse_quarter(src, raw[fmap["year"]])
    bad = df["date"].isna().mean()
    if bad > 0.5:
        examples = src.astype(str).drop_duplicates().head(5).tolist()
        raise ValueError(f"Could not read dates for {bad:.0%} of rows. Example values: {examples}. "
                         "Paste this message so the date format can be added.")
    df["metric"] = df["code"].map(code_to_metric)
    df = df.dropna(subset=["metric", "date"])
    return df[["rec_id", "inst_id", "institution", "group", "date", "metric", "value"]]


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
_MONTHS.update({k[:3]: v for k, v in list(_MONTHS.items())})
_MONTHS.update({"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
                "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
                "decembre": 12})


def parse_month(month: pd.Series, year: pd.Series) -> pd.Series:
    """Read a month field in any of the formats OSFI has used:
    'October 2026', 'Oct-26', '2026-10', '2026-10-31', '10', 'October / Octobre'."""
    m = month.astype(str).str.strip()
    for fmt in ("%B %Y", "%b %Y", "%Y-%m", "%Y-%m-%d", "%Y%m", "%b-%y", "%B-%y", "%m/%Y", "%Y/%m"):
        d = pd.to_datetime(m, format=fmt, errors="coerce")
        if d.notna().mean() > 0.9:
            return d.dt.to_period("M").dt.to_timestamp()
    low = m.str.lower()
    name = low.str.extract(r"([a-zéû]+)")[0].map(_MONTHS)
    num = pd.to_numeric(low.str.extract(r"(?<!\d)(\d{1,2})(?!\d)")[0], errors="coerce")
    mon = name.fillna(num.where(num.between(1, 12)))
    yr = pd.to_numeric(low.str.extract(r"((?:19|20)\d{2})")[0], errors="coerce")
    yr = yr.fillna(pd.to_numeric(year, errors="coerce"))
    return pd.to_datetime(dict(year=yr, month=mon, day=1), errors="coerce")


def parse_quarter(quarter: pd.Series, year: pd.Series) -> pd.Series:
    """Fiscal quarter ('Q4 - 2026', 'Q4', '4', '2026Q4') to the quarter end month."""
    q = quarter.astype(str).str.upper().str.strip()
    qn = pd.to_numeric(q.str.extract(r"Q\s*([1-4])")[0], errors="coerce")
    qn = qn.fillna(pd.to_numeric(q.str.extract(r"^([1-4])$")[0], errors="coerce"))
    yr = pd.to_numeric(q.str.extract(r"((?:19|20)\d{2})")[0], errors="coerce")
    yr = yr.fillna(pd.to_numeric(year, errors="coerce"))
    month = qn.map(config.FISCAL_QUARTER_END_MONTH)
    return pd.to_datetime(dict(year=yr, month=month, day=1), errors="coerce")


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


def clean(facts: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Remove duplicates and periods that are not complete yet.

    - Duplicates (a bank refiling the same period) keep the latest record.
    - OSFI publishes a month's data as banks file, so the newest month can be partial.
      Keep only periods where all six peers reported every metric, and drop an
      all banks total that is smaller than the Big Six it should contain.
    """
    log = {}
    f = facts.sort_values("rec_id")
    dup = f.duplicated(["bank", "date", "metric"], keep="last")
    log["duplicates_removed"] = int(dup.sum())
    f = f[~dup]

    peers = list(config.BANKS)
    trimmed = []
    present = set(f["metric"].unique())
    m4_group = set(config.M4_METRICS)
    e3_group = {m for m in present if m.startswith(("ecl_", "loans_"))}
    for group, required in ((m4_group, sorted(m4_group & present)),
                            (e3_group, sorted(m for m in present if m.startswith("ecl_total")))):
        if not required:
            continue
        part = f[f["metric"].isin(required) & f["bank"].isin(peers)][["date", "bank", "metric"]].drop_duplicates()
        counts = part.groupby("date").size()
        complete = counts[counts == len(peers) * len(required)].index
        if len(complete) == 0:
            continue
        last = complete.max()
        late = f["metric"].isin(group) & (f["date"] > last)
        if late.any():
            months = sorted(f.loc[late, "date"].unique())
            trimmed.append(", ".join(pd.Timestamp(d).strftime("%b %Y") for d in months) + f" (incomplete, kept up to {last:%b %Y})")
        f = f[~late]
    # all banks total must cover the Big Six
    m4 = f[f["metric"].isin(["business_loans", "nonres_mortgages"])]
    tot = m4.groupby(["date", m4["bank"] == "ALL"])["value"].sum().unstack()
    if True in tot and False in tot:
        bad = tot.index[tot[True] < tot[False] * 0.999]
        if len(bad):
            trimmed.append("all banks total for " + ", ".join(d.strftime("%b %Y") for d in bad) + " (incomplete)")
            f = f[~((f["bank"] == "ALL") & f["date"].isin(bad))]
    log["periods_removed"] = trimmed
    return f, log
