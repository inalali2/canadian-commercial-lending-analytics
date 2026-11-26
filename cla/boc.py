"""Bank of Canada Valet API: policy rate, averaged to monthly."""
from __future__ import annotations

import pandas as pd
import requests

from . import config


def fetch_series(series: str, start: str, session: requests.Session | None = None) -> pd.Series:
    s = session or requests.Session()
    r = s.get(config.BOC_VALET.format(series=series), params={"start_date": start}, timeout=60)
    r.raise_for_status()
    obs = r.json().get("observations", [])
    idx = pd.to_datetime([o["d"] for o in obs])
    vals = pd.to_numeric([o.get(series, {}).get("v") for o in obs], errors="coerce")
    return pd.Series(vals, index=idx, name=series).dropna()


def policy_rate_monthly(start_year: int = config.START_YEAR) -> pd.DataFrame:
    s = fetch_series(config.BOC_SERIES["policy_rate"], f"{start_year}-01-01")
    m = s.resample("MS").mean()
    return m.rename("policy_rate").reset_index().rename(columns={"index": "date"})
