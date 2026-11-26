"""SQLite storage and the curated SQL views."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from . import config


def connect(path: Path = config.DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def load(con: sqlite3.Connection, facts: pd.DataFrame, banks: pd.DataFrame, rates: pd.DataFrame) -> None:
    f = facts[["bank", "institution", "date", "metric", "value"]].copy()
    f["date"] = pd.to_datetime(f["date"]).dt.strftime("%Y-%m-01")
    f.to_sql("fact_osfi", con, if_exists="replace", index=False)
    banks.to_sql("dim_bank", con, if_exists="replace", index=False)
    r = rates.copy()
    if not r.empty:
        r["date"] = pd.to_datetime(r["date"]).dt.strftime("%Y-%m-01")
    r.to_sql("rates", con, if_exists="replace", index=False)
    con.executescript((config.SQL_DIR / "views.sql").read_text())
    con.execute("CREATE INDEX IF NOT EXISTS ix_fact ON fact_osfi(bank, date, metric)")
    con.commit()


def query(con: sqlite3.Connection, sql: str) -> pd.DataFrame:
    df = pd.read_sql_query(sql, con)
    if "date" in df:
        df["date"] = pd.to_datetime(df["date"])
    return df
