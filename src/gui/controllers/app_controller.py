"""Aplikační kontroler oddělující GUI od výpočetního jádra a práce se soubory."""

import os

from models.hospital_config import HospitalConfig
from solver.rule_validator import RuleValidator
from solver.scheduler_engine import SchedulerEngine
from utils.activity_logger import ActivityLogger
from utils.config_loader import ConfigLoader
from utils.profile_store import DoctorProfileStore


SCENARIO_ORDER = [
    ("vo1", "VO1 - Jednoduché plánování"),
    ("vt2", "VT2 - Individuální dostupnost lékařů"),
    ("vu3", "VU3 - Kvalifikace a vztahy mezi lékaři"),
    ("o4v", "O4V - Změny v průběhu plánovaného období"),
    ("r5x", "R5X - Nedostatek personálu"),
]


class AppController:
    """Hlavní kontroler aplikace zajišťující komunikaci mezi pohledy a jádrem."""

    def __init__(self, project_root=None):
        """Inicializuje cesty projektu, úložiště profilů a výpočetní jádro."""
        if project_root is None:
            # Kontroler leží v src/gui/controllers/, kořen projektu je o tři úrovně výše.
            current_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.abspath(os.path.join(current_dir, "..", "..", ".."))

        self.project_root = project_root
        self.scenarios_dir = os.path.join(self.project_root, "config", "scenarios")
        self.default_config_path = os.path.join(self.project_root, "config", "default_config.json")
        self.logs_dir = os.path.join(self.project_root, "logs")

        self.engine = SchedulerEngine()
        self.profile_store = DoctorProfileStore()
        self.auto_remember_profiles = True
        self.last_warnings = []
        self.current_results = []
        self.current_config = self._load_initial_config()

    def _load_initial_config(self):
        """Načte výchozí konfiguraci ze souboru, případně vytvoří prázdnou výchozí."""
        if os.path.isfile(self.default_config_path):
            try:
                return ConfigLoader.load_from_file(self.default_config_path)
            except Exception:
                # Pokud by byl výchozí soubor poškozen, aplikace nastartuje s čistou konfigurací.
                return HospitalConfig()
        return HospitalConfig()

    def get_config(self):
        """Vrátí aktuálně drženou konfiguraci nemocnice."""
        return self.current_config

    def set_config(self, config):
        """Nastaví aktuální konfiguraci nemocnice."""
        self.current_config = config

    def list_scenario_files(self):
        """Vrátí seznam dvojic (popisek, cesta) pro dostupné ukázkové scénáře."""
        scenarios = []
        used_paths = set()

        if os.path.isdir(self.scenarios_dir):
            filenames = sorted(os.listdir(self.scenarios_dir))
            for prefix, label in SCENARIO_ORDER:
                for filename in filenames:
                    if filename.lower().startswith(prefix) and filename.lower().endswith(".json"):
                        full_path = os.path.join(self.scenarios_dir, filename)
                        scenarios.append((label, full_path))
                        used_paths.add(full_path)

            for filename in filenames:
                if filename.lower().endswith(".json"):
                    full_path = os.path.join(self.scenarios_dir, filename)
                    if full_path not in used_paths:
                        scenarios.append((filename, full_path))
                        used_paths.add(full_path)

        if os.path.isfile(self.default_config_path):
            scenarios.append(("Výchozí konfigurace", self.default_config_path))

        return scenarios

    def load_config_file(self, file_path):
        """Načte konfiguraci z JSON souboru, uloží ji jako aktuální a ověří pravidla."""
        config = ConfigLoader.load_from_file(file_path)
        self.current_config = config
        self.last_warnings = self.validate_config(config)
        return config

    def save_config_file(self, file_path, config=None):
        """Uloží zadanou nebo aktuální konfiguraci do JSON souboru."""
        target = config if config is not None else self.current_config
        self.current_config = target
        return ConfigLoader.save_to_file(target, file_path)

    def validate_config(self, config=None):
        """Provede předběžnou kontrolu konfigurace a vrátí seznam varování."""
        target = config if config is not None else self.current_config
        validator = RuleValidator(target)
        warnings = validator.validate_configuration()
        self.last_warnings = list(warnings)
        return self.last_warnings

    def start_solver(self, config=None):
        """Uloží profily (pokud je zapnuto), ověří konfiguraci a spustí výpočet."""
        target = config if config is not None else self.current_config
        self.current_config = target

        if self.auto_remember_profiles:
            try:
                self.profile_store.save_all_profiles_from_config(target)
            except Exception:
                # Chyba ukládání paměti profilů nesmí zablokovat samotný výpočet.
                pass

        self.last_warnings = self.validate_config(target)
        self.current_results = []
        self.engine.start(target)
        return list(self.last_warnings)

    def pause_solver(self):
        """Pozastaví běžící paralelní výpočet."""
        self.engine.pause()

    def resume_solver(self):
        """Obnoví pozastavený paralelní výpočet."""
        self.engine.resume()

    def restart_solver(self, config=None):
        """Restartuje výpočet s aktuální nebo nově předanou konfigurací."""
        target = config if config is not None else self.current_config
        self.current_config = target

        if self.auto_remember_profiles:
            try:
                self.profile_store.save_all_profiles_from_config(target)
            except Exception:
                pass

        self.last_warnings = self.validate_config(target)
        self.current_results = []
        self.engine.restart(target)
        return list(self.last_warnings)

    def stop_solver(self):
        """Požádá výpočetní jádro o řízené zastavení."""
        self.engine.stop()

    def get_engine_status(self):
        """Vrátí aktuální stav výpočtu z jádra."""
        return self.engine.get_status()

    def get_results(self, limit=None):
        """Získá nalezené rozpisy z jádra a uloží je do mezipaměti kontroleru."""
        results = self.engine.get_results(limit=limit)
        self.current_results = list(results)
        return self.current_results

    def export_results_json(self, output_path, results=None):
        """Exportuje nalezené rozpisy do JSON souboru."""
        export_list = results if results is not None else self.get_results()
        return ConfigLoader.export_results_to_json(self.current_config, export_list, output_path)

    def export_results_html(self, output_path, results=None):
        """Exportuje nalezené rozpisy do přehledného HTML souboru pro lékaře."""
        export_list = results if results is not None else self.get_results()
        return ConfigLoader.export_results_to_html(self.current_config, export_list, output_path)

    def list_saved_doctor_names(self):
        """Vrátí abecedně seřazený seznam jmen lékařů v dlouhodobé paměti."""
        return self.profile_store.list_saved_doctor_names()

    def save_doctor_profile(self, doctor, start_weekday=0):
        """Uloží profil jednoho lékaře včetně jeho týdenního vzoru dostupnosti."""
        self.profile_store.save_doctor_profile(doctor, start_weekday=start_weekday)

    def save_all_profiles(self, config=None):
        """Uloží profily všech lékařů z aktuální konfigurace do paměti."""
        target = config if config is not None else self.current_config
        self.profile_store.save_all_profiles_from_config(target)

    def load_doctor_for_period(self, name, days_count, start_weekday=0):
        """Načte uloženého lékaře z paměti a předvyplní rozvrh pro zadané období."""
        return self.profile_store.load_doctor_for_period(
            name,
            days_count=days_count,
            start_weekday=start_weekday,
        )

    def delete_doctor_profile(self, name):
        """Odstraní profil lékaře z dlouhodobé paměti."""
        return self.profile_store.delete_doctor_profile(name)

    def apply_remembered_profiles(self, config=None):
        """Předvyplní lékaře v konfiguraci podle jejich uložené paměti."""
        target = config if config is not None else self.current_config
        return self.profile_store.apply_remembered_profiles(target)

    def list_log_files(self):
        """Vrátí seznam JSONL log souborů seřazený od nejnovějšího."""
        return ActivityLogger.list_log_files(self.logs_dir)

    def analyze_log_file(self, file_path):
        """Analyzuje zvolený JSONL log a vrátí přehled událostí a případných poruch."""
        return ActivityLogger.analyze_log_file(file_path)

    def shutdown(self):
        """Okamžitě a bezpečně ukončí všechny běžící procesy výpočetního jádra."""
        try:
            self.engine.shutdown_immediately()
        except Exception:
            # Při zavírání okna nesmí chyba úklidu zablokovat ukončení aplikace.
            pass
