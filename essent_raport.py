#!/usr/bin/env python3
import sqlite3
from pathlib import Path

DB_PATH = "essent_data.db"

# RAPORT DLA TEGO MIESIĄCA:
YEAR = 2025
MONTH = 10

OUT_HTML = Path(f"essent_report_{YEAR}_{MONTH:02d}.html")


# ============================================================
#  CENA POPRZEDNIEGO MIESIĄCA
# ============================================================
def get_prev_month_price(conn, year: int, month: int, energy_type: str):
    """
    Zwraca cenę jednostkową EUR/kWh (elektryczność) lub EUR/m3 (gaz)
    z ostatniego ZAKOŃCZONEGO miesiąca (< YEAR-MONTH).
    """
    cutoff = f"{year}-{month:02d}-01T00:00:00"
    cur = conn.cursor()
    cur.execute(
        """
        SELECT start_dt, consumption_volume, total_cost
        FROM consumption
        WHERE period_type = 'month'
          AND energy_type = ?
          AND start_dt < ?
          AND consumption_volume IS NOT NULL
          AND total_cost IS NOT NULL
        ORDER BY start_dt DESC
        LIMIT 1
        """,
        (energy_type, cutoff),
    )
    row = cur.fetchone()
    if not row:
        return None, None
    start_dt, vol, cost = row
    if not vol or not cost:
        return None, None
    return cost / vol, start_dt  # (cena jednostkowa, z jakiego miesiąca)


# ============================================================
#  POBIERANIE DANYCH: dni / godziny
# ============================================================
def fetch_daily(conn, year: int, month: int, energy_type: str):
    ym = f"{year}-{month:02d}"
    cur = conn.cursor()
    cur.execute(
        """
        SELECT start_dt, consumption_volume, return_supply_volume, total_volume
        FROM consumption
        WHERE period_type = 'day'
          AND energy_type = ?
          AND substr(start_dt, 1, 7) = ?
        ORDER BY start_dt
        """,
        (energy_type, ym),
    )
    return cur.fetchall()


def fetch_hourly(conn, year: int, month: int, energy_type: str):
    ym = f"{year}-{month:02d}"
    cur = conn.cursor()
    cur.execute(
        """
        SELECT start_dt, consumption_volume, return_supply_volume, total_volume
        FROM consumption
        WHERE period_type = 'hour'
          AND energy_type = ?
          AND substr(start_dt, 1, 7) = ?
        ORDER BY start_dt
        """,
        (energy_type, ym),
    )
    return cur.fetchall()


def html_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
         .replace("<", "&lt;")
         .replace(">", "&gt;")
         .replace('"', "&quot;")
    )


