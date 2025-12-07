#!/usr/bin/env python3
import sqlite3
from pathlib import Path
from datetime import datetime
from collections import defaultdict

DB_PATH = "essent_data.db"

# MIESIĄC DO ANALIZY
YEAR = 2025
MONTH = 9

OUT_HTML = Path(f"essent_compare_models_{YEAR}_{MONTH:02d}.html")

# ======================
#  TARYFY PRĄD
# ======================
ELEC_RATE_NORMAL = 0.26867  # €/kWh
ELEC_RATE_DAL    = 0.26625  # €/kWh

# Wynagrodzenie za oddawanie (export > import):
ELEC_EXPORT_RATE = 0.15000  # €/kWh (przychód, odejmujemy od kosztu)

# Stałe dzienne (prąd)
ELEC_FIXED_SUPPLY_PER_DAY   = 0.36121   # vaste leveringskosten
ELEC_FIXED_NETBEHEER_PER_DAY = 1.30390  # netbeheerkosten
ELEC_FIXED_TERUGLEVER_PER_DAY = 1.29129 # terugleverkosten
ELEC_FIXED_TAX_REDUCTION_PER_DAY = -1.74025  # vermindering energiebelasting

ELEC_FIXED_TOTAL_PER_DAY = (
    ELEC_FIXED_SUPPLY_PER_DAY
    + ELEC_FIXED_NETBEHEER_PER_DAY
    + ELEC_FIXED_TERUGLEVER_PER_DAY
    + ELEC_FIXED_TAX_REDUCTION_PER_DAY
)

# ======================
#  TARYFY GAZ
# ======================
GAS_RATE = 1.24444  # €/m3 (łącznie – total tarief gas)
GAS_FIXED_SUPPLY_PER_DAY   = 0.26256
GAS_FIXED_NETBEHEER_PER_DAY = 0.67421
GAS_FIXED_TOTAL_PER_DAY = GAS_FIXED_SUPPLY_PER_DAY + GAS_FIXED_NETBEHEER_PER_DAY


# ============================================================
#  POMOCNICZE
# ============================================================
def is_dal_tarief(dt: datetime) -> bool:
    """Czy dana godzina jest w daltarief (NB/Limburg)?"""
    # Weekend: sobota (5), niedziela (6) – cały dzień daltarief
    if dt.weekday() >= 5:
        return True
    # Dni robocze: 21:00–07:00
    hour = dt.hour
    if hour >= 21 or hour < 7:
        return True
    return False


def get_effective_month_price(conn, year: int, month: int, energy_type: str):
    """
    Model prosty:
    cena_jednostkowa = total_cost / consumption_volume z rekordu miesięcznego.

    Najpierw próbuje ten sam miesiąc (year-month),
    jeśli brak – bierze ostatni wcześniejszy miesiąc.
    """
    cur = conn.cursor()
    ym = f"{year}-{month:02d}"

    # 1) ten sam miesiąc
    cur.execute(
        """
        SELECT start_dt, consumption_volume, total_cost
        FROM consumption
        WHERE period_type = 'month'
          AND energy_type = ?
          AND substr(start_dt, 1, 7) = ?
          AND consumption_volume IS NOT NULL
          AND total_cost IS NOT NULL
        LIMIT 1
        """,
        (energy_type, ym),
    )
    row = cur.fetchone()
    if row:
        start_dt, vol, cost = row
        if vol and cost:
            return cost / vol, start_dt

    # 2) ostatni wcześniejszy miesiąc
    cutoff = f"{year}-{month:02d}-01T00:00:00"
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

    return cost / vol, start_dt


