import sqlite3

import pandas as pd
import pytest

from cla import analysis, cli, config, db, osfi, quality, sample


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("run")
    client = sample.FakeCkan({config.RESOURCES["M4"]: sample.make_m4(),
                              config.RESOURCES["E3"]: sample.make_e3()})
    return cli.run(sample_mode=True, out_dir=tmp / "out", db_path=tmp / "t.db", client=client)


def test_field_resolution():
    f = osfi.resolve_fields(sample.M4_FIELDS)
    assert f["month"] == "Calendar Month/Mois civil"
    assert f["value"] == "Measure Value/Valeur de mesure"
    e = osfi.resolve_fields(sample.E3_FIELDS)
    assert e["quarter"] == "Fiscal Quarter"


def test_missing_columns_raise():
    with pytest.raises(KeyError):
        osfi.resolve_fields(["foo", "bar"])


def test_metric_resolution_picks_totals_not_decoys():
    cat = pd.DataFrame([(k, v[0]) for k, v in sample.M4_POINTS.items()], columns=["code", "label"])
    r = osfi.resolve_metrics(cat, config.M4_METRICS, "M4").set_index("metric")["code"]
    assert r["business_loans"] == "0572"      # not foreign currency, not non-business
    assert r["nonres_mortgages"] == "0545"
    assert r["total_assets"] == "1045"


def test_stage_patterns_do_not_overlap():
    cat = pd.DataFrame(list(sample.E3_POINTS.items()), columns=["code", "label"])
    r = osfi.resolve_metrics(cat, config.E3_METRICS, "E3").set_index("metric")["code"]
    assert (r["ecl_total_s1"], r["ecl_total_s2"], r["ecl_total_s3"]) == ("3019", "3038", "3057")
    assert (r["loans_total_s1"], r["loans_total_s2"], r["loans_total_s3"]) == ("3316", "3367", "3418")
    assert (r["ecl_cre_s3"], r["loans_cre_s3"]) == ("3054", "3415")


def test_unmatched_metric_raises():
    cat = pd.DataFrame({"code": ["1"], "label": ["something else"]})
    with pytest.raises(LookupError):
        osfi.resolve_metrics(cat, config.M4_METRICS, "M4")


def test_value_parsing_and_dates():
    raw = sample.make_m4(start="2026-01-01", end="2026-02-01")
    fmap = osfi.resolve_fields(list(raw.columns))
    res = pd.DataFrame({"code": ["1045"], "metric": ["total_assets"]})
    t = osfi.tidy(raw, fmap, res, "M")
    assert t["value"].dtype.kind == "f" and t["value"].min() > 0
    assert set(t["date"].dt.month) == {1, 2}


def test_fiscal_quarter_dates():
    raw = sample.make_e3(start_fy=2026, end_fy=2026)
    fmap = osfi.resolve_fields(list(raw.columns))
    res = pd.DataFrame({"code": ["3019"], "metric": ["ecl_total_s1"]})
    t = osfi.tidy(raw, fmap, res, "Q")
    assert sorted(t["date"].dt.month.unique()) == [1, 4, 7, 10]


def test_bank_mapping():
    raw = sample.make_m4(start="2026-01-01", end="2026-01-01")
    fmap = osfi.resolve_fields(list(raw.columns))
    t = osfi.tidy(raw, fmap, pd.DataFrame({"code": ["1045"], "metric": ["total_assets"]}), "M")
    mapped, log = osfi.map_banks(t)
    assert set(log["match"]) == {"exact"}
    assert set(mapped["bank"].dropna()) == set(config.BANKS) | {"ALL"}
    assert mapped.loc[mapped["institution"] == "Example Regional Bank", "bank"].isna().all()


def test_sql_views_growth_and_share(result):
    con = sqlite3.connect(result["db"])
    g = db.query(con, "SELECT * FROM v_growth WHERE bank='RBC' ORDER BY date")
    row = g.iloc[-1]
    assert row["commercial_yoy"] == pytest.approx(row["commercial_lending"] / row["commercial_lending_prior_year"] - 1)
    s = db.query(con, "SELECT date, SUM(share_of_big6) s FROM v_share GROUP BY date")
    assert s["s"].round(6).eq(1).all()


def test_quality_flags_jump(result):
    c = result["checks"].set_index("check")
    jump = c.loc[c.index.str.startswith("Bank specific jumps")].iloc[0]
    assert jump["status"] == "WARN" and "BMO Feb 2023" in jump["detail"]
    assert c.loc["Big Six total reconciles to all banks", "status"] == "PASS"
    assert c.loc["Peer banks mapped", "status"] == "PASS"


def test_market_wide_move_is_not_an_event():
    d = pd.date_range("2020-01-01", periods=4, freq="MS")
    rows = []
    for b in ["ALL"] + list(config.BANKS):
        vals = [100, 100, 118, 118]  # everyone jumps together, like March 2020
        if b == "NBC":
            vals = [100, 100, 118, 150]  # NBC also jumps alone in April
        rows += [{"bank": b, "date": x, "commercial_lending": v} for x, v in zip(d, vals)]
    ev = analysis.one_off_events(pd.DataFrame(rows))
    assert list(zip(ev["bank"], ev["date"].dt.month)) == [("NBC", 4)]


