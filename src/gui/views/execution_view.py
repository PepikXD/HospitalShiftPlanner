"""Pohled 2: Spuštění, řízení paralelního výpočtu a sledování worker procesů."""

import os
import tkinter as tk
from tkinter import messagebox, ttk

from models.hospital_config import MODE_LIMIT, MODE_TIMEOUT, MODE_UNLIMITED


SEARCH_MODE_LABELS = {
    MODE_UNLIMITED: "BEZ OMEZENÍ",
    MODE_LIMIT: "LIMIT N",
    MODE_TIMEOUT: "TIMEOUT X (s)",
}

LABEL_TO_SEARCH_MODE = {
    "BEZ OMEZENÍ": MODE_UNLIMITED,
    "LIMIT N": MODE_LIMIT,
    "TIMEOUT X (s)": MODE_TIMEOUT,
}

ENGINE_STATE_LABELS = {
    "IDLE": "Připraveno (IDLE)",
    "RUNNING": "Probíhá výpočet (RUNNING)",
    "PAUSED": "Pozastaveno (PAUSED)",
    "FINISHED": "Dokončeno (FINISHED)",
    "TIMEOUT": "Vypršel časový limit (TIMEOUT)",
    "STOPPED": "Zastaveno (STOPPED)",
    "ERROR": "Chyba výpočtu (ERROR)",
}

WORKER_STATE_LABELS = {
    0: "Nečinný",
    1: "Pracuje",
    2: "Pozastaven",
    3: "Dokončil",
    4: "Ukončen",
    "IDLE": "Nečinný",
    "WORKING": "Pracuje",
    "PAUSED": "Pozastaven",
    "FINISHED": "Dokončil",
    "STOPPED": "Ukončen",
}


