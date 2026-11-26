"""Peer benchmarking: where BMO stands against the other Big Six banks."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, db

PEERS = list(config.BANKS)


def load_frames(con) -> dict[str, pd.DataFrame]:
    return {
        "monthly": db.query(con, "SELECT * FROM v_monthly"),
        "growth": db.query(con, "SELECT * FROM v_growth"),
        "share": db.query(con, "SELECT * FROM v_share"),
        "credit": db.query(con, "SELECT * FROM v_credit"),
        "rates": db.query(con, "SELECT * FROM rates") if _has(con, "rates") else pd.DataFrame(),
    }


def _has(con, table) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone() is not None


def _cagr(series: pd.Series, years: int) -> float:
    s = series.dropna()
    if len(s) < years * 12 + 1:
        return np.nan
    end, start = s.iloc[-1], s.iloc[-(years * 12 + 1)]
    return (end / start) ** (1 / years) - 1 if start > 0 else np.nan


def snapshot(f: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.Timestamp, pd.Timestamp | None]:
    """One row per bank at the latest month, plus credit metrics at the latest quarter."""
    g, sh, cr = f["growth"], f["share"], f["credit"]
    latest = g[g["bank"].isin(PEERS)]["date"].max()
    rows = []
    for bank in PEERS:
        gb = g[g["bank"] == bank].sort_values("date").set_index("date")
        sb = sh[sh["bank"] == bank].sort_values("date").set_index("date")
        if latest not in gb.index:
            continue
        cur = gb.loc[latest]
        share_now = sb["share_of_big6"].get(latest, np.nan)
        prior = latest - pd.DateOffset(months=12)
        share_prior = sb["share_of_big6"].get(prior, np.nan)
        rows.append({
            "bank": bank,
            "commercial_lending_bn": cur["commercial_lending"] / 1e6,
            "business_loans_bn": cur["business_loans"] / 1e6 if pd.notna(cur["business_loans"]) else np.nan,
            "yoy_growth": cur["commercial_yoy"],
            "cagr_3y": _cagr(gb["commercial_lending"], 3),
            "share_of_big6": share_now,
            "share_change_12m_pp": (share_now - share_prior) * 100,
            "commercial_share_of_assets": cur["commercial_share_of_assets"],
            "organic_yoy": organic_growth(f, bank).get(latest, np.nan),
            "organic_cagr_3y": organic_cagr(f, bank, 3),
        })
    snap = pd.DataFrame(rows)

    credit_date = None
    if not cr.empty:
        crp = cr[cr["bank"].isin(PEERS)].dropna(subset=["ecl_total"])
        if not crp.empty:
            credit_date = crp["date"].max()
            last = crp[crp["date"] == credit_date][["bank", "impaired_loan_ratio", "stage2_loan_share",
                                                     "stage3_coverage", "ecl_to_loans_bps", "stage2_share",
                                                     "stage3_share", "cre_impaired_ratio", "cre_stage3_share"]]
            snap = snap.merge(last, on="bank", how="left")
    snap["rank_size"] = snap["commercial_lending_bn"].rank(ascending=False).astype(int)
    snap["rank_growth"] = snap["yoy_growth"].rank(ascending=False, na_option="bottom").astype(int)
    return snap.sort_values("commercial_lending_bn", ascending=False).reset_index(drop=True), latest, credit_date


def peer_median_growth(f) -> pd.DataFrame:
    g = f["growth"]
    g = g[g["bank"].isin(PEERS)]
    piv = g.pivot_table(index="date", columns="bank", values="commercial_yoy")
    others = [b for b in PEERS if b != config.FOCUS_BANK and b in piv]
    out = pd.DataFrame({config.FOCUS_BANK: piv.get(config.FOCUS_BANK),
                        "Peer median": piv[others].median(axis=1)})
    return out.dropna(how="all")


EVENT_THRESHOLD = 0.08  # bank moves this much more than the whole system in one month


def one_off_events(monthly: pd.DataFrame, threshold: float = EVENT_THRESHOLD) -> pd.DataFrame:
    """Months where one bank's commercial lending jumped far more than the system.

    Comparing with the all banks total separates bank specific events (acquisitions,
    reclassifications) from market wide moves such as the March 2020 credit line draws.
    """
    piv = monthly.pivot_table(index="date", columns="bank", values="commercial_lending").sort_index()
    mom = piv.pct_change(fill_method=None)
    system = mom["ALL"] if "ALL" in mom else mom[[b for b in PEERS if b in mom]].median(axis=1)
    rows = []
    for b in [b for b in PEERS if b in mom]:
        excess = mom[b] - system
        for d in excess[excess.abs() > threshold].index:
            rows.append({"bank": b, "date": d, "change": mom.at[d, b], "system_change": system[d],
                         "excess": excess[d]})
    return pd.DataFrame(rows, columns=["bank", "date", "change", "system_change", "excess"])


def _adjusted_mom(f, bank: str) -> pd.Series:
    """Monthly growth with one-off event months replaced by the system's growth."""
    m = f["monthly"]
    piv = m.pivot_table(index="date", columns="bank", values="commercial_lending").sort_index()
    mom = piv.pct_change(fill_method=None)
    system = mom["ALL"] if "ALL" in mom else mom[[b for b in PEERS if b in mom]].median(axis=1)
    out = mom[bank].copy()
    ev = one_off_events(m)
    for d in ev.loc[ev["bank"] == bank, "date"]:
        out[d] = system[d]
    return out


