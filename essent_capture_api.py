#!/usr/bin/env python3

import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

CREDS_FILE = "essent_dane.json"
OUT_DIR = Path("essent_api_dump")
OUT_DIR.mkdir(exist_ok=True)


def load_credentials():
    if not os.path.exists(CREDS_FILE):
        print(f"Brak pliku {CREDS_FILE}")
        print('Utwórz np.:')
        print('{\n    "uzyszkodnik": "twoj_login",\n    "haslo": "twoje_haslo"\n}')
        exit(1)

    with open(CREDS_FILE) as f:
        data = json.load(f)

    user = data.get("uzyszkodnik")
    pwd = data.get("haslo")

    if not user or not pwd:
        print("Plik JSON nie zawiera 'uzyszkodnik' lub 'haslo'.")
        exit(1)

    return user, pwd


def main():
    username, password = load_credentials()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, slow_mo=250)
        page = browser.new_page()

        # --- przechwytywanie odpowiedzi z API ---
        counter = {"n": 0}

        def handle_response(resp):
            url = resp.url
            # interesują nas rzeczy z domeny Essent, JSON i cokolwiek co wygląda na zużycie
            if ("essent" in url.lower()
                and any(k in url.lower() for k in ["verbruik", "usage", "consumption", "meter"])
            ):
                try:
                    ctype = resp.headers.get("content-type", "")
                    if "application/json" not in ctype:
                        return
                    data = resp.json()
                except Exception:
                    return

                counter["n"] += 1
                fname = OUT_DIR / f"resp_{counter['n']:03d}.json"
                with open(fname, "w", encoding="utf-8") as f:
                    json.dump({"url": url, "data": data}, f, ensure_ascii=False, indent=2)

                print(f"[API] zapisano {fname}  ({url})")

        page.on("response", handle_response)

        # --- LOGOWANIE ---
        print("Otwieram https://mijn.essent.nl/ ...")
        page.goto("https://mijn.essent.nl/", wait_until="networkidle")

        page.wait_for_selector("#login-form")
        page.fill("#username", username)
        page.fill("#password", password)
        page.click("#login-button")
        page.wait_for_load_state("networkidle")

        if page.query_selector("#login-form"):
            print("⚠️ Logowanie nieudane.")
            input("Enter, żeby zamknąć przeglądarkę...")
            browser.close()
            return

        print("✅ Zalogowano. URL:", page.url)

        # --- /VERBRUIK ---
        print("Przechodzę do /verbruik ...")
        page.goto("https://mijn.essent.nl/verbruik", wait_until="networkidle")
        page.wait_for_selector("wl-consumption-graph-container", timeout=15000)

        # wymuszamy wszystkie tryby, żeby wszystkie API się odpaliły
        container = page.locator("wl-consumption-graph-container")

        # Stroom (kWh) / Gas (m³) – przełączamy, żeby zobaczyć jakie JSON-y lecą
        try:
            stroom_tab = container.get_by_text("Stroom (kWh)", exact=True)
            gas_tab = container.get_by_text("Gas (m³)", exact=True)
        except Exception:
            stroom_tab = gas_tab = None

        # Zakresy: Uren/Dagen/Maanden/Jaren
        for mode in ["Maanden", "Dagen", "Uren", "Jaren"]:
            try:
                print(f"\n[TRYB] klik: {mode}")
                tab = container.get_by_text(mode, exact=True)
                tab.click()
                page.wait_for_timeout(2500)
            except Exception as e:
                print(f"Nie udało się kliknąć {mode}: {e}")

        # Przełączamy też Stroom / Gas, żeby wymusić kolejne requesty
        if stroom_tab and gas_tab:
            for _ in range(2):
                print("\n[TRYB] Stroom (kWh)")
                stroom_tab.click()
                page.wait_for_timeout(2000)
                print("[TRYB] Gas (m³)")
                gas_tab.click()
                page.wait_for_timeout(2000)


                # Do sprawdzenia godzin:
                # po zalogowaniu:
        ctx = page.context

        url_hours_full = (
            "https://mijn.essent.nl/api/energy-insights/consumption-data/v1"
            "?period_type=hour"
            "&start_date=2025-09-01"
            "&end_date=2025-09-30"
            "&include_expected=false"
            "&include_current=false"
            "&account_id=0171656711"
            "&supply_address_id=0702120270"
            "&contract_group_id=000201373415"
        )

        resp = ctx.request.get(url_hours_full)
        print("HTTP status:", resp.status)
        data = {
            "url": url_hours_full,
            "data": resp.json()
        }

        from pathlib import Path
        Path("essent_api_dump/resp_hours_2025_09.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        print("Zapisano godziny dla października:", "essent_api_dump/resp_hours_2025_10.json")

                # === pobieranie dni (period_type=day) dla października ===

        url_days_full = (
            "https://mijn.essent.nl/api/energy-insights/consumption-data/v1"
            "?period_type=day"
            "&start_date=2025-10-01"
            "&end_date=2025-09-30"
            "&include_expected=false"
            "&include_current=false"
            "&account_id=0171656711"
            "&supply_address_id=0702120270"
            "&contract_group_id=000201373415"
        )

        resp2 = ctx.request.get(url_days_full)
        print("HTTP (dni):", resp2.status)

        data2 = {
            "url": url_days_full,
            "data": resp2.json()
        }

        from pathlib import Path
        Path("essent_api_dump/resp_days_2025_09.json").write_text(
            json.dumps(data2, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        print("Zapisano dni dla października -> essent_api_dump/resp_days_2025_10.json")


        print("\n✔ Zbieranie zakończone.")
        print(f"Pliki JSON są w katalogu: {OUT_DIR.resolve()}")
        input("Enter, żeby zamknąć przeglądarkę...")
        browser.close()


if __name__ == "__main__":
    main()
