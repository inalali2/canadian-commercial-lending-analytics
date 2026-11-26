"""Command line entry point.

    python -m cla.cli run        download live OSFI and Bank of Canada data, build everything
    python -m cla.cli discover   list OSFI data point labels, to check or change metric definitions
    python -m cla.cli run --sample   offline demo on synthetic data (clearly marked as sample)
"""
from __future__ import annotations

import argparse
import sys

import pandas as pd

from . import analysis, boc, config, db, osfi, quality, report, sample


def pull_return(client, name: str, metrics: dict, freq: str):
    rid = config.RESOURCES[name]
    print(f"[{name}] reading catalog of data points ...")
    catalog, fmap = osfi.build_catalog(client, rid)
    resolved = osfi.resolve_metrics(catalog, metrics, name)
    for r in resolved.itertuples():
        print(f"[{name}]   {r.metric:<18} -> {r.code}  {r.label[:90]}")
    print(f"[{name}] downloading {len(resolved)} data points for all banks ...")
    raw = osfi.download(client, rid, resolved["code"].tolist(), fmap)
    print(f"[{name}]   {len(raw):,} records")
    return osfi.tidy(raw, fmap, resolved, freq), resolved, catalog


def run(sample_mode: bool = False, out_dir=None, db_path=None, client=None) -> dict:
    out = out_dir or (config.OUTPUTS / "sample" if sample_mode else config.OUTPUTS)
    dbp = db_path or (config.DATA_PROCESSED / ("sample.db" if sample_mode else "lending.db"))
    config.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)

    if client is None:
        if sample_mode:
            client = sample.FakeCkan({config.RESOURCES["M4"]: sample.make_m4(),
                                      config.RESOURCES["E3"]: sample.make_e3()})
        else:
            client = osfi.CkanClient()

    m4, res_m4, _ = pull_return(client, "M4", config.M4_METRICS, "M")
    try:
        e3, res_e3, _ = pull_return(client, "E3", config.E3_METRICS, "Q")
    except LookupError as e:  # credit metrics are optional; balances still run
        print(f"[E3] skipped credit metrics: {e}")
        e3, res_e3 = m4.iloc[0:0], pd.DataFrame(columns=res_m4.columns)
    facts = pd.concat([m4, e3], ignore_index=True)
    facts = facts[facts["date"] >= f"{config.START_YEAR}-01-01"]
    facts, bank_log = osfi.map_banks(facts)
    facts = facts.dropna(subset=["bank"])
    facts, clean_log = osfi.clean(facts)
    resolved = pd.concat([res_m4, res_e3], ignore_index=True)

    if sample_mode:
        rates = sample.sample_rates()
    else:
        try:
            rates = boc.policy_rate_monthly()
        except Exception as e:  # the analysis still runs without rates
            print(f"[BoC] could not fetch policy rate: {e}")
            rates = pd.DataFrame(columns=["date", "policy_rate"])

    con = db.connect(dbp)
    db.load(con, facts, bank_log, rates)
    f = analysis.load_frames(con)

    checks = quality.run_checks(facts, bank_log, resolved, f["monthly"], clean_log=clean_log)
    snap, latest, credit_date = analysis.snapshot(f)
    events = analysis.one_off_events(f["monthly"])
    lines = analysis.insights(snap, latest, credit_date, analysis.rate_sensitivity(f), events=events)


    out.mkdir(parents=True, exist_ok=True)
    report.charts(f, snap, out / "charts", watermark="SAMPLE DATA" if sample_mode else "")
    report.excel(out / "commercial_lending_benchmark.xlsx", snap, f, checks, resolved, bank_log, lines, latest)
    report.memo(out / "insight_memo.md", lines, snap, checks, latest, credit_date, sample_mode)
    report.powerbi(out / "powerbi", f, bank_log)
    events.to_csv(out / "one_off_events.csv", index=False)
    resolved.to_csv(out / "resolved_datapoints.csv", index=False)
    if not sample_mode and out_dir is None:
        resolved.to_csv(config.DATA_PROCESSED / "resolved_datapoints.csv", index=False)
    checks.to_csv(out / "data_quality_report.csv", index=False)

    print("\nData quality")
    for r in checks.itertuples():
        print(f"  [{r.status}] {r.check}: {r.detail}")
    print("\nKey findings")
    for l in lines:
        print(f"  - {l}")
    print(f"\nOutputs written to {out}")
    return {"snap": snap, "checks": checks, "lines": lines, "out": out, "db": dbp}


def discover(words: list[str]) -> None:
    client = osfi.CkanClient()
    config.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    for name, rid in config.RESOURCES.items():
        catalog, fmap = osfi.build_catalog(client, rid)
        path = config.DATA_PROCESSED / f"catalog_{name}.csv"
        catalog.to_csv(path, index=False)
        print(f"\n[{name}] {len(catalog)} data points, saved to {path}")
        print(f"[{name}] columns: {list(fmap.values())}")
        hits = osfi.labels_matching(catalog, words) if words else catalog
        for r in hits.itertuples():
            print(f"  {r.code}  {int(r.first_year)}-{int(r.last_year)}  {r.label}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="cla")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--sample", action="store_true", help="offline demo on synthetic data")
    d = sub.add_parser("discover")
    d.add_argument("words", nargs="*", default=["business", "non-residential", "total assets", "stage"])
    a = p.parse_args(argv)
    if a.cmd == "run":
        run(sample_mode=a.sample)
    else:
        discover(a.words)


if __name__ == "__main__":
    sys.exit(main())