def organic_growth(f, bank: str = config.FOCUS_BANK) -> pd.Series:
    """Year over year growth excluding one-off events (see one_off_events)."""
    return (1 + _adjusted_mom(f, bank)).rolling(12).apply(lambda x: x.prod(), raw=True) - 1


def organic_cagr(f, bank: str, years: int = 3) -> float:
    mom = _adjusted_mom(f, bank).dropna()
    n = years * 12
    if len(mom) < n:
        return np.nan
    return float((1 + mom.iloc[-n:]).prod() ** (1 / years) - 1)


def rate_sensitivity(f) -> dict:
    """Correlation between the policy rate and system business loan growth 6 months later."""
    r, g = f["rates"], f["growth"]
    if r.empty:
        return {}
    sys = g[g["bank"] == "ALL"].set_index("date")["business_loans_yoy"].dropna()
    rate = r.set_index("date")["policy_rate"]
    rate_chg = rate.diff(12)
    df = pd.concat({"loan_growth": sys, "rate_change_12m_lag6": rate_chg.shift(6)}, axis=1, sort=True).dropna()
    if len(df) < 24:
        return {}
    return {"corr": df.corr().iloc[0, 1], "n_months": len(df),
            "start": df.index.min(), "end": df.index.max()}


def insights(snap: pd.DataFrame, latest, credit_date, rate: dict, focus: str = config.FOCUS_BANK,
             events: pd.DataFrame | None = None) -> list[str]:
    """Plain sentences built only from the numbers above."""
    if focus not in set(snap["bank"]):
        return [f"{focus} was not found in the data."]
    b = snap.set_index("bank").loc[focus]
    others = snap[snap["bank"] != focus]
    med = others.median(numeric_only=True)
    n = len(snap)
    lines = [
        f"As of {latest:%B %Y}, {focus} holds C${b.commercial_lending_bn:,.0f}B in commercial lending "
        f"(business loans plus non-residential mortgages), ranking {int(b.rank_size)} of {n} by size.",
        f"{focus}'s commercial book grew {b.yoy_growth:+.1%} over the past year, against a peer median of "
        f"{med.yoy_growth:+.1%}, ranking {int(b.rank_growth)} of {n} on growth.",
        f"{focus}'s share of Big Six commercial lending is {b.share_of_big6:.1%}, "
        f"{'up' if b.share_change_12m_pp >= 0 else 'down'} {abs(b.share_change_12m_pp):.2f} percentage points in 12 months.",
        f"Commercial lending is {b.commercial_share_of_assets:.1%} of {focus}'s total assets, "
        f"versus a peer median of {med.commercial_share_of_assets:.1%}.",
    ]
    if pd.notna(b.get("cagr_3y", np.nan)):
        lines.append(f"Over three years, {focus}'s commercial lending compounded at {b.cagr_3y:+.1%} a year, "
                     f"versus a peer median of {med.cagr_3y:+.1%}.")
    if pd.notna(b.get("organic_cagr_3y", np.nan)) and events is not None and len(events):
        ev3 = events[events["date"] > latest - pd.DateOffset(years=3)]
        who = ", ".join(f"{r.bank} ({r.date:%b %Y}, {r.change:+.0%})" for r in ev3.itertuples())
        lines.append(
            f"Excluding one-off jumps where a single bank grew far faster than the system in one month"
            f"{' (' + who + ')' if who else ''}, {focus}'s organic growth was {b.organic_yoy:+.1%} over the past year "
            f"and {b.organic_cagr_3y:+.1%} a year over three years, versus peer medians of {med.organic_yoy:+.1%} "
            f"and {med.organic_cagr_3y:+.1%}.")
    if credit_date is not None and pd.notna(b.get("impaired_loan_ratio", np.nan)):
        lines.append(
            f"Credit quality ({credit_date:%B %Y} fiscal quarter end): {b.impaired_loan_ratio:.2%} of {focus}'s loans "
            f"are impaired (Stage III), versus a peer median of {med.impaired_loan_ratio:.2%}, and "
            f"{b.stage2_loan_share:.1%} are in Stage II (credit risk has risen), versus {med.stage2_loan_share:.1%}.")
        if pd.notna(b.get("stage3_coverage", np.nan)):
            lines.append(
                f"{focus} holds allowances equal to {b.stage3_coverage:.0%} of its impaired loans, versus a peer "
                f"median of {med.stage3_coverage:.0%}.")
        if pd.notna(b.get("cre_impaired_ratio", np.nan)):
            lines.append(
                f"In commercial real estate (non-residential mortgages), {b.cre_impaired_ratio:.2%} of {focus}'s loans "
                f"are impaired, versus a peer median of {med.cre_impaired_ratio:.2%}.")
    elif credit_date is not None and pd.notna(b.get("stage2_share", np.nan)):
        lines.append(
            f"Credit quality ({credit_date:%B %Y} fiscal quarter end): {b.stage2_share:.1%} of {focus}'s loss allowances "
            f"sit in Stage II and {b.stage3_share:.1%} in Stage III, versus peer medians of "
            f"{med.stage2_share:.1%} and {med.stage3_share:.1%}.")
    if rate:
        lines.append(
            f"Across all banks, the correlation between the 12 month change in the policy rate and business loan "
            f"growth six months later was {rate['corr']:+.2f} ({rate['n_months']} months, "
            f"{rate['start']:%Y} to {rate['end']:%Y}).")
    return lines