# ============================================================
#  GENEROWANIE RAPORTU HTML
# ============================================================
def main():
    conn = sqlite3.connect(DB_PATH)

    # Ceny z poprzedniego miesiąca
    price_elec, elec_month_dt = get_prev_month_price(conn, YEAR, MONTH, "electricity")
    price_gas, gas_month_dt = get_prev_month_price(conn, YEAR, MONTH, "gas")

    if price_elec is None and price_gas is None:
        print("Brak zakończonych miesięcy z cenami — raport niemożliwy.")
        return

    # Pobranie wolumenów
    days_elec = fetch_daily(conn, YEAR, MONTH, "electricity")
    days_gas = fetch_daily(conn, YEAR, MONTH, "gas")
    hours_elec = fetch_hourly(conn, YEAR, MONTH, "electricity")
    hours_gas = fetch_hourly(conn, YEAR, MONTH, "gas")

    conn.close()

    html = []
    html.append("<!DOCTYPE html><html lang='nl'><head><meta charset='utf-8'>")
    html.append(f"<title>Essent raport {YEAR}-{MONTH:02d}</title>")
    html.append("""
    <style>
        body { font-family: system-ui, sans-serif; background:#111; color:#eee; padding:20px; }
        h1,h2,h3 { color:#ffd480; }
        table { border-collapse: collapse; width: 100%; margin:10px 0; }
        th, td { border:1px solid #444; padding:4px 6px; font-size:13px; }
        th { background:#222; }
        tr:nth-child(even) { background:#1b1b1b; }
        tr:nth-child(odd) { background:#141414; }
        .num { text-align:right; font-family:monospace; }
        .section { margin-bottom:40px; }
        .small { font-size:11px; color:#aaa; }
    </style>
    """)
    html.append("</head><body>")

    html.append(f"<h1>Essent – raport {YEAR}-{MONTH:02d}</h1>")
    html.append("<p class='small'>Koszty netto i importu wyliczone z KOSZTU poprzedniego miesiąca (ostatniego zakończonego).</p>")

    # ======================================================
    #   SEK CENY
    # ======================================================
    html.append("<div class='section'><h2>Ceny jednostkowe</h2><table>")
    html.append("<tr><th>Typ</th><th>Źródło miesiąc</th><th>EUR / jednostkę</th></tr>")

    if price_elec is not None:
        html.append(f"<tr><td>Prąd (kWh)</td><td>{elec_month_dt[:7]}</td><td class='num'>{price_elec:.4f}</td></tr>")
    if price_gas is not None:
        html.append(f"<tr><td>Gaz (m³)</td><td>{gas_month_dt[:7]}</td><td class='num'>{price_gas:.4f}</td></tr>")

    html.append("</table></div>")

    # ======================================================
    #   DNI — ELEKTRYCZNOŚĆ
    # ======================================================
    if days_elec:
        html.append("<div class='section'><h2>Prąd – koszty dzienne</h2><table>")
        html.append("""
            <tr>
                <th>Data</th>
                <th>Zużycie [kWh]</th>
                <th>Oddanie [kWh]</th>
                <th>Netto [kWh]</th>
                <th>Koszt importu [EUR]</th>
                <th>Koszt netto [EUR]</th>
            </tr>
        """)
        for start_dt, cons, ret, tot in days_elec:
            cons = cons or 0.0
            ret  = ret or 0.0
            netto = cons + ret
            cost_import = cons * price_elec
            cost_netto  = netto * price_elec
            day = start_dt[:10]
            html.append(
                f"<tr><td>{day}</td>"
                f"<td class='num'>{cons:.3f}</td>"
                f"<td class='num'>{ret:.3f}</td>"
                f"<td class='num'>{netto:.3f}</td>"
                f"<td class='num'>{cost_import:.2f}</td>"
                f"<td class='num'>{cost_netto:.2f}</td>"
                "</tr>"
            )
        html.append("</table></div>")

    # ======================================================
    #   DNI — GAZ
    # ======================================================
    if days_gas:
        html.append("<div class='section'><h2>Gaz – koszty dzienne</h2><table>")
        html.append("""
            <tr>
                <th>Data</th>
                <th>Zużycie [m³]</th>
                <th>Oddanie [m³]</th>
                <th>Netto [m³]</th>
                <th>Koszt importu [EUR]</th>
                <th>Koszt netto [EUR]</th>
            </tr>
        """)
        for start_dt, cons, ret, tot in days_gas:
            cons = cons or 0.0
            ret  = ret or 0.0
            netto = cons + ret
            cost_import = cons * price_gas
            cost_netto  = netto * price_gas
            day = start_dt[:10]
            html.append(
                f"<tr><td>{day}</td>"
                f"<td class='num'>{cons:.3f}</td>"
                f"<td class='num'>{ret:.3f}</td>"
                f"<td class='num'>{netto:.3f}</td>"
                f"<td class='num'>{cost_import:.2f}</td>"
                f"<td class='num'>{cost_netto:.2f}</td>"
                "</tr>"
            )
        html.append("</table></div>")

    # ======================================================
    #   GODZINY — ELEKTRYCZNOŚĆ
    # ======================================================
    if hours_elec:
        html.append("<div class='section'><h2>Prąd – koszty godzinowe</h2><table>")
        html.append("""
            <tr>
                <th>Czas</th>
                <th>Zużycie [kWh]</th>
                <th>Oddanie [kWh]</th>
                <th>Netto [kWh]</th>
                <th>Koszt importu [EUR]</th>
                <th>Koszt netto [EUR]</th>
            </tr>
        """)
        for start_dt, cons, ret, tot in hours_elec:
            cons = cons or 0.0
            ret  = ret or 0.0
            netto = cons + ret
            cost_import = cons * price_elec
            cost_netto = netto * price_elec
            ts = start_dt.replace("T", " ")
            html.append(
                f"<tr><td>{ts}</td>"
                f"<td class='num'>{cons:.3f}</td>"
                f"<td class='num'>{ret:.3f}</td>"
                f"<td class='num'>{netto:.3f}</td>"
                f"<td class='num'>{cost_import:.2f}</td>"
                f"<td class='num'>{cost_netto:.2f}</td>"
                "</tr>"
            )
        html.append("</table></div>")

    # ======================================================
    #   GODZINY — GAZ
    # ======================================================
    if hours_gas:
        html.append("<div class='section'><h2>Gaz – koszty godzinowe</h2><table>")
        html.append("""
            <tr>
                <th>Czas</th>
                <th>Zużycie [m³]</th>
                <th>Oddanie [m³]</th>
                <th>Netto [m³]</th>
                <th>Koszt importu [EUR]}</th>
                <th>Koszt netto [EUR]}</th>
            </tr>
        """)
        for start_dt, cons, ret, tot in hours_gas:
            cons = cons or 0.0
            ret  = ret or 0.0
            netto = cons + ret
            cost_import = cons * price_gas
            cost_netto = netto * price_gas
            ts = start_dt.replace("T", " ")
            html.append(
                f"<tr><td>{ts}</td>"
                f"<td class='num'>{cons:.3f}</td>"
                f"<td class='num'>{ret:.3f}</td>"
                f"<td class='num'>{netto:.3f}</td>"
                f"<td class='num'>{cost_import:.2f}</td>"
                f"<td class='num'>{cost_netto:.2f}</td>"
                "</tr>"
            )
        html.append("</table></div>")

    # ======================================================
    #  ZAMKNIĘCIE HTML
    # ======================================================
    html.append("</body></html>")
    OUT_HTML.write_text("\n".join(html), encoding="utf-8")
    print("Zapisano raport:", OUT_HTML)


if __name__ == "__main__":
    main()
