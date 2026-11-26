# Data dictionary

## Sources

| Source | Dataset | Frequency | Access |
|---|---|---|---|
| OSFI | M4 Consolidated Balance Sheet (banks) | Monthly | Open Government CKAN datastore, resource `d0f6040e-671c-4301-a235-e9e7ba164604` |
| OSFI | E3 Return of Allowances for Expected Credit Losses | Quarterly (fiscal) | Open Government CKAN datastore, resource `1f86e088-7d29-49c2-94de-ddbfe6559725` |
| Bank of Canada | Target for the overnight rate (V39079) | Daily, averaged to monthly | Valet API |

OSFI values are in **C$ thousands**. M4 is **consolidated**, so it includes each bank's foreign operations.

## Metric definitions

Metrics are matched to OSFI data points by label pattern (see `cla/config.py`). The exact code and label used in each run are saved to `data/processed/resolved_datapoints.csv`, so every number traces back to a specific line of a regulatory return.

| Metric | Return | Definition |
|---|---|---|
| `business_loans` | M4 | Non-mortgage loans to individuals and others for business purposes, net of allowances |
| `nonres_mortgages` | M4 | Non-residential (commercial) mortgages, net of allowances |
| `total_assets` | M4 | Total assets |
| `commercial_lending` | derived | `business_loans + nonres_mortgages` |
| `ecl_total_s1/s2/s3` | E3 | Expected credit loss allowance by IFRS 9 stage, all loans ("Expected Credit Losses" lines) |
| `loans_total_s1/s2/s3` | E3 | Gross loan amount by IFRS 9 stage, all loans ("recorded investment" lines) |
| `ecl_cre_s1/s2/s3`, `loans_cre_s1/s2/s3` | E3 | The same two measures for non-residential (commercial real estate) mortgages |
| `impaired_loan_ratio` | derived | Stage III loans / total gross loans |
| `stage2_loan_share` | derived | Stage II loans / total gross loans (early warning) |
| `stage3_coverage` | derived | Stage III allowance / Stage III loans |

## Curated views (`sql/views.sql`)

| View | Grain | Key fields |
|---|---|---|
| `v_monthly` | bank × month | business_loans, nonres_mortgages, total_assets, commercial_lending |
| `v_growth` | bank × month | commercial_yoy, business_loans_yoy, commercial_share_of_assets |
| `v_share` | bank × month | share_of_big6, share_of_system |
| `v_credit` | bank × quarter | impaired_loan_ratio, stage2_loan_share, stage3_coverage, ecl_to_loans_bps, cre_impaired_ratio |

## IFRS 9 stages, in one line each

- **Stage I:** performing loans; allowance covers 12 months of expected losses.
- **Stage II:** credit risk has increased significantly since the loan was made; allowance covers lifetime losses. A rising Stage II share is an early warning sign.
- **Stage III:** impaired loans.

## Data quality rules (`cla/quality.py`)

| Rule | Fails or warns when |
|---|---|
| Peer banks mapped | a Big Six bank is not found, or only found by keyword |
| Metric definitions resolved | a pattern matched several data points |
| No duplicate records | a bank, date and metric appear twice |
| No missing values / negatives | blank or negative balances |
| Monthly series complete | a bank has gaps in its monthly history |
| Month over month moves under 20% | a jump that needs an explanation (acquisition, reclassification) |
| Big Six reconciles to all banks | Big Six total exceeds the system total |
| Units | system total assets fall outside the expected range for C$ thousands |
| Data is current | latest month is more than 4 months old |

## Notes from the first live run

- OSFI's API returns a limited number of rows per request, so every call pages until the data runs out.
- Some codes kept their number but changed wording when IFRS 9 arrived (for example 2117, non-residential mortgages). The catalog keeps the years each label was used, and the pipeline picks the label reported today.
- From fiscal 2018 the E3 return has two lines per stage: the allowance and the loan amount ("recorded investment"). Both are used.