def test_clean_removes_duplicates_and_partial_months():
    base = []
    for b in ["ALL"] + list(config.BANKS):
        for d in ["2026-08-01", "2026-09-01"]:
            for m in config.M4_METRICS:
                base.append({"rec_id": len(base), "bank": b, "date": pd.Timestamp(d), "metric": m,
                             "value": 1000.0 if b == "ALL" else 100.0})
    # partial October: only the all banks total and one bank have filed
    base += [{"rec_id": 900, "bank": "ALL", "date": pd.Timestamp("2026-10-01"), "metric": "business_loans", "value": 5.0},
             {"rec_id": 901, "bank": "BMO", "date": pd.Timestamp("2026-10-01"), "metric": "business_loans", "value": 101.0}]
    # a refiled record for BMO September
    base.append({"rec_id": 950, "bank": "BMO", "date": pd.Timestamp("2026-09-01"), "metric": "business_loans", "value": 102.0})
    f, log = osfi.clean(pd.DataFrame(base))
    assert log["duplicates_removed"] == 1
    assert f["date"].max() == pd.Timestamp("2026-09-01")
    assert f.query("bank=='BMO' and metric=='business_loans'").set_index("date")["value"].iloc[-1] == 102.0
    assert log["periods_removed"]


def test_snapshot_and_insights(result):
    snap = result["snap"]
    assert len(snap) == 6
    assert snap["share_of_big6"].sum() == pytest.approx(1.0)
    assert any("BMO holds C$" in l for l in result["lines"])


def test_organic_growth_removes_jump(result):
    con = sqlite3.connect(result["db"])
    f = analysis.load_frames(con)
    org = analysis.organic_growth(f, "BMO")
    assert org.loc["2023-06-01"] < 0.2


def test_outputs_written(result):
    out = result["out"]
    for p in ["commercial_lending_benchmark.xlsx", "insight_memo.md", "data_quality_report.csv",
              "powerbi/fact_bank_month.csv", "powerbi/dim_bank.csv", "charts/01_commercial_lending_balances.png"]:
        assert (out / p).exists(), p
    assert "SAMPLE DATA" in (out / "insight_memo.md").read_text()


def test_catalog_prefers_current_version():
    client = sample.FakeCkan({config.RESOURCES["M4"]: sample.make_m4()})
    cat, fmap = osfi.build_catalog(client, config.RESOURCES["M4"])
    assert {"first_year", "last_year"} <= set(cat.columns)
    assert len(cat) == 7                      # every current line, across many pages
    assert "2117" not in set(cat["code"])     # old line no longer reported
    r = osfi.resolve_metrics(cat, config.M4_METRICS, "M4").set_index("metric")["code"]
    assert r["nonres_mortgages"] == "0545"   # not the old 2117 line


def test_credit_metrics_optional(tmp_path):
    e3 = sample.make_e3()
    e3["Data Point Address Label"] = "something unrelated"
    client = sample.FakeCkan({config.RESOURCES["M4"]: sample.make_m4(), config.RESOURCES["E3"]: e3})
    out = cli.run(sample_mode=True, out_dir=tmp_path / "o", db_path=tmp_path / "d.db", client=client)
    assert len(out["snap"]) == 6


def test_resolution_prefers_latest_when_old_line_present():
    cat = pd.DataFrame({"code": ["2117", "0545"],
                        "label": ["assets, loans, mortgages less allowance for impairment, non-residential, total",
                                  "M4, assets, loans, mortgages, less allowance for expected credit losses, non-residential, total"],
                        "first_year": [1996, 2017], "last_year": [2017, 2026]})
    spec = {"nonres_mortgages": config.M4_METRICS["nonres_mortgages"]}
    assert osfi.resolve_metrics(cat, spec, "M4")["code"].iloc[0] == "0545"


def test_paging_reads_past_server_cap():
    m4 = sample.make_m4()
    client = sample.FakeCkan({config.RESOURCES["M4"]: m4}, page_cap=37)
    fmap = osfi.resolve_fields(list(m4.columns))
    raw = osfi.download(client, config.RESOURCES["M4"], ["1045"], fmap)
    expected = m4[(m4["Data Point Address/Adresse de point de donnee"] == "1045")
                  & (m4["Calendar Year/Annee civile"].astype(int) >= config.START_YEAR)]
    assert len(raw) == len(expected) > 37


@pytest.mark.parametrize("value", ["October 2026", "Oct 2026", "2026-10", "2026-10-31", "10",
                                   "October / Octobre", "202610", "Oct-26"])
def test_month_formats(value):
    d = osfi.parse_month(pd.Series([value]), pd.Series(["2026"])).iloc[0]
    assert (d.year, d.month) == (2026, 10)


@pytest.mark.parametrize("value", ["Q4 - 2026", "Q4", "4", "2026Q4"])
def test_quarter_formats(value):
    d = osfi.parse_quarter(pd.Series([value]), pd.Series(["2026"])).iloc[0]
    assert (d.year, d.month) == (2026, 10)


def test_unreadable_dates_fail_loudly():
    raw = sample.make_m4(start="2026-01-01", end="2026-01-01")
    raw["Calendar Month/Mois civil"] = "???"
    raw["Calendar Year/Annee civile"] = "n/a"
    fmap = osfi.resolve_fields(list(raw.columns))
    with pytest.raises(ValueError, match="Example values"):
        osfi.tidy(raw, fmap, pd.DataFrame({"code": ["1045"], "metric": ["total_assets"]}), "M")


def test_credit_ratios(result):
    con = sqlite3.connect(result["db"])
    c = db.query(con, "SELECT * FROM v_credit WHERE bank='BMO' ORDER BY date").iloc[-1]
    assert 0 < c["impaired_loan_ratio"] < 0.05
    assert c["stage2_loan_share"] > c["impaired_loan_ratio"]
    assert any("impaired" in l for l in result["lines"])
