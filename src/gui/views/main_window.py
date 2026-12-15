"""Hlavní okno aplikace s kartami a stavovým řádkem."""

import tkinter as tk
from tkinter import ttk

from gui.controllers.app_controller import AppController
from gui.views.execution_view import ExecutionView
from gui.views.log_analyzer_view import LogAnalyzerView
from gui.views.results_view import ResultsView
from gui.views.setup_view import SetupView


class MainWindow:
    """Koordinuje hlavní okno Tkinter, čtyři záložky a bezpečné ukončení aplikace."""

    def __init__(self, controller=None, root=None):
        """Vytvoří hlavní okno, aplikuje styl a napojí všechny čtyři pohledy."""
        self.controller = controller if controller is not None else AppController()
        self.root = root if root is not None else tk.Tk()

        self.root.title("Plánování směn v malé nemocnici")
        self.root.geometry("1240x820")
        self.root.minsize(1000, 680)

        self._configure_theme()
        self.status_var = tk.StringVar(value="Připraveno — vyberte scénář nebo upravte zadání.")

        self._build_widgets()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_theme(self):
        """Nastaví čistý standardní vzhled ttk prvků napříč platformami."""
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "clam" in available:
            style.theme_use("clam")

    def _build_widgets(self):
        """Sestaví notebook se čtyřmi kartami a spodní stavový řádek."""
        container = ttk.Frame(self.root)
        container.pack(fill=tk.BOTH, expand=True)

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=6, pady=(6, 2))

        self.setup_view = SetupView(
            self.notebook,
            self.controller,
            on_start_requested=self._start_from_setup,
            on_status_message=self.set_status_message,
            on_config_loaded=self._on_config_loaded,
        )
        self.execution_view = ExecutionView(
            self.notebook,
            self.controller,
            get_config_callback=self.setup_view.get_config,
            on_run_completed=self._on_run_completed,
            on_exit_requested=self._on_close,
            on_status_message=self.set_status_message,
        )
        self.results_view = ResultsView(
            self.notebook,
            self.controller,
            on_status_message=self.set_status_message,
        )
        self.log_analyzer_view = LogAnalyzerView(
            self.notebook,
            self.controller,
            on_status_message=self.set_status_message,
        )

        self.notebook.add(self.setup_view, text="1. Zadání a lékaři")
        self.notebook.add(self.execution_view, text="2. Výpočet a řízení")
        self.notebook.add(self.results_view, text="3. Nalezené rozpisy")
        self.notebook.add(self.log_analyzer_view, text="4. Historie a analýza poruch")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        status_bar = ttk.Label(
            self.root,
            textvariable=self.status_var,
            relief=tk.SUNKEN,
            anchor="w",
            padding=(8, 4),
        )
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def _on_config_loaded(self, config):
        """Synchronizuje parametry výpočtu po načtení nového scénáře či JSON souboru."""
        self.execution_view.sync_settings_from_config(config)

    def _start_from_setup(self):
        """Přepne na kartu výpočtu a zahájí generování rozpisů."""
        self.notebook.select(self.execution_view)
        self.execution_view.start_generation()

    def _on_run_completed(self, status, switch_tab=False):
        """Aktualizuje pohled výsledků i analýzu logů po dokončení běhu."""
        results = self.controller.get_results()
        config = self.controller.get_config()
        self.results_view.set_results(
            results,
            config=config,
            total_found_count=status.found_count,
        )
        self.log_analyzer_view.refresh_log_list(preferred_path=status.log_file_path)

        self.set_status_message(
            "Výpočet ukončen ("
            + str(status.state)
            + ") — nalezeno rozpisů: "
            + str(status.found_count)
            + "."
        )
        if switch_tab and results:
            self.notebook.select(self.results_view)

    def _on_tab_changed(self, _event=None):
        """Obnoví obsah cílové záložky při přepnutí uživatelem."""
        selected_tab = self.notebook.select()
        if selected_tab == str(self.results_view):
            self.results_view.refresh_from_controller()
        elif selected_tab == str(self.log_analyzer_view):
            self.log_analyzer_view.refresh_log_list()

    def set_status_message(self, message):
        """Nastaví text ve spodním stavovém řádku okna."""
        self.status_var.set(str(message))

    def _on_close(self):
        """Zastaví časovače, okamžitě ukončí procesy a zničí okno."""
        self.execution_view.cancel_polling()
        self.controller.shutdown()
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        """Spustí hlavní smyčku událostí Tkinter."""
        self.root.mainloop()