class ExecutionView(ttk.Frame):
    """Druhá záložka aplikace pro spuštění, pozastavení, obnovení a sledování výpočtu."""

    def __init__(
        self,
        parent,
        controller,
        get_config_callback=None,
        on_run_completed=None,
        on_exit_requested=None,
        on_status_message=None,
    ):
        """Sestaví ovládací prvky výpočtu, varování, metriky a tabulku workerů."""
        super().__init__(parent, padding=8)
        self.controller = controller
        self.get_config_callback = get_config_callback
        self.on_run_completed = on_run_completed
        self.on_exit_requested = on_exit_requested
        self.on_status_message = on_status_message

        self._poll_job = None
        self._awaiting_completion = False

        self.worker_count_var = tk.StringVar(value="4")
        self.search_mode_var = tk.StringVar(value="LIMIT N")
        self.param_value_var = tk.StringVar(value="10")
        self.param_caption_var = tk.StringVar(value="Limit N:")

        self.metric_state_var = tk.StringVar(value="Připraveno (IDLE)")
        self.metric_elapsed_var = tk.StringVar(value="0.00 s")
        self.metric_found_var = tk.StringVar(value="0")
        self.metric_branches_var = tk.StringVar(value="0")
        self.metric_tasks_var = tk.StringVar(value="0 / 0")
        self.metric_log_var = tk.StringVar(value="-")

        self._build_layout()
        self.sync_settings_from_config(self.controller.get_config())
        self.refresh_status_once()

    def _build_layout(self):
        """Vytvoří sekce nastavení vyhledávání, tlačítek řízení, varování a sledování."""
        self._build_parameters_bar()
        self._build_controls_bar()
        self._build_warnings_panel()
        self._build_metrics_panel()
        self._build_workers_table()

    def _build_parameters_bar(self):
        """Vytvoří horní lištu pro nastavení počtu workerů a režimu vyhledávání."""
        frame = ttk.LabelFrame(self, text="Parametry paralelního výpočtu", padding=8)
        frame.pack(fill=tk.X)

        ttk.Label(frame, text="Počet worker procesů:").pack(side=tk.LEFT)
        ttk.Spinbox(
            frame,
            from_=1,
            to=16,
            textvariable=self.worker_count_var,
            width=5,
        ).pack(side=tk.LEFT, padx=(4, 14))

        ttk.Label(frame, text="Režim hledání:").pack(side=tk.LEFT)
        self.mode_combo = ttk.Combobox(
            frame,
            textvariable=self.search_mode_var,
            values=["BEZ OMEZENÍ", "LIMIT N", "TIMEOUT X (s)"],
            state="readonly",
            width=16,
        )
        self.mode_combo.pack(side=tk.LEFT, padx=(4, 14))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)

        ttk.Label(frame, textvariable=self.param_caption_var).pack(side=tk.LEFT)
        self.param_entry = ttk.Entry(frame, textvariable=self.param_value_var, width=10)
        self.param_entry.pack(side=tk.LEFT, padx=(4, 0))

    def _build_controls_bar(self):
        """Vytvoří lištu interaktivních tlačítek pro řízení běžícího výpočtu."""
        frame = ttk.LabelFrame(self, text="Řízení výpočtu", padding=8)
        frame.pack(fill=tk.X, pady=(6, 0))

        self.btn_start = ttk.Button(
            frame, text="Spustit generování", command=self.start_generation
        )
        self.btn_start.pack(side=tk.LEFT, padx=3)

        self.btn_pause = ttk.Button(
            frame, text="Pozastavit", command=self._pause_clicked
        )
        self.btn_pause.pack(side=tk.LEFT, padx=3)

        self.btn_resume = ttk.Button(
            frame, text="Obnovit", command=self._resume_clicked
        )
        self.btn_resume.pack(side=tk.LEFT, padx=3)

        self.btn_restart = ttk.Button(
            frame,
            text="Restartovat s aktuální konfigurací",
            command=self._restart_clicked,
        )
        self.btn_restart.pack(side=tk.LEFT, padx=3)

        self.btn_status = ttk.Button(
            frame,
            text="Zobrazit aktuální stav",
            command=self._show_status_clicked,
        )
        self.btn_status.pack(side=tk.LEFT, padx=3)

        self.btn_exit = ttk.Button(
            frame,
            text="Ukončit aplikaci",
            command=self._exit_clicked,
        )
        self.btn_exit.pack(side=tk.RIGHT, padx=3)

    def _build_warnings_panel(self):
        """Vytvoří sekci pro výpis varování z předběžné kontroly konfigurace."""
        frame = ttk.LabelFrame(
            self, text="Předběžná kontrola a varování", padding=6
        )
        frame.pack(fill=tk.X, pady=(6, 0))

        self.warnings_text = tk.Text(
            frame,
            height=4,
            wrap=tk.WORD,
            state=tk.DISABLED,
            background="#fffdf7",
        )
        scroll = ttk.Scrollbar(
            frame, orient=tk.VERTICAL, command=self.warnings_text.yview
        )
        self.warnings_text.configure(yscrollcommand=scroll.set)
        self.warnings_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_metrics_panel(self):
        """Vytvoří přehled živých metrik probíhajícího nebo dokončeného výpočtu."""
        frame = ttk.LabelFrame(self, text="Živý přehled výpočtu", padding=8)
        frame.pack(fill=tk.X, pady=(6, 0))
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)
        frame.columnconfigure(5, weight=1)

        ttk.Label(frame, text="Stav:").grid(row=0, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(
            frame,
            textvariable=self.metric_state_var,
            font=("TkDefaultFont", 9, "bold"),
        ).grid(row=0, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(frame, text="Uplynulý čas:").grid(row=0, column=2, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.metric_elapsed_var).grid(
            row=0, column=3, sticky="w", padx=4, pady=2
        )

        ttk.Label(frame, text="Nalezené rozpisy:").grid(row=0, column=4, sticky="w", padx=4, pady=2)
        ttk.Label(
            frame,
            textvariable=self.metric_found_var,
            font=("TkDefaultFont", 9, "bold"),
        ).grid(row=0, column=5, sticky="w", padx=4, pady=2)

        ttk.Label(frame, text="Prohledané větve:").grid(row=1, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.metric_branches_var).grid(
            row=1, column=1, sticky="w", padx=4, pady=2
        )

        ttk.Label(frame, text="Úlohy (hotové / celkem):").grid(row=1, column=2, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.metric_tasks_var).grid(
            row=1, column=3, sticky="w", padx=4, pady=2
        )

        ttk.Label(frame, text="Deník událostí:").grid(row=1, column=4, sticky="w", padx=4, pady=2)
        ttk.Label(frame, textvariable=self.metric_log_var).grid(
            row=1, column=5, sticky="w", padx=4, pady=2
        )

    def _build_workers_table(self):
        """Vytvoří tabulku zobrazující stav každého paralelního worker procesu."""
        frame = ttk.LabelFrame(self, text="Stav worker procesů", padding=6)
        frame.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        columns = ("worker", "pid", "state", "task", "branches", "found")
        self.workers_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=8
        )
        self.workers_tree.heading("worker", text="Worker #")
        self.workers_tree.heading("pid", text="PID")
        self.workers_tree.heading("state", text="Stav")
        self.workers_tree.heading("task", text="Úloha")
        self.workers_tree.heading("branches", text="Větve")
        self.workers_tree.heading("found", text="Nalezeno")

        self.workers_tree.column("worker", width=90, anchor="center")
        self.workers_tree.column("pid", width=90, anchor="center")
        self.workers_tree.column("state", width=120, anchor="center")
        self.workers_tree.column("task", width=110, anchor="center")
        self.workers_tree.column("branches", width=120, anchor="e")
        self.workers_tree.column("found", width=100, anchor="e")

        scroll = ttk.Scrollbar(
            frame, orient=tk.VERTICAL, command=self.workers_tree.yview
        )
        self.workers_tree.configure(yscrollcommand=scroll.set)
        self.workers_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def sync_settings_from_config(self, config):
        """Načte počet workerů a režim vyhledávání ze zadané konfigurace."""
        if config is None:
            return
        self.worker_count_var.set(str(config.worker_count))
        mode_label = SEARCH_MODE_LABELS.get(config.search_mode, "LIMIT N")
        self.search_mode_var.set(mode_label)
        if config.search_mode == MODE_TIMEOUT:
            self.param_value_var.set(str(config.timeout_seconds))
        else:
            self.param_value_var.set(str(config.solution_limit))
        self._update_param_field_state()

    def _on_mode_changed(self, _event=None):
        """Přepne popisek a aktivitu vstupu parametru podle zvoleného režimu."""
        self._update_param_field_state()

    def _update_param_field_state(self):
        """Aktualizuje viditelnost a aktivitu pole N/X pro režim hledání."""
        mode = LABEL_TO_SEARCH_MODE.get(self.search_mode_var.get(), MODE_LIMIT)
        if mode == MODE_UNLIMITED:
            self.param_caption_var.set("Parametr (neaktivní):")
            self.param_entry.configure(state=tk.DISABLED)
        elif mode == MODE_TIMEOUT:
            self.param_caption_var.set("Timeout X (s):")
            self.param_entry.configure(state=tk.NORMAL)
        else:
            self.param_caption_var.set("Limit N:")
            self.param_entry.configure(state=tk.NORMAL)

    def _collect_config_with_execution_params(self):
        """Získá konfiguraci z prvního pohledu a doplní aktuální parametry výpočtu."""
        if self.get_config_callback is not None:
            config = self.get_config_callback()
        else:
            config = self.controller.get_config()

        try:
            worker_count = int(self.worker_count_var.get().strip())
        except ValueError:
            raise ValueError("Počet worker procesů musí být celé číslo.")
        if worker_count < 1 or worker_count > 32:
            raise ValueError("Počet worker procesů musí být v rozsahu 1 až 32.")

        search_mode = LABEL_TO_SEARCH_MODE.get(self.search_mode_var.get(), MODE_LIMIT)
        config.worker_count = worker_count
        config.search_mode = search_mode

        if search_mode == MODE_LIMIT:
            try:
                limit_val = int(self.param_value_var.get().strip())
            except ValueError:
                raise ValueError("Parametr Limit N musí být celé kladné číslo.")
            if limit_val < 1:
                raise ValueError("Limit N musí být alespoň 1.")
            config.solution_limit = limit_val
        elif search_mode == MODE_TIMEOUT:
            try:
                timeout_val = float(self.param_value_var.get().strip().replace(",", "."))
            except ValueError:
                raise ValueError("Parametr Timeout X musí být kladné číslo (sekundy).")
            if timeout_val <= 0:
                raise ValueError("Timeout X musí být větší než 0 s.")
            config.timeout_seconds = timeout_val

        self.controller.set_config(config)
        return config

    def start_generation(self):
        """Spustí paralelní generování rozpisů se vstupem z formulářů."""
        try:
            config = self._collect_config_with_execution_params()
        except ValueError as err:
            messagebox.showerror("Neplatné parametry výpočtu", str(err))
            return

        try:
            warnings = self.controller.start_solver(config)
        except Exception as err:
            messagebox.showerror("Chyba spuštění výpočtu", str(err))
            return

        self._show_warnings(warnings)
        self._awaiting_completion = True
        self._set_status("Výpočet spuštěn (" + str(config.worker_count) + " worker procesy).")
        self.refresh_status_once()
        self._schedule_poll(100)

    def _pause_clicked(self):
        """Pozastaví běžící výpočet bez ztráty dosavadního postupu."""
        try:
            self.controller.pause_solver()
            self.refresh_status_once()
            self._set_status("Výpočet pozastaven.")
        except Exception as err:
            messagebox.showerror("Chyba pozastavení", str(err))

    def _resume_clicked(self):
        """Obnoví pozastavený výpočet."""
        try:
            self.controller.resume_solver()
            self._awaiting_completion = True
            self.refresh_status_once()
            self._schedule_poll(150)
            self._set_status("Výpočet obnoven.")
        except Exception as err:
            messagebox.showerror("Chyba obnovení", str(err))

    def _restart_clicked(self):
        """Ukončí případný předchozí běh a spustí výpočet znovu s aktuální konfigurací."""
        try:
            config = self._collect_config_with_execution_params()
        except ValueError as err:
            messagebox.showerror("Neplatné parametry výpočtu", str(err))
            return

        try:
            warnings = self.controller.restart_solver(config)
        except Exception as err:
            messagebox.showerror("Chyba restartu výpočtu", str(err))
            return

        self._show_warnings(warnings)
        self._awaiting_completion = True
        self._set_status("Výpočet restartován s aktuální konfigurací.")
        self.refresh_status_once()
        self._schedule_poll(100)

    def _show_status_clicked(self):
        """Aktualizuje živý přehled a zobrazí souhrn aktuálního stavu výpočtu."""
        status = self.refresh_status_once()
        if status is None:
            return
        results = self.controller.get_results()
        if self.on_run_completed is not None and results:
            self.on_run_completed(status, switch_tab=False)

        msg = (
            "Stav výpočtu: " + ENGINE_STATE_LABELS.get(status.state, status.state) + "\n"
            + "Uplynulý čas: " + "{:.2f} s".format(status.elapsed_seconds) + "\n"
            + "Celkem nalezených rozpisů: " + str(status.found_count) + "\n"
            + "Uložených vzorků k prohlížení: " + str(len(results)) + "\n"
            + "Prohledané větve: " + str(status.explored_branches) + "\n"
            + "Dokončené úlohy: " + str(status.completed_tasks) + " / " + str(status.total_tasks)
        )
        if status.error_message:
            msg += "\nChyba: " + status.error_message
        messagebox.showinfo("Aktuální stav výpočtu", msg)

    def _exit_clicked(self):
        """Vyžádá čisté ukončení aplikace přes hlavní okno."""
        if self.on_exit_requested is not None:
            self.on_exit_requested()

    def _show_warnings(self, warnings):
        """Zapíše seznam předběžných varování do textového pole."""
        self.warnings_text.configure(state=tk.NORMAL)
        self.warnings_text.delete("1.0", tk.END)
        if warnings:
            lines = ["- " + str(w) for w in warnings]
            self.warnings_text.insert("1.0", "\n".join(lines))
        else:
            self.warnings_text.insert(
                "1.0",
                "Žádná varování — předběžná kontrola konfigurace proběhla bez konfliktu.",
            )
        self.warnings_text.configure(state=tk.DISABLED)

    def _schedule_poll(self, delay_ms=200):
        """Naplánuje další periodickou kontrolu stavu bez blokování GUI vlákna."""
        self.cancel_polling()
        self._poll_job = self.after(delay_ms, self._poll_status)

    def cancel_polling(self):
        """Zruší případný naplánovaný časovač sledování."""
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None

    def _poll_status(self):
        """Pravidelně načítá EngineStatus každých 200 ms během aktivního výpočtu."""
        self._poll_job = None
        status = self.refresh_status_once()
        if status is None:
            return

        if status.state in ("RUNNING", "PAUSED"):
            self._schedule_poll(200)
        elif self._awaiting_completion:
            self._awaiting_completion = False
            if self.on_run_completed is not None:
                self.on_run_completed(status, switch_tab=False)

    def refresh_status_once(self):
        """Aktualizuje metriky, varování a tabulku workerů podle EngineStatus."""
        try:
            status = self.controller.get_engine_status()
        except Exception:
            return None

        self.metric_state_var.set(ENGINE_STATE_LABELS.get(status.state, status.state))
        self.metric_elapsed_var.set("{:.2f} s".format(status.elapsed_seconds))
        self.metric_found_var.set(str(status.found_count))
        self.metric_branches_var.set(str(status.explored_branches))
        self.metric_tasks_var.set(str(status.completed_tasks) + " / " + str(status.total_tasks))
        self.metric_log_var.set(
            os.path.basename(status.log_file_path) if status.log_file_path else "-"
        )

        if status.warnings:
            self._show_warnings(status.warnings)

        for item in self.workers_tree.get_children():
            self.workers_tree.delete(item)
        for worker in status.worker_statuses:
            if isinstance(worker, dict):
                w_id = worker.get("worker_id", worker.get("id", "-"))
                pid = worker.get("pid", "-")
                raw_state = worker.get("state", 0)
                state_text = WORKER_STATE_LABELS.get(raw_state, str(raw_state))
                task_id = worker.get("task_id", worker.get("current_task", "-"))
                if task_id in (-1, None, ""):
                    task_id = "-"
                branches = worker.get("explored_branches", worker.get("explored", 0))
                found = worker.get("found_count", worker.get("found", 0))
            else:
                w_id = getattr(worker, "worker_id", "-")
                pid = getattr(worker, "pid", "-")
                raw_state = getattr(worker, "state", 0)
                state_text = WORKER_STATE_LABELS.get(raw_state, str(raw_state))
                task_id = getattr(worker, "task_id", "-")
                branches = getattr(worker, "explored_branches", 0)
                found = getattr(worker, "found_count", 0)

            self.workers_tree.insert(
                "",
                tk.END,
                values=(w_id, pid, state_text, task_id, branches, found),
            )

        self._update_button_states(status.state)
        return status

    def _update_button_states(self, state):
        """Upraví dostupnost řídicích tlačítek podle aktuálního stavu enginu."""
        if state == "RUNNING":
            self.btn_start.configure(state=tk.DISABLED)
            self.btn_pause.configure(state=tk.NORMAL)
            self.btn_resume.configure(state=tk.DISABLED)
        elif state == "PAUSED":
            self.btn_start.configure(state=tk.DISABLED)
            self.btn_pause.configure(state=tk.DISABLED)
            self.btn_resume.configure(state=tk.NORMAL)
        else:
            self.btn_start.configure(state=tk.NORMAL)
            self.btn_pause.configure(state=tk.DISABLED)
            self.btn_resume.configure(state=tk.DISABLED)

    def _set_status(self, text):
        """Odešle zprávu do stavového řádku hlavního okna."""
        if self.on_status_message is not None:
            self.on_status_message(text)
