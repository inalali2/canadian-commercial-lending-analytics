# Canadian Commercial Lending Analytics

**How is BMO's commercial lending book growing, and how does its credit quality compare with the other Big Six banks?**

This project answers that question from public regulatory data. It pulls every Canadian bank's monthly balance sheet and quarterly credit loss allowances from OSFI, builds a curated SQL data model, runs data quality checks, and produces a peer benchmark: an insight memo, an Excel workbook, a Streamlit dashboard, and Power BI ready tables.

![Growth vs peers](outputs/charts/02_growth_vs_peers.png)

## What it shows

- **Balances and growth:** commercial lending (business loans plus commercial mortgages) for each Big Six bank, year over year growth, and 3 year compound growth, with BMO against the peer median.
- **Organic growth:** one-off jumps such as acquisitions are flagged and removed, so organic growth can be read separately from headline growth.
- **Market share:** each bank's share of Big Six and system commercial lending, and how it moved over 12 months.
- **Balance sheet mix:** commercial lending as a share of total assets.
- **Credit quality:** the impaired loan ratio (Stage III), the share of loans in Stage II (early warning), and allowance coverage of impaired loans, in total and for commercial real estate.
- **Rates:** how business loan growth moved with the Bank of Canada policy rate.

Findings are written to [`outputs/insight_memo.md`](outputs/insight_memo.md). Every sentence in it is generated from the data, so it updates when the data does.

## How it works

```
OSFI Open Government API (M4, E3) ──┐
                                    ├─> resolve data points by label ─> tidy ─> SQLite
Bank of Canada Valet API ───────────┘                                      │
                                                                           ├─> SQL views (growth, share, credit)
                                                                           ├─> data quality checks
                                                                           └─> memo, Excel, charts, Power BI, Streamlit
```

| Folder | What's inside |
|---|---|
| `cla/osfi.py` | CKAN client, column and data point resolution, bank mapping |
| `cla/boc.py` | Bank of Canada policy rate |
| `sql/views.sql` | Curated data model: `v_monthly`, `v_growth`, `v_share`, `v_credit` |
| `cla/quality.py` | Nine data quality and governance checks |
| `cla/analysis.py` | Peer snapshot, organic growth, rate sensitivity, generated insights |
| `cla/report.py` | Charts, Excel workbook, memo, Power BI star schema |
| `dashboard/app.py` | Streamlit dashboard |
| `powerbi/` | Power BI build guide and DAX measures |
| `docs/data_dictionary.md` | Sources, metric definitions, views, quality rules |
| `tests/` | 33 tests run offline on synthetic data shaped like the real returns |

## Design choices

- **Every number traces to a regulatory line item.** Metrics are matched to OSFI data points by label pattern, and the exact code and label used are saved to `data/processed/resolved_datapoints.csv`.
- **The pipeline fails loudly.** If OSFI changes a label or a bank's name, the run stops and says what to fix, rather than charting the wrong series.
- **Data quality is a step, not an afterthought.** The run reconciles Big Six totals to the system total, checks units, completeness, duplicates and freshness, and flags jumps over 20% for explanation.
- **Consolidated data, stated plainly.** M4 includes foreign operations, so BMO's figures include its U.S. business. The memo states this.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest -q                          # offline tests
python -m cla.cli run              # live data, about 1 to 3 minutes
streamlit run dashboard/app.py     # dashboard
```

If a run stops at "no data point matched", OSFI has changed a label. Run `python -m cla.cli discover` to list the current labels, then update the pattern in `cla/config.py`.

`python -m cla.cli run --sample` runs offline on synthetic data. Its outputs go to `outputs/sample/` and are marked SAMPLE DATA.

GitHub Actions runs the tests on every push and refreshes the data monthly.

## Data sources

- OSFI, Financial data for banks (M4, E3), Open Government Portal, dataset `91ed76b4-a1a2-4f87-9c4c-59cd64f7a9de`
- Bank of Canada, Valet API, series V39079 (target for the overnight rate)

Public data only. Not affiliated with any bank.
