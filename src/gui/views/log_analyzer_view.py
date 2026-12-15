"""Pohled 4: Analýza historie běhů a detekce přerušených úloh po pádu."""

import json
import os
import tkinter as tk
from tkinter import messagebox, ttk


RUN_STATUS_LABELS = {
    "RUN_FINISHED": "Řádně dokončeno",
    "RUN_ABORTED": "Přerušeno uživatelem",
    "RUN_STARTED": "Neukončeno (možný pád)",
    "UNKNOWN": "Neznámý stav",
}


class LogAnalyzerView(ttk.Frame):
    """Čtvrtá záložka aplikace pro prohlížení JSONL deníků a analýzu poruch."""

    def __init__(self, parent, controller, on_status_message=None):
        """Sestaví výběr logů, varovný banner, přehled workerů a seznam událostí."""
        super().__init__(parent, padding=8)
        self.controller = controller
        self.on_status_message = on_status_message

        self.log_path_map = {}
        self.selected_log_var = tk.StringVar()

        self.meta_status_var = tk.StringVar(value="-")
        self.meta_started_var = tk.StringVar(value="-")
        self.meta_ended_var = tk.StringVar(value="-")
        self.meta_events_var = tk.StringVar(value="0")
        self.meta_malformed_var = tk.StringVar(value="0")
        self.meta_solutions_var = tk.StringVar(value="0")

        self._build_layout()
        self.refresh_log_list()

    def _build_layout(self):
        """Vytvoří horní lištu, varovný banner, souhrn běhu a tabulky."""
        self._build_top_bar()
        self._build_warning_banner()
        self._build_metadata_panel()

        paned = ttk.PanedWindow(self, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        workers_frame = ttk.LabelFrame(paned, text="Souhrn aktivity worker procesů", padding=6)
        events_frame = ttk.LabelFrame(paned, text="Chronologický záznam událostí", padding=6)
        paned.add(workers_frame, weight=2)
        paned.add(events_frame, weight=3)

        self._build_workers_table(workers_frame)
        self._build_events_table(events_frame)

    def _build_top_bar(self):
        """Vytvoří ovládací lištu pro výběr a obnovení seznamu log souborů."""
        bar = ttk.LabelFrame(self, text="Výběr souboru deníku (logs/run_*.jsonl)", padding=6)
        bar.pack(fill=tk.X)

        ttk.Button(
            bar,
            text="Obnovit seznam logů",
            command=self.refresh_log_list,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(bar, text="Log soubor:").pack(side=tk.LEFT)
        self.log_combo = ttk.Combobox(
            bar,
            textvariable=self.selected_log_var,
            state="readonly",
            width=48,
        )
        self.log_combo.pack(side=tk.LEFT, padx=(4, 6), fill=tk.X, expand=True)
        self.log_combo.bind("<<ComboboxSelected>>", self._on_log_selected)

        ttk.Button(
            bar,
            text="Analyzovat",
            command=self._analyze_selected_log,
        ).pack(side=tk.LEFT)

    def _build_warning_banner(self):
        """Vytvoří výrazný informační / varovný pruh pro detekci havárií a nedokončených úloh."""
        self.banner_frame = tk.Frame(self, bg="#eceff1", bd=1, relief=tk.SOLID)
        self.banner_frame.pack(fill=tk.X, pady=(6, 0))

        self.banner_label = tk.Label(
            self.banner_frame,
            text="Vyberte soubor deníku událostí (.jsonl) pro analýzu.",
            bg="#eceff1",
            fg="#263238",
            anchor="w",
            justify=tk.LEFT,
            padx=10,
            pady=6,
            font=("TkDefaultFont", 9, "bold"),
        )
        self.banner_label.pack(fill=tk.X)

    def _build_metadata_panel(self):
        """Vytvoří panel se základními metadaty vybraného běhu."""
        frame = ttk.LabelFrame(self, text="Souhrn běhu", padding=6)
        frame.pack(fill=tk.X, pady=(6, 0))

        for col in (1, 3, 5):
            frame.columnconfigure(col, weight=1)

        ttk.Label(frame, text="Stav běhu:").grid(row=0, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_status_var, font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=1, sticky="w", padx=4, pady=2
        )
        ttk.Label(frame, text="Začátek:").grid(row=0, column=2, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_started_var).grid(
            row=0, column=3, sticky="w", padx=4, pady=2
        )
        ttk.Label(frame, text="Konec:").grid(row=0, column=4, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_ended_var).grid(
            row=0, column=5, sticky="w", padx=4, pady=2
        )

        ttk.Label(frame, text="Platné události:").grid(row=1, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_events_var).grid(
            row=1, column=1, sticky="w", padx=4, pady=2
        )
        ttk.Label(frame, text="Poškozené řádky:").grid(row=1, column=2, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_malformed_var).grid(
            row=1, column=3, sticky="w", padx=4, pady=2
        )
        ttk.Label(frame, text="Zalogovaná řešení:").grid(row=1, column=4, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.meta_solutions_var).grid(
            row=1, column=5, sticky="w", padx=4, pady=2
        )

    def _build_workers_table(self, parent):
        """Vytvoří tabulku souhrnných statistik jednotlivých workerů."""
        columns = ("actor", "pid", "claimed", "finished", "found", "pauses", "exited")
        self.workers_tree = ttk.Treeview(
            parent, columns=columns, show="headings", height=6
        )
        self.workers_tree.heading("actor", text="Aktér")
        self.workers_tree.heading("pid", text="PID")
        self.workers_tree.heading("claimed", text="Převzaté úlohy")
        self.workers_tree.heading("finished", text="Dokončené úlohy")
        self.workers_tree.heading("found", text="Nalezeno")
        self.workers_tree.heading("pauses", text="Pozastavení")
        self.workers_tree.heading("exited", text="Řádně ukončen")

        self.workers_tree.column("actor", width=130, anchor="w")
        self.workers_tree.column("pid", width=80, anchor="center")
        self.workers_tree.column("claimed", width=110, anchor="center")
        self.workers_tree.column("finished", width=115, anchor="center")
        self.workers_tree.column("found", width=90, anchor="center")
        self.workers_tree.column("pauses", width=95, anchor="center")
        self.workers_tree.column("exited", width=110, anchor="center")

        scroll = ttk.Scrollbar(
            parent, orient=tk.VERTICAL, command=self.workers_tree.yview
        )
        self.workers_tree.configure(yscrollcommand=scroll.set)
        self.workers_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_events_table(self, parent):
        """Vytvoří tabulku podrobných událostí ze zvoleného JSONL logu."""
        columns = ("timestamp", "pid", "actor", "event_type", "details")
        self.events_tree = ttk.Treeview(
            parent, columns=columns, show="headings", height=10
        )
        self.events_tree.heading("timestamp", text="Čas")
        self.events_tree.heading("pid", text="PID")
        self.events_tree.heading("actor", text="Aktér")
        self.events_tree.heading("event_type", text="Událost")
        self.events_tree.heading("details", text="Detaily")

        self.events_tree.column("timestamp", width=165, anchor="w")
        self.events_tree.column("pid", width=70, anchor="center")
        self.events_tree.column("actor", width=110, anchor="w")
        self.events_tree.column("event_type", width=140, anchor="w")
        self.events_tree.column("details", width=320, anchor="w")

        scroll = ttk.Scrollbar(
            parent, orient=tk.VERTICAL, command=self.events_tree.yview
        )
        self.events_tree.configure(yscrollcommand=scroll.set)
        self.events_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def refresh_log_list(self, preferred_path=None):
        """Načte seznam dostupných log souborů a volitelně vybere zadaný log."""
        try:
            paths = self.controller.list_log_files()
        except Exception:
            paths = []

        self.log_path_map = {}
        display_names = []
        for path in paths:
            name = os.path.basename(path)
            if name in self.log_path_map:
                name = path
            self.log_path_map[name] = path
            display_names.append(name)

        self.log_combo["values"] = display_names
        if not display_names:
            self.selected_log_var.set("")
            self._clear_analysis()
            return

        if preferred_path:
            preferred_base = os.path.basename(preferred_path)
            if preferred_base in self.log_path_map:
                self.selected_log_var.set(preferred_base)
            else:
                self.selected_log_var.set(display_names[0])
        elif self.selected_log_var.get() not in self.log_path_map:
            self.selected_log_var.set(display_names[0])

        self._analyze_selected_log()

    def _on_log_selected(self, _event=None):
        """Spustí analýzu ihned po výběru logu z rozbalovacího seznamu."""
        self._analyze_selected_log()

    def _analyze_selected_log(self):
        """Načte a zobrazí analýzu vybraného log souboru."""
        selected_name = self.selected_log_var.get()
        file_path = self.log_path_map.get(selected_name)
        if not file_path:
            self._clear_analysis()
            return

        try:
            report = self.controller.analyze_log_file(file_path)
        except Exception as err:
            messagebox.showerror("Chyba analýzy logu", str(err))
            return

        self._render_report(report)
        if self.on_status_message is not None:
            self.on_status_message("Analyzován log: " + os.path.basename(file_path))

    def _clear_analysis(self):
        """Vyčistí tabulky a obnoví neutrální stav při prázdném výběru."""
        self._set_banner(
            "Nebyly nalezeny žádné soubory deníku událostí (.jsonl).",
            "#eceff1",
            "#263238",
        )
        self.meta_status_var.set("-")
        self.meta_started_var.set("-")
        self.meta_ended_var.set("-")
        self.meta_events_var.set("0")
        self.meta_malformed_var.set("0")
        self.meta_solutions_var.set("0")
        for item in self.workers_tree.get_children():
            self.workers_tree.delete(item)
        for item in self.events_tree.get_children():
            self.events_tree.delete(item)

    def _render_report(self, report):
        """Vykreslí výsledek analýzy ActivityLogger do banneru a tabulek."""
        run_status = report.get("run_status", "UNKNOWN")
        self.meta_status_var.set(RUN_STATUS_LABELS.get(run_status, run_status))
        self.meta_started_var.set(report.get("started_at") or "-")
        self.meta_ended_var.set(report.get("ended_at") or "-")
        self.meta_events_var.set(str(report.get("valid_events_count", 0)))
        self.meta_malformed_var.set(str(report.get("malformed_lines", 0)))
        self.meta_solutions_var.set(str(report.get("total_solutions_found", 0)))

        interrupted = report.get("interrupted_tasks", [])
        malformed = int(report.get("malformed_lines", 0))
        crash_suspected = bool(report.get("is_crash_suspected", False))

        if crash_suspected or interrupted or malformed > 0:
            warning_parts = ["VAROVÁNÍ: Běh nebyl čistě uzavřen nebo obsahuje poruchy!"]
            if interrupted:
                task_labels = [str(tid) for tid in interrupted[:10]]
                suffix = " ..." if len(interrupted) > 10 else ""
                warning_parts.append(
                    "Nedokončené (přerušené) úlohy: " + ", ".join(task_labels) + suffix
                )
            if malformed > 0:
                warning_parts.append("Poškozené / neúplné řádky v logu: " + str(malformed))
            if run_status == "RUN_STARTED" and not interrupted:
                warning_parts.append("Chybí koncový záznam RUN_FINISHED nebo RUN_ABORTED.")
            self._set_banner(" | ".join(warning_parts), "#ffebee", "#b71c1c")
        else:
            self._set_banner(
                "Běh je konzistentní — všechny převzaté úlohy byly řádně dokončeny.",
                "#e8f5e9",
                "#1b5e20",
            )

        for item in self.workers_tree.get_children():
            self.workers_tree.delete(item)
        for worker in report.get("workers", []):
            exited_text = "Ano" if worker.get("exited") else "Ne"
            self.workers_tree.insert(
                "",
                tk.END,
                values=(
                    worker.get("actor", "-"),
                    worker.get("pid", "-"),
                    worker.get("tasks_claimed", 0),
                    worker.get("tasks_finished", 0),
                    worker.get("solutions_found", 0),
                    worker.get("pauses", 0),
                    exited_text,
                ),
            )

        for item in self.events_tree.get_children():
            self.events_tree.delete(item)
        # Omezíme zobrazení posledních 500 událostí, aby tabulka zůstala svižná i u velkých logů.
        events = report.get("events", [])
        for event in events[-500:]:
            details = event.get("details", {})
            details_text = json.dumps(details, ensure_ascii=False) if details else ""
            self.events_tree.insert(
                "",
                tk.END,
                values=(
                    event.get("timestamp", ""),
                    event.get("pid", ""),
                    event.get("actor", ""),
                    event.get("event_type", ""),
                    details_text,
                ),
            )

    def _set_banner(self, text, bg_color, fg_color):
        """Aktualizuje text a barevný styl varovného pruhu."""
        self.banner_frame.configure(bg=bg_color)
        self.banner_label.configure(text=text, bg=bg_color, fg=fg_color)
