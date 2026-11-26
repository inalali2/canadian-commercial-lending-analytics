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
    jump = c.loc[c.index.str.startswith("Month over month")].iloc[0]
    assert jump["status"] == "WARN" and "BMO Feb 2023" in jump["detail"]
    assert c.loc["Big Six total reconciles to all banks", "status"] == "PASS"
    assert c.loc["Peer banks mapped", "status"] == "PASS"


def test_quality_catches_duplicates():
    facts = pd.DataFrame({"bank": ["BMO", "BMO"], "date": pd.to_datetime(["2026-01-01"] * 2),
                          "metric": ["total_assets"] * 2, "value": [1.0, 1.0]})
    monthly = pd.DataFrame({"bank": ["BMO"], "date": pd.to_datetime(["2026-01-01"]),
                            "commercial_lending": [1.0], "total_assets": [1.0]})
    log = pd.DataFrame({"bank": ["BMO"], "institution": ["Bank of Montreal"], "match": ["exact"]})
    res = pd.DataFrame({"metric": ["total_assets"], "code": ["1045"], "candidates": [1]})
    c = quality.run_checks(facts, log, res, monthly, today=pd.Timestamp("2026-02-01")).set_index("check")
    assert c.loc["No duplicate records", "status"] == "FAIL"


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
