"""Streamlit dashboard: Big Six commercial lending benchmark.

Run after the pipeline:  streamlit run dashboard/app.py
"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cla import analysis, config  # noqa: E402

st.set_page_config(page_title="Commercial Lending Benchmark", layout="wide")

dbs = {"Live data": config.DATA_PROCESSED / "lending.db", "Sample data": config.DATA_PROCESSED / "sample.db"}
available = {k: v for k, v in dbs.items() if v.exists()}
if not available:
    st.error("No database found. Run `python -m cla.cli run` first.")
    st.stop()

source = st.sidebar.radio("Data source", list(available))
con = sqlite3.connect(available[source])
f = analysis.load_frames(con)
if source == "Sample data":
    st.warning("Sample data: synthetic numbers that only show the layout.")

banks = list(config.BANKS)
focus = st.sidebar.selectbox("Focus bank", banks, index=banks.index(config.FOCUS_BANK))
config.FOCUS_BANK = focus
dmin, dmax = f["monthly"]["date"].min().date(), f["monthly"]["date"].max().date()
start, end = st.sidebar.slider("Date range", min_value=dmin, max_value=dmax, value=(dmin, dmax), format="MMM YYYY")

snap, latest, credit_date = analysis.snapshot(f)
row = snap.set_index("bank").loc[focus]
peers = snap[snap["bank"] != focus]

st.title(f"Commercial Lending Benchmark: {focus} vs Big Six")
st.caption(f"OSFI M4 and E3 returns, Bank of Canada policy rate. Latest month {latest:%B %Y}.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Commercial lending", f"C${row.commercial_lending_bn:,.0f}B", f"rank {int(row.rank_size)} of {len(snap)}")
c2.metric("Growth, year over year", f"{row.yoy_growth:.1%}",
          f"{(row.yoy_growth - peers.yoy_growth.median()) * 100:+.1f} pp vs peer median")
c3.metric("Share of Big Six", f"{row.share_of_big6:.1%}", f"{row.share_change_12m_pp:+.2f} pp in 12m")
if "impaired_loan_ratio" in snap and pd.notna(row.get("impaired_loan_ratio")):
    c4.metric("Impaired loan ratio", f"{row.impaired_loan_ratio:.2%}",
              f"{(row.impaired_loan_ratio - peers.impaired_loan_ratio.median()) * 100:+.2f} pp vs peers",
              delta_color="inverse")


def window(df):
    return df[(df["date"].dt.date >= start) & (df["date"].dt.date <= end)]


m = window(f["monthly"])
tab1, tab2, tab3, tab4 = st.tabs(["Balances and growth", "Market share", "Credit quality", "Data quality"])
with tab1:
    piv = m[m["bank"].isin(banks)].pivot_table(index="date", columns="bank", values="commercial_lending") / 1e6
    st.subheader("Commercial lending (C$ billions)")
    st.line_chart(piv)
    st.subheader("Year over year growth")
    g = window(f["growth"])
    gp = g[g["bank"].isin(banks)].pivot_table(index="date", columns="bank", values="commercial_yoy")
    st.line_chart(gp[[focus]].assign(**{"Peer median": gp.drop(columns=focus).median(axis=1)}))
with tab2:
    sh = window(f["share"]).pivot_table(index="date", columns="bank", values="share_of_big6")
    st.area_chart(sh)
with tab3:
    cr = f["credit"]
    cr = cr[cr["bank"].isin(banks)]
    if cr.empty:
        st.info("No credit data loaded.")
    else:
        metric = st.selectbox("Metric", ["impaired_loan_ratio", "stage2_loan_share", "stage3_coverage", "cre_impaired_ratio",
                                         "ecl_to_loans_bps", "stage2_share", "stage3_share"])
        st.line_chart(window(cr).pivot_table(index="date", columns="bank", values=metric))
with tab4:
    out = config.OUTPUTS / ("sample" if source == "Sample data" else "")
    q = out / "data_quality_report.csv"
    if q.exists():
        st.dataframe(pd.read_csv(q), width="stretch")

st.subheader("Peer table")
st.dataframe(snap, width="stretch")
