# Building the Power BI dashboard

The pipeline writes a star schema to `outputs/powerbi/`. These steps build a one page report in about 30 minutes.

## 1. Load the tables

Home > Get data > Text/CSV, and load all five files:

| File | Grain | Role |
|---|---|---|
| `fact_bank_month.csv` | bank × month | balances, growth, share |
| `fact_bank_quarter.csv` | bank × fiscal quarter end | credit loss allowances by stage |
| `fact_rates.csv` | month | Bank of Canada policy rate |
| `dim_bank.csv` | bank | bank code, OSFI name, focus flag |
| `dim_date.csv` | month | calendar and fiscal year/quarter |

In Power Query, set `date` to Date type in every table.

## 2. Relationships (Model view)

- `dim_bank[bank]` 1 to many `fact_bank_month[bank]` and `fact_bank_quarter[bank]`
- `dim_date[date]` 1 to many `fact_bank_month[date]`, `fact_bank_quarter[date]`, `fact_rates[date]`
- Single direction filters, from dimensions to facts.

## 3. Measures

Paste the measures from `measures.dax` (New measure, one at a time).

## 4. Page layout

- **Slicers:** `dim_bank[bank]` (exclude ALL), `dim_date[fiscal_year]`.
- **KPI cards:** Commercial Lending (C$B), YoY Growth, Share of Big Six, Impaired Loan Ratio, each for the focus bank.
- **Line chart:** Commercial Lending (C$B) by date, legend = bank.
- **Line chart:** YoY Growth for BMO and Peer Median YoY Growth.
- **100% stacked area:** Share of Big Six by bank.
- **Clustered bar:** Impaired Loan Ratio and Stage II Loan Share by bank, latest quarter.
- **Table:** peer benchmark, one row per bank.

Use BMO blue (#0079C1) for the focus bank and grey for peers, so the comparison reads at a glance.

## 5. Refresh

Rerun `python -m cla.cli run`, then Home > Refresh.
