# Big Six Commercial Lending Benchmark: BMO vs Peers

Data: OSFI regulatory returns (M4 balance sheet, E3 credit loss allowances) and the Bank of Canada policy rate. Latest month: September 2026. Latest credit quarter: July 2026.

## Key findings

- As of September 2026, BMO holds C$307B in commercial lending (business loans plus non-residential mortgages), ranking 3 of 6 by size.
- BMO's commercial book grew +4.5% over the past year, against a peer median of +10.0%, ranking 5 of 6 on growth.
- BMO's share of Big Six commercial lending is 17.5%, down 0.95 percentage points in 12 months.
- Commercial lending is 19.1% of BMO's total assets, versus a peer median of 18.0%.
- Over three years, BMO's commercial lending compounded at +3.4% a year, versus a peer median of +10.2%.
- Excluding one-off jumps where a single bank grew far faster than the system in one month (RBC (Apr 2024, +15%), BNS (May 2024, +11%), NBC (Feb 2025, +25%)), BMO's organic growth was +4.5% over the past year and +3.4% a year over three years, versus peer medians of +10.0% and +10.2%.
- Credit quality (July 2026 fiscal quarter end): 0.59% of BMO's loans are impaired (Stage III), versus a peer median of 0.62%, and 7.2% are in Stage II (credit risk has risen), versus 7.6%.
- BMO holds allowances equal to 18% of its impaired loans, versus a peer median of 27%.
- In commercial real estate (non-residential mortgages), 1.22% of BMO's loans are impaired, versus a peer median of 0.79%.
- Across all banks, the correlation between the 12 month change in the policy rate and business loan growth six months later was +0.43 (87 months, 2019 to 2026).

## Peer table

| Bank   |   Commercial lending (C$B) | YoY growth   | Organic YoY   | 3 yr CAGR   | Organic 3 yr CAGR   | Share of Big Six   |   Share change, 12m (pp) | % of assets   | Impaired loans   | Stage II loans   |
|:-------|---------------------------:|:-------------|:--------------|:------------|:--------------------|:-------------------|-------------------------:|:--------------|:-----------------|:-----------------|
| RBC    |                      426.9 | 14.3%        | 14.3%         | 16.7%       | 12.4%               | 24.4%              |                     0.87 | 15.0%         | 0.62%            | 8.0%             |
| TD     |                      341.7 | 17.6%        | 17.6%         | 7.6%        | 7.6%                | 19.5%              |                     1.22 | 15.7%         | 0.43%            | 7.6%             |
| BMO    |                      307.2 | 4.5%         | 4.5%          | 3.4%        | 3.4%                | 17.5%              |                    -0.95 | 19.1%         | 0.59%            | 7.2%             |
| BNS    |                      288.6 | 3.3%         | 3.3%          | 3.8%        | 0.9%                | 16.5%              |                    -1.09 | 18.0%         | 0.67%            | 4.4%             |
| CIBC   |                      249.8 | 10.0%        | 10.0%         | 10.2%       | 10.2%               | 14.3%              |                    -0.03 | 20.7%         | 0.46%            | 3.6%             |
| NBC    |                      137.7 | 10.0%        | 10.0%         | 19.4%       | 11.0%               | 7.9%               |                    -0.02 | 20.4%         | 1.06%            | 8.4%             |

## Charts

![Balances](charts/01_commercial_lending_balances.png)
![Growth](charts/02_growth_vs_peers.png)
![Share](charts/03_market_share.png)
![Credit](charts/04_credit_quality.png)
![Rates](charts/05_rates_and_growth.png)

## Data quality notes

- **No duplicate records** (WARN): 6 duplicate filings in the source, kept the latest
- **Incomplete periods excluded** (WARN): Oct 2026 (incomplete, kept up to Sep 2026); Oct 2026 (incomplete, kept up to Jul 2026)
- **Bank specific jumps over 8% explained** (WARN): BMO Feb 2023 (+20% vs system +5%); RBC Apr 2024 (+15% vs system +2%); BNS May 2024 (+11% vs system +2%); NBC Feb 2025 (+25% vs system +0%)

## Method and limits

- Commercial lending = non-mortgage loans to individuals and others for business purposes plus non-residential mortgages, both net of allowances, from each bank's consolidated M4 return.
- M4 is consolidated, so balances include foreign operations (for BMO, its U.S. business).
- Organic growth replaces any month where one bank grew more than 8 percentage points faster than the whole system with the system's growth that month. This removes acquisitions and reclassifications while keeping market wide moves such as the March 2020 credit line draws. Events are listed in one_off_events.csv.
- The newest month or quarter is excluded until every Big Six bank has filed it.
- Credit metrics use fiscal quarter ends (January, April, July, October).
- Correlation is not causation; the rate result describes co-movement only.