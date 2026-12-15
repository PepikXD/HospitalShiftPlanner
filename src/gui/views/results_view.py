"""Pohled 3: Prohlížení nalezených rozpisů, vytížení lékařů a exporty."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from models.doctor import SHIFT_DAY, SHIFT_NIGHT


WEEKDAY_NAMES = [
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
]


class ResultsView(ttk.Frame):
    """Třetí záložka aplikace pro prohlížení vygenerovaných rozpisů a jejich export."""

    def __init__(self, parent, controller, on_status_message=None):
        """Sestaví navigátor výsledků, kalendář směn a tabulku vytížení lékařů."""
        super().__init__(parent, padding=8)
        self.controller = controller
        self.on_status_message = on_status_message

        self.results = []
        self.current_index = 0
        self.total_found_count = 0
        self.display_config = self.controller.get_config()

        self.nav_label_var = tk.StringVar(value="Rozpis 0 z 0")
        self.score_label_var = tk.StringVar(value="Skóre preferencí: -")

        self._build_layout()

    def _build_layout(self):
        """Rozvrhne horní navigační lištu a hlavní tabulky rozpisu."""
        self._build_navigation_bar()

        paned = ttk.PanedWindow(self, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        calendar_frame = ttk.LabelFrame(
            paned, text="Kalendář obsazení směn", padding=6
        )
        workload_frame = ttk.LabelFrame(
            paned, text="Souhrn služeb podle lékařů", padding=6
        )
        paned.add(calendar_frame, weight=3)
        paned.add(workload_frame, weight=2)

        self._build_calendar_table(calendar_frame)
        self._build_workload_table(workload_frame)

    def _build_navigation_bar(self):
        """Vytvoří lištu pro přepínání mezi nalezenými rozpisy a tlačítka exportu."""
        bar = ttk.LabelFrame(self, text="Navigace a export rozpisů", padding=6)
        bar.pack(fill=tk.X)

        ttk.Button(bar, text="<<", width=4, command=self._first_result).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(bar, text="<", width=4, command=self._prev_result).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Label(
            bar,
            textvariable=self.nav_label_var,
            font=("TkDefaultFont", 10, "bold"),
            anchor="center",
        ).pack(side=tk.LEFT, padx=8)
        ttk.Button(bar, text=">", width=4, command=self._next_result).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(bar, text=">>", width=4, command=self._last_result).pack(
            side=tk.LEFT, padx=2
        )

        ttk.Label(
            bar,
            textvariable=self.score_label_var,
            padding=(12, 0),
        ).pack(side=tk.LEFT)

        ttk.Button(
            bar,
            text="Exportovat JSON",
            command=self._export_json,
        ).pack(side=tk.RIGHT, padx=2)
        ttk.Button(
            bar,
            text="Exportovat HTML (pro lékaře)",
            command=self._export_html,
        ).pack(side=tk.RIGHT, padx=2)
        ttk.Button(
            bar,
            text="Načíst aktuální výsledky",
            command=self.refresh_from_controller,
        ).pack(side=tk.RIGHT, padx=6)

    def _build_calendar_table(self, parent):
        """Vytvoří tabulku rozpisu po jednotlivých dnech a směnách."""
        columns = ("day", "weekday", "day_shift", "night_shift")
        self.calendar_tree = ttk.Treeview(
            parent, columns=columns, show="headings", height=12
        )
        self.calendar_tree.heading("day", text="Den")
        self.calendar_tree.heading("weekday", text="Den v týdnu")
        self.calendar_tree.heading("day_shift", text="Denní směna (12h)")
        self.calendar_tree.heading("night_shift", text="Noční směna (12h)")

        self.calendar_tree.column("day", width=70, anchor="center")
        self.calendar_tree.column("weekday", width=120, anchor="w")
        self.calendar_tree.column("day_shift", width=320, anchor="w")
        self.calendar_tree.column("night_shift", width=320, anchor="w")

        scroll = ttk.Scrollbar(
            parent, orient=tk.VERTICAL, command=self.calendar_tree.yview
        )
        self.calendar_tree.configure(yscrollcommand=scroll.set)
        self.calendar_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_workload_table(self, parent):
        """Vytvoří tabulku počtu směn pro každého lékaře v zobrazeném rozpisu."""
        columns = ("doctor", "quals", "day_count", "night_count", "total_count")
        self.workload_tree = ttk.Treeview(
            parent, columns=columns, show="headings", height=8
        )
        self.workload_tree.heading("doctor", text="Lékař")
        self.workload_tree.heading("quals", text="Atestace")
        self.workload_tree.heading("day_count", text="Denní")
        self.workload_tree.heading("night_count", text="Noční")
        self.workload_tree.heading("total_count", text="Celkem")

        self.workload_tree.column("doctor", width=160, anchor="w")
        self.workload_tree.column("quals", width=260, anchor="w")
        self.workload_tree.column("day_count", width=80, anchor="center")
        self.workload_tree.column("night_count", width=80, anchor="center")
        self.workload_tree.column("total_count", width=80, anchor="center")

        scroll = ttk.Scrollbar(
            parent, orient=tk.VERTICAL, command=self.workload_tree.yview
        )
        self.workload_tree.configure(yscrollcommand=scroll.set)
        self.workload_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def refresh_from_controller(self):
        """Načte aktuální výsledky z kontroleru a zobrazí první nebo zachovaný index."""
        results = self.controller.get_results()
        config = self.controller.get_config()
        status = self.controller.get_engine_status()
        total_found = status.found_count if status is not None else len(results)
        self.set_results(results, config, total_found_count=total_found)

    def set_results(self, results, config=None, total_found_count=None):
        """Nastaví seznam rozpisů k prohlížení a překreslí tabulky."""
        self.results = list(results) if results is not None else []
        if total_found_count is not None:
            self.total_found_count = max(int(total_found_count), len(self.results))
        else:
            self.total_found_count = len(self.results)

        if config is not None:
            self.display_config = config
        else:
            self.display_config = self.controller.get_config()

        if not self.results:
            self.current_index = 0
        elif self.current_index >= len(self.results):
            self.current_index = 0

        self._render_current_result()

    def _render_current_result(self):
        """Vykreslí aktuálně zvolený rozpis do kalendářové i souhrnné tabulky."""
        for item in self.calendar_tree.get_children():
            self.calendar_tree.delete(item)
        for item in self.workload_tree.get_children():
            self.workload_tree.delete(item)

        stored_total = len(self.results)
        if stored_total == 0:
            if self.total_found_count > 0:
                self.nav_label_var.set("Nalezeno celkem: " + str(self.total_found_count))
            else:
                self.nav_label_var.set("Rozpis 0 z 0")
            self.score_label_var.set("Skóre preferencí: -")
            return

        result = self.results[self.current_index]
        if self.total_found_count > stored_total:
            self.nav_label_var.set(
                "Rozpis "
                + str(self.current_index + 1)
                + " z "
                + str(stored_total)
                + " uložených (celkem nalezeno: "
                + str(self.total_found_count)
                + ")"
            )
        else:
            self.nav_label_var.set(
                "Rozpis " + str(self.current_index + 1) + " z " + str(stored_total)
            )
        self.score_label_var.set("Skóre preferencí: " + str(result.preference_score))

        start_wd = self.display_config.start_weekday if self.display_config is not None else 0
        for day_idx, day_entry in enumerate(result.assignments):
            weekday_name = WEEKDAY_NAMES[(start_wd + day_idx) % 7]
            day_names = ", ".join(day_entry.get(SHIFT_DAY, [])) or "-"
            night_names = ", ".join(day_entry.get(SHIFT_NIGHT, [])) or "-"
            self.calendar_tree.insert(
                "",
                tk.END,
                values=("Den " + str(day_idx + 1), weekday_name, day_names, night_names),
            )

        listed_names = set()
        if self.display_config is not None:
            for doctor in self.display_config.doctors:
                counts = result.get_doctor_counts(doctor.name)
                quals_text = ", ".join(doctor.qualifications) if doctor.qualifications else "-"
                self.workload_tree.insert(
                    "",
                    tk.END,
                    values=(
                        doctor.name,
                        quals_text,
                        counts[SHIFT_DAY],
                        counts[SHIFT_NIGHT],
                        counts["TOTAL"],
                    ),
                )
                listed_names.add(doctor.name)

        for name in sorted(result.doctor_counts.keys()):
            if name not in listed_names:
                counts = result.get_doctor_counts(name)
                self.workload_tree.insert(
                    "",
                    tk.END,
                    values=(
                        name,
                        "-",
                        counts[SHIFT_DAY],
                        counts[SHIFT_NIGHT],
                        counts["TOTAL"],
                    ),
                )

    def _first_result(self):
        """Přejde na první nalezený rozpis."""
        if self.results:
            self.current_index = 0
            self._render_current_result()

    def _prev_result(self):
        """Přejde na předchozí nalezený rozpis."""
        if self.results and self.current_index > 0:
            self.current_index -= 1
            self._render_current_result()

    def _next_result(self):
        """Přejde na následující nalezený rozpis."""
        if self.results and self.current_index < len(self.results) - 1:
            self.current_index += 1
            self._render_current_result()

    def _last_result(self):
        """Přejde na poslední nalezený rozpis."""
        if self.results:
            self.current_index = len(self.results) - 1
            self._render_current_result()

    def _export_html(self):
        """Exportuje nalezené rozpisy do HTML přehledu pro lékaře."""
        if not self.results:
            self.refresh_from_controller()
        if not self.results:
            messagebox.showwarning("Žádné výsledky", "Nejsou k dispozici žádné rozpisy k exportu.")
            return

        output_path = filedialog.asksaveasfilename(
            title="Exportovat rozpisy do HTML (pro lékaře)",
            defaultextension=".html",
            filetypes=[("HTML soubory", "*.html"), ("Všechny soubory", "*.*")],
        )
        if not output_path:
            return
        try:
            self.controller.export_results_html(output_path, self.results)
            self._set_status("HTML přehled exportován do: " + output_path)
            messagebox.showinfo(
                "Export dokončen",
                "HTML přehled pro lékaře byl uložen do:\n" + output_path,
            )
        except Exception as err:
            messagebox.showerror("Chyba HTML exportu", str(err))

    def _export_json(self):
        """Exportuje nalezené rozpisy do strukturovaného JSON souboru."""
        if not self.results:
            self.refresh_from_controller()
        if not self.results:
            messagebox.showwarning("Žádné výsledky", "Nejsou k dispozici žádné rozpisy k exportu.")
            return

        output_path = filedialog.asksaveasfilename(
            title="Exportovat rozpisy do JSON",
            defaultextension=".json",
            filetypes=[("JSON soubory", "*.json"), ("Všechny soubory", "*.*")],
        )
        if not output_path:
            return
        try:
            self.controller.export_results_json(output_path, self.results)
            self._set_status("JSON výsledky exportovány do: " + output_path)
            messagebox.showinfo(
                "Export dokončen",
                "Výsledky byly uloženy do JSON souboru:\n" + output_path,
            )
        except Exception as err:
            messagebox.showerror("Chyba JSON exportu", str(err))

    def _set_status(self, text):
        """Předá informační zprávu do stavového řádku."""
        if self.on_status_message is not None:
            self.on_status_message(text)