def fetch_hourly(conn, year: int, month: int, energy_type: str):
    ym = f"{year}-{month:02d}"
    cur = conn.cursor()
    cur.execute(
        """
        SELECT start_dt, consumption_volume, return_supply_volume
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
#  GŁÓWNY MODEL
# ============================================================
def main():
    conn = sqlite3.connect(DB_PATH)

    # Ceny uproszczone (MODEL 1)
    elec_simple_price, elec_price_month = get_effective_month_price(conn, YEAR, MONTH, "electricity")
    gas_simple_price, gas_price_month   = get_effective_month_price(conn, YEAR, MONTH, "gas")

    # Dane godzinowe (MODEL 2)
    elec_hours = fetch_hourly(conn, YEAR, MONTH, "electricity")
    gas_hours  = fetch_hourly(conn, YEAR, MONTH, "gas")

    conn.close()

    if not elec_hours and not gas_hours:
        print("Brak danych godzinowych dla wskazanego miesiąca.")
        return

    # =========================================
    #  ELEKTRYCZNOŚĆ – RZECZYWISTY MODEL GODZINOWY
    # =========================================
    # Słowniki sum: per dzień
    elec_day_data = defaultdict(lambda: {
        "cons_kwh": 0.0,
        "ret_kwh": 0.0,
        "simple_import_cost": 0.0,     # model 1
        "simple_net_cost": 0.0,        # model 1
        "real_energy_cost": 0.0,       # cons × taryfa NORMAL/DAL
        "real_export_revenue": 0.0,    # przychód za export (dodatnia liczba)
        "real_fixed_cost": 0.0,        # stałe dzienne (elo)
        "real_total_cost": 0.0,        # całość: energia - export + stałe
    })

    # Godzinowy breakdown (TABELA szczegółowa w HTML)
    elec_hour_list = []

    if elec_hours:
        # liczymy dla każdej godziny
        for start_dt, cons, ret in elec_hours:
            cons = cons or 0.0
            ret = ret or 0.0
            dt = datetime.fromisoformat(start_dt)
            day_key = dt.date().isoformat()

            # MODEL 1 – koszt uproszczony
            if elec_simple_price is not None:
                simple_import = cons * elec_simple_price
                simple_net    = (cons + ret) * elec_simple_price
            else:
                simple_import = 0.0
                simple_net    = 0.0

            # MODEL 2 – taryfy NORMAL/DAL
            if is_dal_tarief(dt):
                rate = ELEC_RATE_DAL
                tariff_label = "DAL"
            else:
                rate = ELEC_RATE_NORMAL
                tariff_label = "NORMAL"

            energy_cost = cons * rate

            # eksport: ret jest zwykle ujemny dla oddawania
            if ret < 0:
                export_kwh = -ret
                export_revenue = export_kwh * ELEC_EXPORT_RATE
            else:
                export_revenue = 0.0

            # zapis do listy godzinowej
            elec_hour_list.append({
                "dt": dt,
                "cons": cons,
                "ret": ret,
                "tariff": tariff_label,
                "rate": rate,
                "energy_cost": energy_cost,
                "export_revenue": export_revenue,
                "simple_import": simple_import,
                "simple_net": simple_net,
            })

            # agregacja dzienna
            d = elec_day_data[day_key]
            d["cons_kwh"] += cons
            d["ret_kwh"]  += ret
            d["simple_import_cost"] += simple_import
            d["simple_net_cost"]    += simple_net
            d["real_energy_cost"]   += energy_cost
            d["real_export_revenue"] += export_revenue

        # Stałe dzienne – dodajemy na każdy dzień, jeśli w ogóle były dane w tym dniu
        for day_key in elec_day_data.keys():
            elec_day_data[day_key]["real_fixed_cost"] = ELEC_FIXED_TOTAL_PER_DAY
            d = elec_day_data[day_key]
            d["real_total_cost"] = (
                d["real_energy_cost"]
                - d["real_export_revenue"]
                + d["real_fixed_cost"]
            )

    # =========================================
    #  GAZ – RZECZYWISTY MODEL GODZINOWY (prosto)
    # =========================================
    gas_day_data = defaultdict(lambda: {
        "cons_m3": 0.0,
        "simple_import_cost": 0.0,
        "real_variable_cost": 0.0,
        "real_fixed_cost": 0.0,
        "real_total_cost": 0.0,
    })

    gas_hour_list = []

    if gas_hours:
        for start_dt, cons, ret in gas_hours:
            cons = cons or 0.0
            dt = datetime.fromisoformat(start_dt)
            day_key = dt.date().isoformat()

            # MODEL 1 – uproszczony
            if gas_simple_price is not None:
                simple_import = cons * gas_simple_price
            else:
                simple_import = 0.0

            # MODEL 2 – rzeczywisty
            real_var = cons * GAS_RATE

            gas_hour_list.append({
                "dt": dt,
                "cons": cons,
                "simple_import": simple_import,
                "real_var": real_var,
            })

            d = gas_day_data[day_key]
            d["cons_m3"] += cons
            d["simple_import_cost"] += simple_import
            d["real_variable_cost"] += real_var

        # stałe dzienne gazowe
        for day_key in gas_day_data.keys():
            gas_day_data[day_key]["real_fixed_cost"] = GAS_FIXED_TOTAL_PER_DAY
            d = gas_day_data[day_key]
            d["real_total_cost"] = d["real_variable_cost"] + d["real_fixed_cost"]

    # =========================================================
    #  GENEROWANIE HTML
    # =========================================================
    html = []
    html.append("<!DOCTYPE html>")
    html.append("<html lang='nl'><head><meta charset='utf-8'>")
    html.append(f"<title>Essent – porównanie modeli {YEAR}-{MONTH:02d}</title>")
    html.append("""
    <style>
      body { font-family: system-ui, sans-serif; background:#111; color:#eee; padding:20px; }
      h1,h2,h3 { color:#ffd480; }
      table { border-collapse: collapse; width: 100%; margin:10px 0 30px 0; }
      th, td { border:1px solid #444; padding:4px 6px; font-size:12px; }
      th { background:#222; }
      tr:nth-child(even) { background:#1b1b1b; }
      tr:nth-child(odd) { background:#141414; }
      .num { text-align:right; font-family:monospace; }
      .small { font-size:11px; color:#aaa; }
      .section { margin-bottom:40px; }
    </style>
    """)
    html.append("</head><body>")

    html.append(f"<h1>Essent – porównanie modeli kosztów {YEAR}-{MONTH:02d}</h1>")

    html.append("<div class='section'>")
    html.append("<h2>Parametry modelu</h2>")
    html.append("<p class='small'>Model 1: cena = total_cost / consumption_volume z rekordu miesięcznego.</p>")
    html.append("<p class='small'>Model 2: taryfy NORMAL/DAL, stawki dzienne stałe, export PV, gaz wg taryfy 1.24444 €/m³.</p>")
    html.append("<table>")
    html.append("<tr><th>Typ</th><th>Wartość</th></tr>")
    if elec_simple_price is not None:
        html.append(f"<tr><td>Prąd – cena uproszczona</td><td class='num'>{elec_simple_price:.5f} €/kWh (miesiąc źródłowy {elec_price_month[:7]})</td></tr>")
    if gas_simple_price is not None:
        html.append(f"<tr><td>Gaz – cena uproszczona</td><td class='num'>{gas_simple_price:.5f} €/m³ (miesiąc źródłowy {gas_price_month[:7]})</td></tr>")
    html.append(f"<tr><td>Prąd NORMAL</td><td class='num'>{ELEC_RATE_NORMAL:.5f} €/kWh</td></tr>")
    html.append(f"<tr><td>Prąd DAL</td><td class='num'>{ELEC_RATE_DAL:.5f} €/kWh</td></tr>")
    html.append(f"<tr><td>Eksport PV</td><td class='num'>{ELEC_EXPORT_RATE:.5f} €/kWh (przychód)</td></tr>")
    html.append(f"<tr><td>Stałe prąd / dzień</td><td class='num'>{ELEC_FIXED_TOTAL_PER_DAY:.5f} €/dzień</td></tr>")
    html.append(f"<tr><td>Stałe gaz / dzień</td><td class='num'>{GAS_FIXED_TOTAL_PER_DAY:.5f} €/dzień</td></tr>")
    html.append("</table>")
    html.append("</div>")

    # ===========================
    #  PRĄD – DZIEŃ: PORÓWNANIE
    # ===========================
    if elec_day_data:
        html.append("<div class='section'>")
        html.append("<h2>Prąd – dzienny koszt: model uproszczony vs rzeczywisty</h2>")
        html.append("<table>")
        html.append("""
          <tr>
            <th>Data</th>
            <th>Zużycie [kWh]</th>
            <th>Oddanie [kWh]</th>
            <th>MODEL 1: koszt importu [€]</th>
            <th>MODEL 2: koszt energii [€]</th>
            <th>MODEL 2: przychód z eksportu [€]</th>
            <th>MODEL 2: stałe dzienne [€]</th>
            <th>MODEL 2: koszt całkowity [€]</th>
          </tr>
        """)
        for day in sorted(elec_day_data.keys()):
            d = elec_day_data[day]
            html.append(
                "<tr>"
                f"<td>{day}</td>"
                f"<td class='num'>{d['cons_kwh']:.3f}</td>"
                f"<td class='num'>{d['ret_kwh']:.3f}</td>"
                f"<td class='num'>{d['simple_import_cost']:.2f}</td>"
                f"<td class='num'>{d['real_energy_cost']:.2f}</td>"
                f"<td class='num'>{d['real_export_revenue']:.2f}</td>"
                f"<td class='num'>{d['real_fixed_cost']:.2f}</td>"
                f"<td class='num'>{d['real_total_cost']:.2f}</td>"
                "</tr>"
            )
        html.append("</table>")
        html.append("</div>")

        # Godziny – szczegół
        html.append("<div class='section'>")
        html.append("<h2>Prąd – szczegóły godzinowe (MODEL 2 + MODEL 1)</h2>")
        html.append("<table>")
        html.append("""
          <tr>
            <th>Czas</th>
            <th>Tarief</th>
            <th>Zużycie [kWh]</th>
            <th>Oddanie [kWh]</th>
            <th>Stawka [€/kWh]</th>
            <th>MODEL 2: koszt energii [€]</th>
            <th>MODEL 2: przychód eksport [€]</th>
            <th>MODEL 1: koszt importu [€]</th>
            <th>MODEL 1: koszt netto [€]</th>
          </tr>
        """)
        for row in sorted(elec_hour_list, key=lambda r: r["dt"]):
            ts = row["dt"].strftime("%Y-%m-%d %H:%M")
            html.append(
                "<tr>"
                f"<td>{ts}</td>"
                f"<td>{row['tariff']}</td>"
                f"<td class='num'>{row['cons']:.3f}</td>"
                f"<td class='num'>{row['ret']:.3f}</td>"
                f"<td class='num'>{row['rate']:.5f}</td>"
                f"<td class='num'>{row['energy_cost']:.2f}</td>"
                f"<td class='num'>{row['export_revenue']:.2f}</td>"
                f"<td class='num'>{row['simple_import']:.2f}</td>"
                f"<td class='num'>{row['simple_net']:.2f}</td>"
                "</tr>"
            )
        html.append("</table>")
        html.append("</div>")

    # ===========================
    #  GAZ – DZIEŃ: PORÓWNANIE
    # ===========================
    if gas_day_data:
        html.append("<div class='section'>")
        html.append("<h2>Gaz – dzienny koszt: model uproszczony vs rzeczywisty</h2>")
        html.append("<table>")
        html.append("""
          <tr>
            <th>Data</th>
            <th>Zużycie [m³]</th>
            <th>MODEL 1: koszt [€]</th>
            <th>MODEL 2: koszt zmienny [€]</th>
            <th>MODEL 2: stałe dzienne [€]</th>
            <th>MODEL 2: koszt całkowity [€]</th>
          </tr>
        """)
        for day in sorted(gas_day_data.keys()):
            d = gas_day_data[day]
            html.append(
                "<tr>"
                f"<td>{day}</td>"
                f"<td class='num'>{d['cons_m3']:.3f}</td>"
                f"<td class='num'>{d['simple_import_cost']:.2f}</td>"
                f"<td class='num'>{d['real_variable_cost']:.2f}</td>"
                f"<td class='num'>{d['real_fixed_cost']:.2f}</td>"
                f"<td class='num'>{d['real_total_cost']:.2f}</td>"
                "</tr>"
            )
        html.append("</table>")
        html.append("</div>")

    html.append("</body></html>")
    OUT_HTML.write_text("\n".join(html), encoding="utf-8")
    print("Zapisano:", OUT_HTML)


if __name__ == "__main__":
    main()
