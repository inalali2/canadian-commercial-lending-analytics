"""Outputs: charts, Excel workbook, insight memo and Power BI ready tables."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import analysis, config

BMO_BLUE = "#0079C1"
GREY = "#B0B7BF"
PALETTE = {"BMO": BMO_BLUE, "RBC": "#5B6770", "TD": "#7FA37A", "BNS": "#C9787A", "CIBC": "#9C88B8", "NBC": "#D6A85B"}


def _style(ax, title, ylabel=None):
    ax.set_title(title, fontsize=12, loc="left", fontweight="bold")
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)


def charts(f: dict, snap: pd.DataFrame, out: Path, watermark: str = "") -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []

    def save(fig, name):
        if watermark:
            fig.text(0.5, 0.5, watermark, fontsize=40, color="red", alpha=0.15, ha="center", va="center", rotation=20)
        p = out / name
        fig.tight_layout()
        fig.savefig(p, dpi=150)
        plt.close(fig)
        paths.append(p)

    m = f["monthly"]
    piv = m[m["bank"].isin(analysis.PEERS)].pivot_table(index="date", columns="bank", values="commercial_lending") / 1e6
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for b in piv:
        ax.plot(piv.index, piv[b], label=b, color=PALETTE.get(b, GREY), lw=2.6 if b == config.FOCUS_BANK else 1.4)
    _style(ax, "Commercial lending balances, Big Six (C$ billions)")
    ax.legend(ncol=6, frameon=False, fontsize=8)
    save(fig, "01_commercial_lending_balances.png")

    pm = analysis.peer_median_growth(f)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(pm.index, pm[config.FOCUS_BANK], color=BMO_BLUE, lw=2.4, label=config.FOCUS_BANK)
    ax.plot(pm.index, pm["Peer median"], color=GREY, lw=2, ls="--", label="Peer median")
    org = analysis.organic_growth(f)
    if (org.dropna() - pm[config.FOCUS_BANK].reindex(org.index)).abs().max() > 0.005:
        ax.plot(org.index, org, color=BMO_BLUE, lw=1.3, ls=":", label=f"{config.FOCUS_BANK} excluding one-off jumps")
    ax.axhline(0, color="black", lw=0.6)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    _style(ax, f"Commercial lending growth, year over year: {config.FOCUS_BANK} vs peers")
    ax.legend(frameon=False)
    save(fig, "02_growth_vs_peers.png")

    sh = f["share"].pivot_table(index="date", columns="bank", values="share_of_big6")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.stackplot(sh.index, [sh[b] for b in sh], labels=list(sh), colors=[PALETTE.get(b, GREY) for b in sh], alpha=0.9)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_ylim(0, 1)
    _style(ax, "Share of Big Six commercial lending")
    ax.legend(ncol=6, frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.08))
    save(fig, "03_market_share.png")

    if "impaired_loan_ratio" in snap and snap["impaired_loan_ratio"].notna().any():
        s = snap.set_index("bank")[["impaired_loan_ratio", "stage2_loan_share"]].sort_values("impaired_loan_ratio")
        fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), sharey=True)
        for ax, col, title, color in [(axes[0], "impaired_loan_ratio", "Impaired loans (Stage III)", "#D1495B"),
                                      (axes[1], "stage2_loan_share", "Loans in Stage II", "#F2C14E")]:
            colors = [BMO_BLUE if b == config.FOCUS_BANK else color for b in s.index]
            ax.barh(s.index, s[col], color=colors)
            ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0, decimals=1))
            for i, v in enumerate(s[col]):
                ax.text(v, i, f" {v:.2%}", va="center", fontsize=8)
            _style(ax, title)
        fig.suptitle("Credit quality, share of gross loans (latest quarter)", x=0.02, ha="left", fontweight="bold")
        save(fig, "04_credit_quality.png")

    r, g = f["rates"], f["growth"]
    sysg = g[g["bank"] == "ALL"].set_index("date")["business_loans_yoy"].dropna()
    if not r.empty and len(sysg):
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.plot(sysg.index, sysg, color=BMO_BLUE, lw=2, label="All banks business loan growth (YoY)")
        ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
        ax2 = ax.twinx()
        rr = r.set_index("date")["policy_rate"]
        ax2.plot(rr.index, rr, color="#444", lw=1.5, ls="--", label="Policy rate (%)")
        ax2.spines[["top"]].set_visible(False)
        _style(ax, "Business loan growth and the Bank of Canada policy rate")
        h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
        ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8, loc="upper left")
        save(fig, "05_rates_and_growth.png")
    return paths


def excel(path: Path, snap, f, quality, resolved, bank_log, lines, latest) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pct_cols = {"yoy_growth", "cagr_3y", "organic_yoy", "organic_cagr_3y", "share_of_big6", "commercial_share_of_assets", "impaired_loan_ratio",
                "stage2_loan_share", "stage3_coverage", "stage2_share", "stage3_share", "cre_impaired_ratio",
                "cre_stage3_share"}
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame({"Key findings": lines}).to_excel(xw, sheet_name="Summary", index=False)
        snap.to_excel(xw, sheet_name="Peer benchmark", index=False)
        f["growth"].to_excel(xw, sheet_name="Monthly data", index=False)
        f["credit"].to_excel(xw, sheet_name="Quarterly credit", index=False)
        quality.to_excel(xw, sheet_name="Data quality", index=False)
        resolved.to_excel(xw, sheet_name="Metric definitions", index=False)
        bank_log.to_excel(xw, sheet_name="Bank mapping", index=False)
        hdr = PatternFill("solid", start_color="0079C1")
        for ws in xw.book.worksheets:
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF"); c.fill = hdr
                c.alignment = Alignment(wrap_text=True, vertical="center")
            for i, col in enumerate(ws.iter_cols(min_row=1, max_row=1), 1):
                name = col[0].value
                width = 100 if ws.title == "Summary" else min(max(12, len(str(name)) + 2), 60)
                ws.column_dimensions[get_column_letter(i)].width = width
                if name in pct_cols:
                    for cell in ws[get_column_letter(i)][1:]:
                        cell.number_format = "0.0%"
            ws.freeze_panes = "A2"
        for row in xw.book["Summary"].iter_rows(min_row=2):
            row[0].alignment = Alignment(wrap_text=True)
        q = xw.book["Data quality"]
        colors = {"PASS": "C6EFCE", "WARN": "FFEB9C", "FAIL": "FFC7CE"}
        for row in q.iter_rows(min_row=2):
            row[1].fill = PatternFill("solid", start_color=colors.get(row[1].value, "FFFFFF"))


def memo(path: Path, lines, snap, quality, latest, credit_date, sample: bool) -> None:
    fmt = snap.copy()
    for c in ["yoy_growth", "cagr_3y", "organic_yoy", "organic_cagr_3y", "share_of_big6",
              "commercial_share_of_assets", "stage2_loan_share",
              "stage3_coverage", "stage2_share", "stage3_share", "cre_stage3_share"]:
        if c in fmt:
            fmt[c] = fmt[c].map(lambda v: "" if pd.isna(v) else f"{v:.1%}")
    for c in ["impaired_loan_ratio", "cre_impaired_ratio"]:
        if c in fmt:
            fmt[c] = fmt[c].map(lambda v: "" if pd.isna(v) else f"{v:.2%}")
    for c in ["commercial_lending_bn", "business_loans_bn"]:
        fmt[c] = fmt[c].map(lambda v: "" if pd.isna(v) else f"{v:,.1f}")
    fmt["share_change_12m_pp"] = fmt["share_change_12m_pp"].map(lambda v: "" if pd.isna(v) else f"{v:+.2f}")
    cols = ["bank", "commercial_lending_bn", "yoy_growth", "organic_yoy", "cagr_3y", "organic_cagr_3y", "share_of_big6",
            "share_change_12m_pp", "commercial_share_of_assets"] + [c for c in ["impaired_loan_ratio", "stage2_loan_share"] if c in fmt]
    table = fmt[cols].rename(columns={
        "bank": "Bank", "commercial_lending_bn": "Commercial lending (C$B)", "yoy_growth": "YoY growth",
        "cagr_3y": "3 yr CAGR", "organic_yoy": "Organic YoY", "organic_cagr_3y": "Organic 3 yr CAGR", "share_of_big6": "Share of Big Six", "share_change_12m_pp": "Share change, 12m (pp)",
        "commercial_share_of_assets": "% of assets", "impaired_loan_ratio": "Impaired loans",
        "stage2_loan_share": "Stage II loans"})
    warn = quality[quality["status"] != "PASS"]
    banner = "> **SAMPLE DATA. These numbers are synthetic and only show the format.**\n\n" if sample else ""
    md = [
        f"# Big Six Commercial Lending Benchmark: {config.FOCUS_BANK} vs Peers",
        "",
        banner + f"Data: OSFI regulatory returns (M4 balance sheet, E3 credit loss allowances) and the Bank of Canada "
        f"policy rate. Latest month: {latest:%B %Y}." + (f" Latest credit quarter: {credit_date:%B %Y}." if credit_date is not None else ""),
        "",
        "## Key findings",
        "",
        *[f"- {l}" for l in lines],
        "",
        "## Peer table",
        "",
        table.to_markdown(index=False),
        "",
        "## Charts",
        "",
        "![Balances](charts/01_commercial_lending_balances.png)",
        "![Growth](charts/02_growth_vs_peers.png)",
        "![Share](charts/03_market_share.png)",
        "![Credit](charts/04_credit_quality.png)",
        "![Rates](charts/05_rates_and_growth.png)",
        "",
        "## Data quality notes",
        "",
        *( [f"- **{r.check}** ({r.status}): {r.detail}" for r in warn.itertuples()] or ["- All checks passed."] ),
        "",
        "## Method and limits",
        "",
        "- Commercial lending = non-mortgage loans to individuals and others for business purposes plus non-residential "
        "mortgages, both net of allowances, from each bank's consolidated M4 return.",
        "- M4 is consolidated, so balances include foreign operations (for BMO, its U.S. business).",
        "- Organic growth replaces any month where one bank grew more than 8 percentage points faster than the whole "
        "system with the system's growth that month. This removes acquisitions and reclassifications while keeping "
        "market wide moves such as the March 2020 credit line draws. Events are listed in one_off_events.csv.",
        "- The newest month or quarter is excluded until every Big Six bank has filed it.",
        "- Credit metrics use fiscal quarter ends (January, April, July, October).",
        "- Correlation is not causation; the rate result describes co-movement only.",
    ]
    path.write_text("\n".join(md), encoding="utf-8")


def powerbi(out: Path, f: dict, bank_log: pd.DataFrame) -> None:
    """Star schema CSVs for Power BI or Tableau."""
    out.mkdir(parents=True, exist_ok=True)
    g = f["growth"].merge(f["share"][["bank", "date", "share_of_big6", "share_of_system"]], on=["bank", "date"], how="left")
    g.to_csv(out / "fact_bank_month.csv", index=False)
    f["credit"].to_csv(out / "fact_bank_quarter.csv", index=False)
    dim_bank = pd.DataFrame({"bank": list(config.BANKS) + ["ALL"]})
    dim_bank["is_focus"] = dim_bank["bank"] == config.FOCUS_BANK
    dim_bank = dim_bank.merge(bank_log[["bank", "institution"]], on="bank", how="left")
    dim_bank.to_csv(out / "dim_bank.csv", index=False)
    dates = pd.date_range(f["monthly"]["date"].min(), f["monthly"]["date"].max(), freq="MS")
    pd.DataFrame({"date": dates, "year": dates.year, "month": dates.month,
                  "fiscal_year": dates.year + (dates.month >= 11).astype(int),
                  "fiscal_quarter": ((dates.month - 11) % 12) // 3 + 1}).to_csv(out / "dim_date.csv", index=False)
    if not f["rates"].empty:
        f["rates"].to_csv(out / "fact_rates.csv", index=False)
