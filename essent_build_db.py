#!/usr/bin/env python3
import json
import sqlite3
from pathlib import Path

DUMP_DIR = Path("essent_api_dump")
DB_PATH = Path("essent_data.db")


def init_db(conn: sqlite3.Connection):
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS consumption (
          period_type TEXT,
          start_dt    TEXT,
          end_dt      TEXT,
          energy_type TEXT,
          consumption_volume     REAL,
          return_supply_volume   REAL,
          total_volume           REAL,
          fixed_cost             REAL,
          variable_cost          REAL,
          total_cost             REAL,
          PRIMARY KEY (period_type, start_dt, energy_type)
        )
    """)
    conn.commit()


def process_file(conn: sqlite3.Connection, path: Path):
    raw = json.loads(path.read_text())
    payload = raw.get("data")
    if not isinstance(payload, dict):
        return

    period_type = payload.get("period_type")
    consumptions = payload.get("consumptions")
    if not period_type or not isinstance(consumptions, list):
        return

    cur = conn.cursor()
    n = 0

    for c in consumptions:
        period = c.get("period", {})
        start_dt = period.get("start_date_time")
        end_dt = period.get("end_date_time")
        if not start_dt:
            continue

        for e in c.get("energy_usages", []):
            energy_type = e.get("energy_type")
            actual = e.get("actualUsage") or {}
            if not energy_type or not actual:
                continue

            consumption_volume   = actual.get("consumption_volume")
            return_supply_volume = actual.get("return_supply_volume")
            total_volume         = actual.get("total_volume")
            fixed_cost           = actual.get("fixed_cost")
            variable_cost        = actual.get("variable_cost")
            total_cost           = actual.get("total_cost") or actual.get("consumption_cost")

            cur.execute("""
                INSERT OR REPLACE INTO consumption (
                  period_type, start_dt, end_dt, energy_type,
                  consumption_volume, return_supply_volume, total_volume,
                  fixed_cost, variable_cost, total_cost
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                period_type,
                start_dt,
                end_dt,
                energy_type,
                float(consumption_volume)   if consumption_volume   is not None else None,
                float(return_supply_volume) if return_supply_volume is not None else None,
                float(total_volume)         if total_volume         is not None else None,
                float(fixed_cost)           if fixed_cost           is not None else None,
                float(variable_cost)        if variable_cost        is not None else None,
                float(total_cost)           if total_cost           is not None else None,
            ))
            n += 1

    conn.commit()
    print(f"{path.name}: zapisano/uzupełniono {n} rekordów ({period_type})")


def main():
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    files = sorted(DUMP_DIR.glob("resp_*.json"))
    if not files:
        print("Brak plików resp_*.json w", DUMP_DIR)
        return

    for p in files:
        process_file(conn, p)

    conn.close()
    print("Gotowe. Baza:", DB_PATH)


if __name__ == "__main__":
    main()
