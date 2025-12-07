#!/usr/bin/env python3
import sqlite3
from pathlib import Path

DB_PATH = "essent_data.db"

# Rok raportu:
YEAR = 2025

OUT_HTML = Path(f"essent_raport_miesieczny_{YEAR}.html")


def fetch_monthly(conn, year: int, energy_type: str):
    """
    Zwraca listę:
    (ym, consumption_volume, return_supply_volume, total_volume, fixed_cost, variable_cost, total_cost)
    gdzie ym = 'YYYY-MM'
    """
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            substr(start_dt, 1, 7) AS ym,
            consumption_volume,
            return_supply_volume,
            total_volume,
            fixed_cost,
            variable_cost,
            total_cost
        FROM consumption
        WHERE period_type = 'month'
          AND energy_type = ?
          AND substr(start_dt, 1, 4) = ?
        ORDER BY ym
        """,
        (energy_type, str(year)),
    )
    rows = cur.fetchall()
    return rows


def fmt_num(x, digits=3):
    if x is None:
        return ""
    return f"{x:.{digits}f}"


def main():
    conn = sqlite3.connect(DB_PATH)

    elec_rows = fetch_monthly(conn, YEAR, "electricity")
    gas_rows = fetch_monthly(conn, YEAR, "gas")

    conn.close()

    html = []
    html.append("<!DOCTYPE html>")
    html.append("<html lang='nl'>")
    html.append("<head>")
    html.append("<meta charset='utf-8'>")
    html.append(f"<title>Essent – raport miesięczny {YEAR}</title>")
    html.append("""
    <style>
      body { font-family: system-ui, sans-serif; background:#111; color:#eee; padding:20px; }
      h1,h2 { color:#ffd480; }
      table { border-collapse: collapse; width: 100%; margin:10px 0 30px 0; }
      th, td { border:1px solid #444; padding:4px 6px; font-size:13px; }
      th { background:#222; }
      tr:nth-child(even) { background:#1b1b1b; }
      tr:nth-child(odd) { background:#141414; }
      .num { text-align:right; font-family:monospace; }
      .small { font-size:11px; color:#aaa; }
      .section { margin-bottom:40px; }
      tfoot td { font-weight:bold; background:#222; }
    </style>
    """)
    html.append("</head>")
    html.append("<body>")

    html.append(f"<h1>Essent – raport miesięczny {YEAR}</h1>")
    html.append("<p class='small'>Dane z API <code>period_type=month</code>, rozbite na prąd i gaz, z kolumnami brutto / oddanie / netto oraz kosztami.</p>")

    # =========================
    #  PRĄD
    # =========================
    html.append("<div class='section'>")
    html.append("<h2>Prąd (electricity)</h2>")

    if not elec_rows:
        html.append("<p class='small'>Brak danych miesięcznych dla prądu w tym roku.</p>")
    else:
        html.append("<table>")
        html.append("""
          <tr>
            <th>Miesiąc</th>
            <th>Brutto kWh (import)</th>
            <th>Oddanie kWh</th>
            <th>Netto kWh</th>
            <th>Koszt stały [€]</th>
            <th>Koszt zmienny [€]</th>
            <th>Koszt całkowity [€]</th>
          </tr>
        """)

        sum_cons = sum_ret = sum_total = 0.0
        sum_fix = sum_var = sum_tot_cost = 0.0

        for ym, cons, ret, tot, fix, var, tc in elec_rows:
            cons = cons or 0.0
            ret  = ret or 0.0
            tot  = tot if tot is not None else (cons + ret)

            fix = fix or 0.0
            var = var or 0.0
            tc  = tc or 0.0

            sum_cons += cons
            sum_ret  += ret
            sum_total += tot
            sum_fix  += fix
            sum_var  += var
            sum_tot_cost += tc

            html.append(
                "<tr>"
                f"<td>{ym}</td>"
                f"<td class='num'>{fmt_num(cons)}</td>"
                f"<td class='num'>{fmt_num(ret)}</td>"
                f"<td class='num'>{fmt_num(tot)}</td>"
                f"<td class='num'>{fmt_num(fix, 2)}</td>"
                f"<td class='num'>{fmt_num(var, 2)}</td>"
                f"<td class='num'>{fmt_num(tc, 2)}</td>"
                "</tr>"
            )

        html.append("<tfoot>")
        html.append(
            "<tr>"
            "<td>SUMA</td>"
            f"<td class='num'>{fmt_num(sum_cons)}</td>"
            f"<td class='num'>{fmt_num(sum_ret)}</td>"
            f"<td class='num'>{fmt_num(sum_total)}</td>"
            f"<td class='num'>{fmt_num(sum_fix, 2)}</td>"
            f"<td class='num'>{fmt_num(sum_var, 2)}</td>"
            f"<td class='num'>{fmt_num(sum_tot_cost, 2)}</td>"
            "</tr>"
        )
        html.append("</tfoot>")
        html.append("</table>")

    html.append("</div>")

    # =========================
    #  GAZ
    # =========================
    html.append("<div class='section'>")
    html.append("<h2>Gaz</h2>")

    if not gas_rows:
        html.append("<p class='small'>Brak danych miesięcznych dla gazu w tym roku.</p>")
    else:
        html.append("<table>")
        html.append("""
          <tr>
            <th>Miesiąc</th>
            <th>Brutto m³ (import)</th>
            <th>Oddanie m³</th>
            <th>Netto m³</th>
            <th>Koszt stały [€]</th>
            <th>Koszt zmienny [€]</th>
            <th>Koszt całkowity [€]</th>
          </tr>
        """)

        sum_cons = sum_ret = sum_total = 0.0
        sum_fix = sum_var = sum_tot_cost = 0.0

        for ym, cons, ret, tot, fix, var, tc in gas_rows:
            cons = cons or 0.0
            ret  = ret or 0.0
            tot  = tot if tot is not None else (cons + ret)

            fix = fix or 0.0
            var = var or 0.0
            tc  = tc or 0.0

            sum_cons += cons
            sum_ret  += ret
            sum_total += tot
            sum_fix  += fix
            sum_var  += var
            sum_tot_cost += tc

            html.append(
                "<tr>"
                f"<td>{ym}</td>"
                f"<td class='num'>{fmt_num(cons)}</td>"
                f"<td class='num'>{fmt_num(ret)}</td>"
                f"<td class='num'>{fmt_num(tot)}</td>"
                f"<td class='num'>{fmt_num(fix, 2)}</td>"
                f"<td class='num'>{fmt_num(var, 2)}</td>"
                f"<td class='num'>{fmt_num(tc, 2)}</td>"
                "</tr>"
            )

        html.append("<tfoot>")
        html.append(
            "<tr>"
            "<td>SUMA</td>"
            f"<td class='num'>{fmt_num(sum_cons)}</td>"
            f"<td class='num'>{fmt_num(sum_ret)}</td>"
            f"<td class='num'>{fmt_num(sum_total)}</td>"
            f"<td class='num'>{fmt_num(sum_fix, 2)}</td>"
            f"<td class='num'>{fmt_num(sum_var, 2)}</td>"
            f"<td class='num'>{fmt_num(sum_tot_cost, 2)}</td>"
            "</tr>"
        )
        html.append("</tfoot>")
        html.append("</table>")

    html.append("</div>")

    html.append("</body></html>")

    OUT_HTML.write_text("\n".join(html), encoding="utf-8")
    print("Zapisano raport miesięczny:", OUT_HTML)


if __name__ == "__main__":
    main()
