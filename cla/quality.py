"""Data quality and governance checks. Each check returns PASS, WARN or FAIL with detail."""
from __future__ import annotations

import pandas as pd

from . import config



def run_checks(facts: pd.DataFrame, bank_log: pd.DataFrame, resolved: pd.DataFrame,
               monthly: pd.DataFrame, today: pd.Timestamp | None = None, clean_log: dict | None = None) -> pd.DataFrame:
    today = today or pd.Timestamp.today()
    out = []

    def add(check, status, detail):
        out.append({"check": check, "status": status, "detail": detail})

    # 1. every peer bank found in the OSFI data
    missing = bank_log[bank_log["match"] == "not found"]["bank"].tolist()
    fuzzy = bank_log[bank_log["match"].str.startswith("keyword")]["bank"].tolist()
    add("Peer banks mapped", "FAIL" if missing else ("WARN" if fuzzy else "PASS"),
        f"missing: {missing}" if missing else (f"matched by keyword: {fuzzy}" if fuzzy else "all six matched exactly"))

    # 2. each metric resolved to a single data point
    multi = resolved[resolved["candidates"] > 1]
    unclear = multi[~multi["label"].str.lower().str.rstrip().str.endswith("total")]
    add("Metric definitions resolved", "WARN" if len(unclear) else "PASS",
        "; ".join(f"{r.metric}: picked {r.code} of {r.candidates}, check the label" for r in unclear.itertuples())
        or f"{len(resolved)} metrics, each mapped to one current line"
        + (f" ({len(multi)} chose the total over currency splits)" if len(multi) else ""))

    # 3. duplicates (removed in cleaning, keeping the latest filing)
    clean_log = clean_log or {}
    removed = clean_log.get("duplicates_removed", 0)
    left = facts.duplicated(["bank", "date", "metric"]).sum()
    add("No duplicate records", "FAIL" if left else ("WARN" if removed else "PASS"),
        f"{left} duplicates remain" if left else
        (f"{removed} duplicate filings in the source, kept the latest" if removed else "none found"))
    periods = clean_log.get("periods_removed", [])
    add("Incomplete periods excluded", "WARN" if periods else "PASS",
        "; ".join(periods) if periods else "every period has all six banks")

    # 4. missing values and negatives
    nulls = facts["value"].isna().sum()
    add("No missing values", "WARN" if nulls else "PASS", f"{nulls} blank values")
    neg = (facts["value"] < 0).sum()
    add("No negative balances", "WARN" if neg else "PASS", f"{neg} negative values")

    # 5. completeness of the monthly series
    gaps = []
    for bank, g in monthly.groupby("bank"):
        months = pd.date_range(g["date"].min(), g["date"].max(), freq="MS")
        n_missing = len(months.difference(g["date"]))
        if n_missing:
            gaps.append(f"{bank}: {n_missing}")
    add("Monthly series complete", "WARN" if gaps else "PASS", ", ".join(gaps) or "no missing months")

    # 6. bank specific jumps (acquisitions, reclassifications), measured against the system
    from .analysis import EVENT_THRESHOLD, one_off_events
    ev = one_off_events(monthly)
    add(f"Bank specific jumps over {EVENT_THRESHOLD:.0%} explained", "WARN" if len(ev) else "PASS",
        "; ".join(f"{r.bank} {r.date:%b %Y} ({r.change:+.0%} vs system {r.system_change:+.0%})" for r in ev.itertuples())
        or "none")

    # 7. reconciliation: Big Six cannot exceed the all banks total
    piv = monthly.pivot_table(index="date", columns="bank", values="commercial_lending")
    if "ALL" in piv:
        peers = [b for b in config.BANKS if b in piv]
        over = piv[piv[peers].sum(axis=1) > piv["ALL"] * 1.001]
        add("Big Six total reconciles to all banks", "FAIL" if len(over) else "PASS",
            f"{len(over)} months where Big Six exceed the system total" if len(over) else "Big Six within system total every month")
    else:
        add("Big Six total reconciles to all banks", "WARN", "all banks total not found")

    # 8. units: OSFI reports in C$ thousands, so system assets should be trillions of dollars
    sys_assets = monthly[monthly["bank"] == "ALL"]["total_assets"].dropna()
    if len(sys_assets):
        v = sys_assets.iloc[-1]
        ok = 1e9 <= v <= 3e10
        add("Units look like C$ thousands", "PASS" if ok else "WARN",
            f"latest system total assets = {v:,.0f} (thousands)")

    # 9. freshness
    latest = monthly["date"].max()
    lag = (today.year - latest.year) * 12 + today.month - latest.month
    add("Data is current", "PASS" if lag <= 4 else "WARN", f"latest month {latest:%b %Y}, {lag} months old")

    return pd.DataFrame(out)
