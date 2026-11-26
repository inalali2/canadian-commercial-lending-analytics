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
        })
    snap = pd.DataFrame(rows)

    credit_date = None
    if not cr.empty:
        crp = cr[cr["bank"].isin(PEERS)].dropna(subset=["ecl_total"])
        if not crp.empty:
            credit_date = crp["date"].max()
            last = crp[crp["date"] == credit_date][["bank", "stage2_share", "stage3_share",
                                                     "cre_stage3_share", "ecl_to_assets_bps"]]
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


def organic_growth(f, bank: str = config.FOCUS_BANK, threshold: float = 0.20) -> pd.Series:
    """Year over year growth with one-off jumps removed.

    A month over month move above the threshold (an acquisition or reclassification)
    is treated as zero organic growth for that month, then monthly growth is
    compounded over 12 months.
    """
    m = f["monthly"]
    s = m[m["bank"] == bank].sort_values("date").set_index("date")["commercial_lending"]
    mom = s.pct_change(fill_method=None)
    mom[mom.abs() > threshold] = 0.0
    return (1 + mom).rolling(12).apply(lambda x: x.prod(), raw=True) - 1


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


def insights(snap: pd.DataFrame, latest, credit_date, rate: dict, focus: str = config.FOCUS_BANK) -> list[str]:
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
    if credit_date is not None and pd.notna(b.get("stage2_share", np.nan)):
        lines.append(
            f"Credit quality ({credit_date:%B %Y} fiscal quarter end): {b.stage2_share:.1%} of {focus}'s loss allowances "
            f"sit in Stage II and {b.stage3_share:.1%} in Stage III (impaired), versus peer medians of "
            f"{med.stage2_share:.1%} and {med.stage3_share:.1%}.")
        if pd.notna(b.get("cre_stage3_share", np.nan)):
            lines.append(
                f"For non-residential (commercial real estate) mortgages, {b.cre_stage3_share:.1%} of {focus}'s "
                f"allowances are Stage III, versus a peer median of {med.cre_stage3_share:.1%}.")
    if rate:
        lines.append(
            f"Across all banks, the correlation between the 12 month change in the policy rate and business loan "
            f"growth six months later was {rate['corr']:+.2f} ({rate['n_months']} months, "
            f"{rate['start']:%Y} to {rate['end']:%Y}).")
    return lines
