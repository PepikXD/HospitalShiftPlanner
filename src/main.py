"""Hlavní vstupní bod aplikace Plánování směn v malé nemocnici (GUI i headless)."""

import argparse
import multiprocessing
import os
import sys
import time


def _ensure_src_on_path():
    """Přidá složku src do sys.path, aby importy fungovaly z libovolného adresáře."""
    src_dir = os.path.dirname(os.path.abspath(__file__))
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)


_ensure_src_on_path()

from models.doctor import SHIFT_DAY, SHIFT_NIGHT
from solver.rule_validator import RuleValidator
from solver.scheduler_engine import SchedulerEngine
from utils.config_loader import ConfigLoader


WEEKDAY_NAMES = [
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
]


def run_headless(config_path):
    """Spustí výpočet v bezhlavém (konzolovém) režimu pro zadaný konfigurační JSON."""
    try:
        config = ConfigLoader.load_from_file(config_path)
    except Exception as err:
        print("Chyba při načítání konfigurace:", err, file=sys.stderr)
        return 1

    print("=== Plánování směn (headless) ===")
    print("Oddělení:", config.hospital_name)
    print(
        "Období:",
        config.days_count,
        "dnů | Lékařů:",
        len(config.doctors),
        "| Režim:",
        config.search_mode,
        "| Workeři:",
        config.worker_count,
    )

    validator = RuleValidator(config)
    warnings = validator.validate_configuration()
    if warnings:
        print("Předběžná kontrola (varování):")
        for warning in warnings:
            print("  -", warning)
    else:
        print("Předběžná kontrola: bez varování.")

    engine = SchedulerEngine()
    try:
        engine.start(config)
        status = engine.get_status()
        while status.state in ("RUNNING", "PAUSED"):
            time.sleep(0.1)
            status = engine.get_status()

        results = engine.get_results()
    finally:
        engine.shutdown_immediately()

    print("Stav výpočtu:", status.state, "({:.2f} s)".format(status.elapsed_seconds))
    print("Nalezeno rozpisů celkem:", status.found_count)
    if status.found_count > len(results):
        print("Uložených vzorků rozpisů:", len(results))

    if results:
        first = results[0]
        print("První nalezený rozpis (skóre preferencí:", first.preference_score, "):")
        for day_idx, day_entry in enumerate(first.assignments):
            weekday = WEEKDAY_NAMES[config.get_weekday(day_idx)]
            day_list = ", ".join(day_entry.get(SHIFT_DAY, [])) or "-"
            night_list = ", ".join(day_entry.get(SHIFT_NIGHT, [])) or "-"
            print(
                "  Den {0} ({1}): Denní=[{2}] | Noční=[{3}]".format(
                    day_idx + 1, weekday, day_list, night_list
                )
            )
        print("Souhrn směn podle lékařů (1. rozpis):")
        for doctor in config.doctors:
            counts = first.get_doctor_counts(doctor.name)
            print(
                "  - {0}: Denní={1}, Noční={2}, Celkem={3}".format(
                    doctor.name,
                    counts[SHIFT_DAY],
                    counts[SHIFT_NIGHT],
                    counts["TOTAL"],
                )
            )
    else:
        print("Nebyl nalezen žádný platný rozpis.")

    return 0


def run_gui():
    """Spustí grafické rozhraní Tkinter bez automatického zahájení výpočtu."""
    from gui.views.main_window import MainWindow

    window = MainWindow()
    window.run()
    return 0


def parse_args(argv=None):
    """Zpracuje argumenty příkazové řádky."""
    parser = argparse.ArgumentParser(
        description="Plánování směn v malé nemocnici (Tkinter GUI a headless CLI)."
    )
    parser.add_argument(
        "--headless",
        metavar="CONFIG_JSON",
        help="Spustí řešič bez grafického okna pro zadaný JSON soubor konfigurace.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    """Rozcestník mezi bezhlavým a grafickým režimem aplikace."""
    args = parse_args(argv)
    if args.headless:
        return run_headless(args.headless)
    return run_gui()


if __name__ == "__main__":
    # Nutné pro bezpečné spouštění multiprocessing spawn procesů na Windows.
    multiprocessing.freeze_support()
    sys.exit(main())
