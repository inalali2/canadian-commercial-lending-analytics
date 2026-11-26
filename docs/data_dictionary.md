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
| `ecl_total_s1/s2/s3` | E3 | Total expected credit loss allowance by IFRS 9 stage |
| `ecl_cre_s1/s2/s3` | E3 | Allowance on non-residential mortgages by stage |

## Curated views (`sql/views.sql`)

| View | Grain | Key fields |
|---|---|---|
| `v_monthly` | bank × month | business_loans, nonres_mortgages, total_assets, commercial_lending |
| `v_growth` | bank × month | commercial_yoy, business_loans_yoy, commercial_share_of_assets |
| `v_share` | bank × month | share_of_big6, share_of_system |
| `v_credit` | bank × quarter | stage2_share, stage3_share, cre_stage3_share, ecl_to_assets_bps |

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
