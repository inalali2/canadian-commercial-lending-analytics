-- Curated data model for commercial lending analysis.
-- Base tables (loaded by cla/db.py):
--   fact_osfi(bank, institution, date, metric, value)   values in C$ thousands, as reported to OSFI
--   dim_bank(bank, institution, match)
--   rates(date, policy_rate)

DROP VIEW IF EXISTS v_monthly;
CREATE VIEW v_monthly AS
SELECT bank,
       date,
       SUM(CASE WHEN metric = 'business_loans'   THEN value END) AS business_loans,
       SUM(CASE WHEN metric = 'nonres_mortgages' THEN value END) AS nonres_mortgages,
       SUM(CASE WHEN metric = 'total_assets'     THEN value END) AS total_assets,
       COALESCE(SUM(CASE WHEN metric = 'business_loans' THEN value END), 0)
     + COALESCE(SUM(CASE WHEN metric = 'nonres_mortgages' THEN value END), 0) AS commercial_lending
FROM fact_osfi
WHERE metric IN ('business_loans', 'nonres_mortgages', 'total_assets')
GROUP BY bank, date;

-- Year over year growth, using the same month one year earlier
DROP VIEW IF EXISTS v_growth;
CREATE VIEW v_growth AS
SELECT c.bank,
       c.date,
       c.commercial_lending,
       c.business_loans,
       c.total_assets,
       p.commercial_lending AS commercial_lending_prior_year,
       CASE WHEN p.commercial_lending > 0
            THEN c.commercial_lending * 1.0 / p.commercial_lending - 1 END AS commercial_yoy,
       CASE WHEN p.business_loans > 0
            THEN c.business_loans * 1.0 / p.business_loans - 1 END AS business_loans_yoy,
       CASE WHEN c.total_assets > 0
            THEN c.commercial_lending * 1.0 / c.total_assets END AS commercial_share_of_assets
FROM v_monthly c
LEFT JOIN v_monthly p
  ON p.bank = c.bank AND p.date = date(c.date, '-12 months');

-- Market share of commercial lending within the Big Six and within all banks
DROP VIEW IF EXISTS v_share;
CREATE VIEW v_share AS
WITH big6 AS (
    SELECT date, SUM(commercial_lending) AS big6_total
    FROM v_monthly WHERE bank NOT IN ('ALL') GROUP BY date
),
sys AS (
    SELECT date, commercial_lending AS system_total FROM v_monthly WHERE bank = 'ALL'
)
SELECT m.bank, m.date, m.commercial_lending,
       m.commercial_lending * 1.0 / b.big6_total AS share_of_big6,
       m.commercial_lending * 1.0 / s.system_total AS share_of_system
FROM v_monthly m
JOIN big6 b ON b.date = m.date
LEFT JOIN sys s ON s.date = m.date
WHERE m.bank <> 'ALL';

-- Quarterly credit quality from the E3 return (expected credit loss allowances by stage)
DROP VIEW IF EXISTS v_credit;
CREATE VIEW v_credit AS
WITH q AS (
    SELECT bank, date,
           SUM(CASE WHEN metric = 'ecl_total_s1' THEN value END) AS s1,
           SUM(CASE WHEN metric = 'ecl_total_s2' THEN value END) AS s2,
           SUM(CASE WHEN metric = 'ecl_total_s3' THEN value END) AS s3,
           SUM(CASE WHEN metric = 'loans_total_s1' THEN value END) AS l1,
           SUM(CASE WHEN metric = 'loans_total_s2' THEN value END) AS l2,
           SUM(CASE WHEN metric = 'loans_total_s3' THEN value END) AS l3,
           SUM(CASE WHEN metric = 'ecl_cre_s1' THEN value END) AS cre_s1,
           SUM(CASE WHEN metric = 'ecl_cre_s2' THEN value END) AS cre_s2,
           SUM(CASE WHEN metric = 'ecl_cre_s3' THEN value END) AS cre_s3,
           SUM(CASE WHEN metric = 'loans_cre_s1' THEN value END) AS cre_l1,
           SUM(CASE WHEN metric = 'loans_cre_s2' THEN value END) AS cre_l2,
           SUM(CASE WHEN metric = 'loans_cre_s3' THEN value END) AS cre_l3
    FROM fact_osfi
    WHERE metric LIKE 'ecl_%' OR metric LIKE 'loans_%'
    GROUP BY bank, date
)
SELECT q.bank, q.date,
       q.l1 + q.l2 + q.l3 AS gross_loans,
       q.s1 + q.s2 + q.s3 AS ecl_total,
       -- loan based ratios: the standard way banks report credit quality
       q.l3 * 1.0 / NULLIF(q.l1 + q.l2 + q.l3, 0) AS impaired_loan_ratio,
       q.l2 * 1.0 / NULLIF(q.l1 + q.l2 + q.l3, 0) AS stage2_loan_share,
       q.s3 * 1.0 / NULLIF(q.l3, 0) AS stage3_coverage,
       (q.s1 + q.s2 + q.s3) * 10000.0 / NULLIF(q.l1 + q.l2 + q.l3, 0) AS ecl_to_loans_bps,
       -- allowance mix
       q.s2 * 1.0 / NULLIF(q.s1 + q.s2 + q.s3, 0) AS stage2_share,
       q.s3 * 1.0 / NULLIF(q.s1 + q.s2 + q.s3, 0) AS stage3_share,
       -- commercial real estate
       q.cre_l3 * 1.0 / NULLIF(q.cre_l1 + q.cre_l2 + q.cre_l3, 0) AS cre_impaired_ratio,
       q.cre_s3 * 1.0 / NULLIF(q.cre_s1 + q.cre_s2 + q.cre_s3, 0) AS cre_stage3_share,
       (q.s1 + q.s2 + q.s3) * 10000.0 / NULLIF(m.total_assets, 0) AS ecl_to_assets_bps
FROM q
LEFT JOIN v_monthly m ON m.bank = q.bank AND m.date = q.date;
