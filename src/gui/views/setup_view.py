"""Pohled 1: Zadání parametrů nemocnice, pravidel a dostupnosti lékařů."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from models.doctor import (
    Doctor,
    SHIFT_DAY,
    SHIFT_NIGHT,
    STATE_AVAILABLE,
    STATE_PREFERRED,
    STATE_UNAVAILABLE,
)
from models.hospital_config import (
    HospitalConfig,
    PairRule,
    QualificationRequirement,
)


WEEKDAY_NAMES = [
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
]

WEEKDAY_SHORT = ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]

SLOT_CYCLE = {
    STATE_AVAILABLE: STATE_UNAVAILABLE,
    STATE_UNAVAILABLE: STATE_PREFERRED,
    STATE_PREFERRED: STATE_AVAILABLE,
}

SLOT_STYLES = {
    STATE_AVAILABLE: {
        "text": "Dostupný",
        "bg": "#c8e6c9",
        "fg": "#1b5e20",
        "activebackground": "#a5d6a7",
    },
    STATE_UNAVAILABLE: {
        "text": "Nedostupný",
        "bg": "#ffcdd2",
        "fg": "#b71c1c",
        "activebackground": "#ef9a9a",
    },
    STATE_PREFERRED: {
        "text": "Preferuje",
        "bg": "#bbdefb",
        "fg": "#0d47a1",
        "activebackground": "#90caf9",
    },
}

RULE_TYPE_TO_LABEL = {
    "NEVER_TOGETHER": "Nesmí sloužit spolu",
    "TOGETHER_WITH_ANY": "Musí sloužit s jedním z",
}
LABEL_TO_RULE_TYPE = {
    "Nesmí sloužit spolu": "NEVER_TOGETHER",
    "Musí sloužit s jedním z": "TOGETHER_WITH_ANY",
}

DAY_SCOPE_TO_LABEL = {
    "ALWAYS": "Vždy",
    "WEEKDAYS": "Všední dny",
    "WEEKENDS": "Víkendy",
}
LABEL_TO_DAY_SCOPE = {
    "Vždy": "ALWAYS",
    "Všední dny": "WEEKDAYS",
    "Víkendy": "WEEKENDS",
}

SHIFT_SCOPE_TO_LABEL = {
    "ALL": "Vše",
    "DAY": "Denní",
    "NIGHT": "Noční",
}
LABEL_TO_SHIFT_SCOPE = {
    "Vše": "ALL",
    "Denní": "DAY",
    "Noční": "NIGHT",
}


class SetupView(ttk.Frame):
    """První záložka aplikace pro konfiguraci oddělení, pravidel a lékařů."""

    def __init__(
        self,
        parent,
        controller,
        on_start_requested=None,
        on_status_message=None,
        on_config_loaded=None,
    ):
        """Sestaví formuláře, tabulky pravidel a interaktivní mřížku dostupnosti."""
        super().__init__(parent, padding=8)
        self.controller = controller
        self.on_start_requested = on_start_requested
        self.on_status_message = on_status_message
        self.on_config_loaded = on_config_loaded

        self.doctors = []
        self.qualification_requirements = []
        self.pair_rules = []
        self.daily_demand_overrides = {}
        self.selected_doctor_index = None
        self.grid_buttons = {}
        self.scenario_map = {}

        self._init_variables()
        self._build_layout()
        self._refresh_scenarios_dropdown()
        self._refresh_saved_doctors_dropdown()
        self.load_config_into_ui(self.controller.get_config())

    def _init_variables(self):
        """Inicializuje Tkinter proměnné formulářových polí."""
        self.scenario_var = tk.StringVar()
        self.hospital_name_var = tk.StringVar(value="Nemocniční oddělení")
        self.days_count_var = tk.StringVar(value="7")
        self.start_weekday_var = tk.StringVar(value="Pondělí")
        self.weekday_day_var = tk.StringVar(value="1")
        self.weekend_day_var = tk.StringVar(value="1")
        self.weekday_night_var = tk.StringVar(value="1")
        self.weekend_night_var = tk.StringVar(value="1")
        self.max_one_shift_var = tk.BooleanVar(value=True)
        self.forbid_day_after_night_var = tk.BooleanVar(value=True)

        self.override_day_var = tk.StringVar(value="1")
        self.override_shift_var = tk.StringVar(value="Denní")
        self.override_count_var = tk.StringVar(value="1")

        self.qual_name_var = tk.StringVar()
        self.qual_min_var = tk.StringVar(value="1")
        self.qual_scope_var = tk.StringVar(value="Vše")

        self.pair_type_var = tk.StringVar(value="Nesmí sloužit spolu")
        self.pair_doctor_a_var = tk.StringVar()
        self.pair_targets_var = tk.StringVar()
        self.pair_scope_var = tk.StringVar(value="Vždy")

        self.saved_doctor_var = tk.StringVar()
        self.auto_remember_var = tk.BooleanVar(value=self.controller.auto_remember_profiles)

        self.doc_name_var = tk.StringVar()
        self.doc_quals_var = tk.StringVar()
        self.doc_min_total_var = tk.StringVar(value="0")
        self.doc_max_total_var = tk.StringVar(value="")
        self.doc_min_week_var = tk.StringVar(value="0")
        self.doc_max_week_var = tk.StringVar(value="")
        self.doc_min_day_week_var = tk.StringVar(value="0")
        self.doc_min_night_week_var = tk.StringVar(value="0")
        self.doc_max_consec_days_var = tk.StringVar(value="")
        self.doc_max_consec_nights_var = tk.StringVar(value="")

        self.vacation_from_var = tk.StringVar(value="1")
        self.vacation_to_var = tk.StringVar(value="1")

    def _build_layout(self):
        """Rozdělí pohled na horní lištu a dva hlavní sloupce (oddělení a lékaři)."""
        self._build_top_toolbar()

        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        left_container = ttk.Frame(paned)
        right_container = ttk.Frame(paned)
        paned.add(left_container, weight=4)
        paned.add(right_container, weight=6)

        self._build_left_scrollable_panel(left_container)
        self._build_right_doctors_panel(right_container)

    def _build_top_toolbar(self):
        """Vytvoří horní nástrojovou lištu pro výběr scénářů a práci s JSON."""
        toolbar = ttk.LabelFrame(self, text="Scénáře a soubory konfigurace", padding=6)
        toolbar.pack(fill=tk.X)

        ttk.Label(toolbar, text="Ukázkový scénář:").pack(side=tk.LEFT, padx=(0, 4))
        self.scenario_combo = ttk.Combobox(
            toolbar,
            textvariable=self.scenario_var,
            state="readonly",
            width=36,
        )
        self.scenario_combo.pack(side=tk.LEFT, padx=(0, 4))
        self.scenario_combo.bind("<<ComboboxSelected>>", self._on_scenario_selected)

        ttk.Button(
            toolbar,
            text="Načíst scénář",
            command=self._load_selected_scenario,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            toolbar,
            text="Načíst JSON",
            command=self._browse_load_json,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            toolbar,
            text="Uložit JSON",
            command=self._browse_save_json,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            toolbar,
            text="Ověřit zadání",
            command=self._validate_and_show,
        ).pack(side=tk.LEFT, padx=2)

        if self.on_start_requested is not None:
            ttk.Button(
                toolbar,
                text="Spustit výpočet >>",
                command=self.on_start_requested,
            ).pack(side=tk.RIGHT, padx=2)

    def _build_left_scrollable_panel(self, parent):
        """Vytvoří posuvný levý panel pro nastavení oddělení a pravidel."""
        canvas = tk.Canvas(parent, highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        inner = ttk.Frame(canvas, padding=(0, 0, 6, 0))

        inner.bind(
            "<Configure>",
            lambda event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(window_id, width=event.width),
        )
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._bind_mousewheel(canvas)
        self._build_hospital_settings_section(inner)
        self._build_overrides_section(inner)
        self._build_qualifications_section(inner)
        self._build_pair_rules_section(inner)

    def _build_hospital_settings_section(self, parent):
        """Vytvoří sekci základních parametrů oddělení a personálních požadavků."""
        frame = ttk.LabelFrame(parent, text="Parametry nemocnice a období", padding=8)
        frame.pack(fill=tk.X, pady=(0, 6))
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)

        ttk.Label(frame, text="Název oddělení:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(frame, textvariable=self.hospital_name_var).grid(
            row=0, column=1, columnspan=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(frame, text="Počet dnů:").grid(row=1, column=0, sticky="w", pady=2)
        days_frame = ttk.Frame(frame)
        days_frame.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Spinbox(
            days_frame,
            from_=1,
            to=90,
            textvariable=self.days_count_var,
            width=6,
        ).pack(side=tk.LEFT)
        ttk.Button(
            days_frame,
            text="Použít dny",
            command=self._apply_days_or_weekday_change,
        ).pack(side=tk.LEFT, padx=(4, 0))

        ttk.Label(frame, text="Počáteční den:").grid(row=1, column=2, sticky="w", pady=2)
        weekday_combo = ttk.Combobox(
            frame,
            textvariable=self.start_weekday_var,
            values=WEEKDAY_NAMES,
            state="readonly",
            width=12,
        )
        weekday_combo.grid(row=1, column=3, sticky="ew", padx=(4, 0), pady=2)
        weekday_combo.bind(
            "<<ComboboxSelected>>",
            lambda event: self._apply_days_or_weekday_change(),
        )

        ttk.Label(frame, text="Denní (Po–Pá):").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Spinbox(
            frame, from_=0, to=50, textvariable=self.weekday_day_var, width=6
        ).grid(row=2, column=1, sticky="w", padx=(4, 8), pady=2)

        ttk.Label(frame, text="Denní (So–Ne):").grid(row=2, column=2, sticky="w", pady=2)
        ttk.Spinbox(
            frame, from_=0, to=50, textvariable=self.weekend_day_var, width=6
        ).grid(row=2, column=3, sticky="w", padx=(4, 0), pady=2)

        ttk.Label(frame, text="Noční (Po–Pá):").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Spinbox(
            frame, from_=0, to=50, textvariable=self.weekday_night_var, width=6
        ).grid(row=3, column=1, sticky="w", padx=(4, 8), pady=2)

        ttk.Label(frame, text="Noční (So–Ne):").grid(row=3, column=2, sticky="w", pady=2)
        ttk.Spinbox(
            frame, from_=0, to=50, textvariable=self.weekend_night_var, width=6
        ).grid(row=3, column=3, sticky="w", padx=(4, 0), pady=2)

        ttk.Checkbutton(
            frame,
            text="Max 1 směna denně",
            variable=self.max_one_shift_var,
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Checkbutton(
            frame,
            text="Zákaz denní směny po noční",
            variable=self.forbid_day_after_night_var,
        ).grid(row=4, column=2, columnspan=2, sticky="w", pady=(4, 0))

    def _build_overrides_section(self, parent):
        """Vytvoří editor výjimek počtu lékařů pro konkrétní dny."""
        frame = ttk.LabelFrame(parent, text="Výjimky obsazení konkrétního dne", padding=8)
        frame.pack(fill=tk.X, pady=(0, 6))

        columns = ("day", "shift", "count")
        self.overrides_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=3
        )
        self.overrides_tree.heading("day", text="Den")
        self.overrides_tree.heading("shift", text="Směna")
        self.overrides_tree.heading("count", text="Počet")
        self.overrides_tree.column("day", width=110)
        self.overrides_tree.column("shift", width=80)
        self.overrides_tree.column("count", width=60, anchor="center")
        self.overrides_tree.pack(fill=tk.X, pady=(0, 4))

        controls = ttk.Frame(frame)
        controls.pack(fill=tk.X)
        ttk.Label(controls, text="Den:").pack(side=tk.LEFT)
        self.override_day_spin = ttk.Spinbox(
            controls, from_=1, to=90, textvariable=self.override_day_var, width=4
        )
        self.override_day_spin.pack(side=tk.LEFT, padx=(2, 6))
        ttk.Combobox(
            controls,
            textvariable=self.override_shift_var,
            values=["Denní", "Noční"],
            state="readonly",
            width=7,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Label(controls, text="Lékařů:").pack(side=tk.LEFT)
        ttk.Spinbox(
            controls, from_=0, to=50, textvariable=self.override_count_var, width=4
        ).pack(side=tk.LEFT, padx=(2, 6))
        ttk.Button(controls, text="Nastavit", command=self._add_override).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(controls, text="Odebrat", command=self._remove_override).pack(
            side=tk.LEFT, padx=2
        )

    def _build_qualifications_section(self, parent):
        """Vytvoří tabulku a formulář kvalifikačních požadavků."""
        frame = ttk.LabelFrame(parent, text="Požadavky na atestace", padding=8)
        frame.pack(fill=tk.X, pady=(0, 6))

        columns = ("qual", "min_count", "scope")
        self.qual_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=3
        )
        self.qual_tree.heading("qual", text="Atestace")
        self.qual_tree.heading("min_count", text="Min. počet")
        self.qual_tree.heading("scope", text="Směny")
        self.qual_tree.column("qual", width=130)
        self.qual_tree.column("min_count", width=75, anchor="center")
        self.qual_tree.column("scope", width=70, anchor="center")
        self.qual_tree.pack(fill=tk.X, pady=(0, 4))

        row1 = ttk.Frame(frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="Atestace:").pack(side=tk.LEFT)
        ttk.Entry(row1, textvariable=self.qual_name_var, width=16).pack(
            side=tk.LEFT, padx=(4, 6), fill=tk.X, expand=True
        )
        ttk.Label(row1, text="Min:").pack(side=tk.LEFT)
        ttk.Spinbox(
            row1, from_=1, to=20, textvariable=self.qual_min_var, width=4
        ).pack(side=tk.LEFT, padx=(2, 6))
        ttk.Combobox(
            row1,
            textvariable=self.qual_scope_var,
            values=["Vše", "Denní", "Noční"],
            state="readonly",
            width=7,
        ).pack(side=tk.LEFT)

        row2 = ttk.Frame(frame)
        row2.pack(fill=tk.X, pady=(2, 0))
        ttk.Button(row2, text="Přidat požadavek", command=self._add_qual_req).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(row2, text="Odebrat vybraný", command=self._remove_qual_req).pack(
            side=tk.LEFT
        )

    def _build_pair_rules_section(self, parent):
        """Vytvoří tabulku a formulář pravidel společných či zakázaných služeb."""
        frame = ttk.LabelFrame(parent, text="Vztahy mezi lékaři (párová pravidla)", padding=8)
        frame.pack(fill=tk.X, pady=(0, 6))

        columns = ("type", "doc_a", "targets", "scope")
        self.pair_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=4
        )
        self.pair_tree.heading("type", text="Pravidlo")
        self.pair_tree.heading("doc_a", text="Lékař A")
        self.pair_tree.heading("targets", text="Cíloví lékaři")
        self.pair_tree.heading("scope", text="Platnost")
        self.pair_tree.column("type", width=130)
        self.pair_tree.column("doc_a", width=75)
        self.pair_tree.column("targets", width=110)
        self.pair_tree.column("scope", width=75)
        self.pair_tree.pack(fill=tk.X, pady=(0, 4))

        row1 = ttk.Frame(frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Combobox(
            row1,
            textvariable=self.pair_type_var,
            values=["Nesmí sloužit spolu", "Musí sloužit s jedním z"],
            state="readonly",
            width=21,
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(
            row1,
            textvariable=self.pair_scope_var,
            values=["Vždy", "Všední dny", "Víkendy"],
            state="readonly",
            width=11,
        ).pack(side=tk.LEFT)

        row2 = ttk.Frame(frame)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="Lékař A:").pack(side=tk.LEFT)
        self.pair_doc_a_combo = ttk.Combobox(
            row2, textvariable=self.pair_doctor_a_var, width=11
        )
        self.pair_doc_a_combo.pack(side=tk.LEFT, padx=(4, 6))
        ttk.Label(row2, text="Cíl (čárkou):").pack(side=tk.LEFT)
        ttk.Entry(row2, textvariable=self.pair_targets_var, width=16).pack(
            side=tk.LEFT, padx=(4, 0), fill=tk.X, expand=True
        )

        row3 = ttk.Frame(frame)
        row3.pack(fill=tk.X, pady=(2, 0))
        ttk.Button(row3, text="Přidat pravidlo", command=self._add_pair_rule).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(row3, text="Odebrat vybrané", command=self._remove_pair_rule).pack(
            side=tk.LEFT
        )

    def _build_right_doctors_panel(self, parent):
        """Vytvoří pravý panel se seznamem lékařů, pamětí profilů a mřížkou směn."""
        self._build_doctor_memory_bar(parent)

        middle = ttk.Frame(parent)
        middle.pack(fill=tk.X, pady=(6, 0))
        self._build_doctor_list_box(middle)
        self._build_doctor_editor_box(middle)

        self._build_schedule_grid_box(parent)

    def _build_doctor_memory_bar(self, parent):
        """Vytvoří lištu pro trvalou paměť profilů a rozvrhů lékařů."""
        frame = ttk.LabelFrame(
            parent,
            text="Paměť rozvrhů lékařů (načítání minulých týdnů a preferencí)",
            padding=6,
        )
        frame.pack(fill=tk.X)

        top_row = ttk.Frame(frame)
        top_row.pack(fill=tk.X)
        ttk.Label(top_row, text="Uložený lékař:").pack(side=tk.LEFT)
        self.saved_doctor_combo = ttk.Combobox(
            top_row,
            textvariable=self.saved_doctor_var,
            state="readonly",
            width=20,
        )
        self.saved_doctor_combo.pack(side=tk.LEFT, padx=(4, 4))
        ttk.Button(
            top_row,
            text="Načíst uloženého lékaře z paměti",
            command=self._load_doctor_from_memory,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            top_row,
            text="Uložit profily lékařů do paměti",
            command=self._save_all_doctors_to_memory,
        ).pack(side=tk.LEFT, padx=2)

        bottom_row = ttk.Frame(frame)
        bottom_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Checkbutton(
            bottom_row,
            text="Automaticky zapamatovat profily při spuštění",
            variable=self.auto_remember_var,
            command=self._on_auto_remember_toggled,
        ).pack(side=tk.LEFT)
        ttk.Button(
            bottom_row,
            text="Smazat vybraný profil z paměti",
            command=self._delete_doctor_from_memory,
        ).pack(side=tk.RIGHT)

    def _build_doctor_list_box(self, parent):
        """Vytvoří seznam lékařů v aktuální konfiguraci."""
        frame = ttk.LabelFrame(parent, text="Seznam lékařů", padding=6)
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 6))

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.doctors_listbox = tk.Listbox(list_frame, width=24, height=8, exportselection=False)
        scrollbar = ttk.Scrollbar(
            list_frame, orient=tk.VERTICAL, command=self.doctors_listbox.yview
        )
        self.doctors_listbox.configure(yscrollcommand=scrollbar.set)
        self.doctors_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.doctors_listbox.bind("<<ListboxSelect>>", self._on_doctor_selected)

        btn_row = ttk.Frame(frame)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row, text="Přidat lékaře", command=self._add_doctor).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2)
        )
        ttk.Button(btn_row, text="Odebrat lékaře", command=self._remove_doctor).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 0)
        )

    def _build_doctor_editor_box(self, parent):
        """Vytvoří editor parametrů a limitů vybraného lékaře."""
        frame = ttk.LabelFrame(parent, text="Parametry vybraného lékaře", padding=6)
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)

        ttk.Label(frame, text="Jméno:").grid(row=0, column=0, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_name_var).grid(
            row=0, column=1, sticky="ew", padx=(4, 8), pady=1
        )
        ttk.Label(frame, text="Atestace (čárkou):").grid(row=0, column=2, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_quals_var).grid(
            row=0, column=3, sticky="ew", padx=(4, 0), pady=1
        )

        ttk.Label(frame, text="Min celkem:").grid(row=1, column=0, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_min_total_var, width=8).grid(
            row=1, column=1, sticky="ew", padx=(4, 8), pady=1
        )
        ttk.Label(frame, text="Max celkem:").grid(row=1, column=2, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_max_total_var, width=8).grid(
            row=1, column=3, sticky="ew", padx=(4, 0), pady=1
        )

        ttk.Label(frame, text="Min / týden:").grid(row=2, column=0, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_min_week_var, width=8).grid(
            row=2, column=1, sticky="ew", padx=(4, 8), pady=1
        )
        ttk.Label(frame, text="Max / týden:").grid(row=2, column=2, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_max_week_var, width=8).grid(
            row=2, column=3, sticky="ew", padx=(4, 0), pady=1
        )

        ttk.Label(frame, text="Min denní / týd.:").grid(row=3, column=0, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_min_day_week_var, width=8).grid(
            row=3, column=1, sticky="ew", padx=(4, 8), pady=1
        )
        ttk.Label(frame, text="Min noční / týd.:").grid(row=3, column=2, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_min_night_week_var, width=8).grid(
            row=3, column=3, sticky="ew", padx=(4, 0), pady=1
        )

        ttk.Label(frame, text="Max po sobě den.:").grid(row=4, column=0, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_max_consec_days_var, width=8).grid(
            row=4, column=1, sticky="ew", padx=(4, 8), pady=1
        )
        ttk.Label(frame, text="Max po sobě noč.:").grid(row=4, column=2, sticky="w", pady=1)
        ttk.Entry(frame, textvariable=self.doc_max_consec_nights_var, width=8).grid(
            row=4, column=3, sticky="ew", padx=(4, 0), pady=1
        )

        action_row = ttk.Frame(frame)
        action_row.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        ttk.Label(
            action_row,
            text="(Prázdné Max pole = bez omezení)",
            foreground="#555555",
        ).pack(side=tk.LEFT)
        ttk.Button(
            action_row,
            text="Uložit změny lékaře",
            command=self._save_selected_doctor_clicked,
        ).pack(side=tk.RIGHT)

    def _build_schedule_grid_box(self, parent):
        """Vytvoří interaktivní klikací mřížku dostupnosti lékaře (Den x Směna)."""
        frame = ttk.LabelFrame(
            parent,
            text="Dostupnost a preference směn (kliknutím přepínáte blok)",
            padding=6,
        )
        frame.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        quick_row = ttk.Frame(frame)
        quick_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(
            quick_row, text="Vše dostupné", command=self._quick_all_available
        ).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(
            quick_row, text="Jen denní", command=self._quick_only_day
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(
            quick_row, text="Jen noční", command=self._quick_only_night
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(
            quick_row, text="Bez víkendů", command=self._quick_no_weekends
        ).pack(side=tk.LEFT, padx=3)

        vac_row = ttk.Frame(frame)
        vac_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(vac_row, text="Dovolená od dne:").pack(side=tk.LEFT)
        self.vac_from_spin = ttk.Spinbox(
            vac_row, from_=1, to=90, textvariable=self.vacation_from_var, width=4
        )
        self.vac_from_spin.pack(side=tk.LEFT, padx=(4, 6))
        ttk.Label(vac_row, text="do dne:").pack(side=tk.LEFT)
        self.vac_to_spin = ttk.Spinbox(
            vac_row, from_=1, to=90, textvariable=self.vacation_to_var, width=4
        )
        self.vac_to_spin.pack(side=tk.LEFT, padx=(4, 6))
        ttk.Button(
            vac_row, text="Dovolená od-do", command=self._quick_vacation_range
        ).pack(side=tk.LEFT)

        legend_row = ttk.Frame(vac_row)
        legend_row.pack(side=tk.RIGHT)
        for state in (STATE_AVAILABLE, STATE_UNAVAILABLE, STATE_PREFERRED):
            style = SLOT_STYLES[state]
            lbl = tk.Label(
                legend_row,
                text=" " + style["text"] + " ",
                bg=style["bg"],
                fg=style["fg"],
                relief=tk.SOLID,
                bd=1,
            )
            lbl.pack(side=tk.LEFT, padx=2)

        canvas_wrap = ttk.Frame(frame)
        canvas_wrap.pack(fill=tk.BOTH, expand=True)

        self.grid_canvas = tk.Canvas(canvas_wrap, highlightthickness=0)
        grid_scroll = ttk.Scrollbar(
            canvas_wrap, orient=tk.VERTICAL, command=self.grid_canvas.yview
        )
        self.grid_inner = ttk.Frame(self.grid_canvas)

        self.grid_inner.bind(
            "<Configure>",
            lambda event: self.grid_canvas.configure(
                scrollregion=self.grid_canvas.bbox("all")
            ),
        )
        self.grid_window_id = self.grid_canvas.create_window(
            (0, 0), window=self.grid_inner, anchor="nw"
        )
        self.grid_canvas.bind(
            "<Configure>",
            lambda event: self.grid_canvas.itemconfigure(
                self.grid_window_id, width=event.width
            ),
        )
        self.grid_canvas.configure(yscrollcommand=grid_scroll.set)

        self.grid_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        grid_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._bind_mousewheel(self.grid_canvas)

    def _bind_mousewheel(self, canvas):
        """Umožní plynulé posouvání kolečkem myši na Windows i Linuxu."""
        def _on_wheel(event):
            if event.num == 4:
                canvas.yview_scroll(-1, "units")
            elif event.num == 5:
                canvas.yview_scroll(1, "units")
            elif event.delta != 0:
                direction = -1 if event.delta > 0 else 1
                canvas.yview_scroll(direction, "units")

        def _bind_all(_event):
            canvas.bind_all("<MouseWheel>", _on_wheel)
            canvas.bind_all("<Button-4>", _on_wheel)
            canvas.bind_all("<Button-5>", _on_wheel)

        def _unbind_all(_event):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind_all)
        canvas.bind("<Leave>", _unbind_all)

    def _refresh_scenarios_dropdown(self):
        """Naplní rozbalovací seznam dostupných ukázkových scénářů."""
        scenarios = self.controller.list_scenario_files()
        self.scenario_map = {}
        labels = []
        for label, path in scenarios:
            self.scenario_map[label] = path
            labels.append(label)
        self.scenario_combo["values"] = labels
        if labels and not self.scenario_var.get():
            self.scenario_var.set(labels[0])

    def _refresh_saved_doctors_dropdown(self):
        """Aktualizuje seznam jmen lékařů uložených v dlouhodobé paměti."""
        try:
            names = self.controller.list_saved_doctor_names()
        except Exception:
            names = []
        self.saved_doctor_combo["values"] = names
        if names and self.saved_doctor_var.get() not in names:
            self.saved_doctor_var.set(names[0])
        elif not names:
            self.saved_doctor_var.set("")

    def _on_scenario_selected(self, _event=None):
        """Automaticky načte scénář po výběru z rozbalovacího seznamu."""
        self._load_selected_scenario()

    def _load_selected_scenario(self):
        """Načte vybraný scénář do uživatelského rozhraní."""
        label = self.scenario_var.get()
        path = self.scenario_map.get(label)
        if not path:
            return
        try:
            config = self.controller.load_config_file(path)
            self.load_config_into_ui(config)
            if self.on_config_loaded is not None:
                self.on_config_loaded(config)
            self._set_status("Načten scénář: " + label)
        except Exception as err:
            messagebox.showerror("Chyba načtení scénáře", str(err))

    def _browse_load_json(self):
        """Otevře dialog pro načtení libovolného konfiguračního JSON souboru."""
        file_path = filedialog.askopenfilename(
            title="Načíst konfiguraci nemocnice (JSON)",
            filetypes=[("JSON soubory", "*.json"), ("Všechny soubory", "*.*")],
        )
        if not file_path:
            return
        try:
            config = self.controller.load_config_file(file_path)
            self.load_config_into_ui(config)
            if self.on_config_loaded is not None:
                self.on_config_loaded(config)
            self._set_status("Načtena konfigurace: " + file_path)
        except Exception as err:
            messagebox.showerror("Chyba načtení JSON", str(err))

    def _browse_save_json(self):
        """Otevře dialog pro uložení aktuální konfigurace do JSON souboru."""
        try:
            config = self.get_config()
        except ValueError as err:
            messagebox.showerror("Neplatné hodnoty v zadání", str(err))
            return

        file_path = filedialog.asksaveasfilename(
            title="Uložit konfiguraci nemocnice (JSON)",
            defaultextension=".json",
            filetypes=[("JSON soubory", "*.json"), ("Všechny soubory", "*.*")],
        )
        if not file_path:
            return
        try:
            self.controller.save_config_file(file_path, config)
            self._set_status("Konfigurace uložena do: " + file_path)
            messagebox.showinfo("Uloženo", "Konfigurace byla úspěšně uložena.")
        except Exception as err:
            messagebox.showerror("Chyba uložení JSON", str(err))

    def _validate_and_show(self):
        """Ověří aktuální konfiguraci a zobrazí výsledek předběžné kontroly."""
        try:
            config = self.get_config()
        except ValueError as err:
            messagebox.showerror("Neplatné hodnoty v zadání", str(err))
            return

        warnings = self.controller.validate_config(config)
        if warnings:
            text = "Byly nalezeny následující problémy nebo varování:\n\n- " + "\n- ".join(warnings)
            messagebox.showwarning("Předběžná kontrola", text)
        else:
            messagebox.showinfo(
                "Předběžná kontrola",
                "Zadání je konzistentní a nebyly zjištěny žádné zjevné konflikty.",
            )

    def load_config_into_ui(self, config):
        """Promítne předaný objekt HospitalConfig do všech prvků na kartě."""
        # Klonujeme přes dict, aby UI nepracovalo se sdílenou instancí běžícího enginu.
        cloned = HospitalConfig.from_dict(config.to_dict())

        self.hospital_name_var.set(cloned.hospital_name)
        self.days_count_var.set(str(cloned.days_count))
        start_idx = cloned.start_weekday if 0 <= cloned.start_weekday <= 6 else 0
        self.start_weekday_var.set(WEEKDAY_NAMES[start_idx])
        self.weekday_day_var.set(str(cloned.weekday_day_doctors))
        self.weekend_day_var.set(str(cloned.weekend_day_doctors))
        self.weekday_night_var.set(str(cloned.weekday_night_doctors))
        self.weekend_night_var.set(str(cloned.weekend_night_doctors))
        self.max_one_shift_var.set(bool(cloned.max_one_shift_per_day))
        self.forbid_day_after_night_var.set(bool(cloned.forbid_day_after_night))

        self.daily_demand_overrides = dict(cloned.daily_demand_overrides)
        self.qualification_requirements = list(cloned.qualification_requirements)
        self.pair_rules = list(cloned.pair_rules)
        self.doctors = list(cloned.doctors)
        for doctor in self.doctors:
            doctor.ensure_days(cloned.days_count)

        self.selected_doctor_index = None
        self._update_day_spinbox_bounds(cloned.days_count)
        self._refresh_overrides_tree()
        self._refresh_qual_tree()
        self._refresh_pair_tree()
        self._refresh_doctors_list(select_index=0 if self.doctors else None)

    def get_config(self):
        """Sestaví a vrátí aktuální HospitalConfig z polí formuláře."""
        # Nejdříve uložíme případné neuložené změny aktuálně vybraného lékaře.
        self._apply_editor_to_selected_doctor(strict=True)

        hospital_name = self.hospital_name_var.get().strip() or "Nemocniční oddělení"
        days_count = self._parse_int(self.days_count_var.get(), "Počet dnů", minimum=1, maximum=90)
        start_weekday = self._get_start_weekday_index()

        weekday_day = self._parse_int(self.weekday_day_var.get(), "Denní směna (Po–Pá)", minimum=0)
        weekend_day = self._parse_int(self.weekend_day_var.get(), "Denní směna (So–Ne)", minimum=0)
        weekday_night = self._parse_int(self.weekday_night_var.get(), "Noční směna (Po–Pá)", minimum=0)
        weekend_night = self._parse_int(self.weekend_night_var.get(), "Noční směna (So–Ne)", minimum=0)

        for doctor in self.doctors:
            doctor.ensure_days(days_count)

        # Zachováme parametry výpočtu (worker_count, search_mode...) nastavené na 2. kartě.
        prev = self.controller.get_config()
        config = HospitalConfig(
            hospital_name=hospital_name,
            days_count=days_count,
            start_weekday=start_weekday,
            weekday_day_doctors=weekday_day,
            weekend_day_doctors=weekend_day,
            weekday_night_doctors=weekday_night,
            weekend_night_doctors=weekend_night,
            daily_demand_overrides=dict(self.daily_demand_overrides),
            max_one_shift_per_day=bool(self.max_one_shift_var.get()),
            forbid_day_after_night=bool(self.forbid_day_after_night_var.get()),
            doctors=list(self.doctors),
            qualification_requirements=list(self.qualification_requirements),
            pair_rules=list(self.pair_rules),
            worker_count=prev.worker_count,
            search_mode=prev.search_mode,
            solution_limit=prev.solution_limit,
            timeout_seconds=prev.timeout_seconds,
        )
        self.controller.auto_remember_profiles = bool(self.auto_remember_var.get())
        self.controller.set_config(config)
        return HospitalConfig.from_dict(config.to_dict())

    def _get_start_weekday_index(self):
        """ převede textový název počátečního dne na index 0..6."""
        label = self.start_weekday_var.get()
        if label in WEEKDAY_NAMES:
            return WEEKDAY_NAMES.index(label)
        return 0

    def _get_current_days_count_safe(self):
        """Vrátí platný počet dnů pro překreslení mřížky bez pádu při rozpracovaném vstupu."""
        try:
            return self._parse_int(self.days_count_var.get(), "Počet dnů", minimum=1, maximum=90)
        except ValueError:
            return 7

    def _apply_days_or_weekday_change(self):
        """Aktualizuje délku rozvrhů všech lékařů a překreslí mřížku."""
        days_count = self._get_current_days_count_safe()
        self.days_count_var.set(str(days_count))
        for doctor in self.doctors:
            doctor.ensure_days(days_count)
        self._update_day_spinbox_bounds(days_count)
        self._refresh_overrides_tree()
        self._rebuild_schedule_grid()

    def _update_day_spinbox_bounds(self, days_count):
        """Přizpůsobí horní mez výběru dne pro výjimky a dovolenou."""
        self.override_day_spin.configure(to=days_count)
        self.vac_from_spin.configure(to=days_count)
        self.vac_to_spin.configure(to=days_count)
        try:
            if int(self.vacation_to_var.get()) > days_count:
                self.vacation_to_var.set(str(days_count))
        except ValueError:
            self.vacation_to_var.set("1")

    def _refresh_overrides_tree(self):
        """Obnoví tabulku výjimek obsazení pro jednotlivé dny."""
        for item in self.overrides_tree.get_children():
            self.overrides_tree.delete(item)

        start_wd = self._get_start_weekday_index()
        sorted_keys = sorted(self.daily_demand_overrides.keys(), key=lambda k: int(k))
        for day_key in sorted_keys:
            day_idx = int(day_key)
            wd_name = WEEKDAY_SHORT[(start_wd + day_idx) % 7]
            day_label = "Den " + str(day_idx + 1) + " (" + wd_name + ")"
            entry = self.daily_demand_overrides[day_key]
            for shift_key, shift_label in ((SHIFT_DAY, "Denní"), (SHIFT_NIGHT, "Noční")):
                if shift_key in entry:
                    iid = day_key + ":" + shift_key
                    self.overrides_tree.insert(
                        "",
                        tk.END,
                        iid=iid,
                        values=(day_label, shift_label, entry[shift_key]),
                    )

    def _add_override(self):
        """Přidá nebo upraví výjimku počtu lékařů pro konkrétní den a směnu."""
        days_count = self._get_current_days_count_safe()
        try:
            day_num = self._parse_int(self.override_day_var.get(), "Den", minimum=1, maximum=days_count)
            count = self._parse_int(self.override_count_var.get(), "Počet lékařů", minimum=0)
        except ValueError as err:
            messagebox.showerror("Neplatná výjimka", str(err))
            return

        day_key = str(day_num - 1)
        shift_key = SHIFT_DAY if self.override_shift_var.get() == "Denní" else SHIFT_NIGHT
        if day_key not in self.daily_demand_overrides:
            self.daily_demand_overrides[day_key] = {}
        self.daily_demand_overrides[day_key][shift_key] = count
        self._refresh_overrides_tree()

    def _remove_override(self):
        """Odebere vybranou výjimku ze seznamu."""
        selected = self.overrides_tree.selection()
        if not selected:
            return
        for iid in selected:
            if ":" in iid:
                day_key, shift_key = iid.split(":", 1)
                if day_key in self.daily_demand_overrides:
                    self.daily_demand_overrides[day_key].pop(shift_key, None)
                    if not self.daily_demand_overrides[day_key]:
                        del self.daily_demand_overrides[day_key]
        self._refresh_overrides_tree()

    def _refresh_qual_tree(self):
        """Obnoví tabulku požadavků na atestace."""
        for item in self.qual_tree.get_children():
            self.qual_tree.delete(item)
        for idx, req in enumerate(self.qualification_requirements):
            scope_label = SHIFT_SCOPE_TO_LABEL.get(req.shift_scope, req.shift_scope)
            self.qual_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(req.qualification, req.min_count, scope_label),
            )

    def _add_qual_req(self):
        """Přidá nový kvalifikační požadavek do tabulky."""
        qual = self.qual_name_var.get().strip()
        if not qual:
            messagebox.showerror("Chybí atestace", "Zadejte název požadované atestace.")
            return
        try:
            min_count = self._parse_int(self.qual_min_var.get(), "Min. počet", minimum=1)
        except ValueError as err:
            messagebox.showerror("Neplatný počet", str(err))
            return

        scope = LABEL_TO_SHIFT_SCOPE.get(self.qual_scope_var.get(), "ALL")
        self.qualification_requirements.append(
            QualificationRequirement(qualification=qual, min_count=min_count, shift_scope=scope)
        )
        self.qual_name_var.set("")
        self._refresh_qual_tree()

    def _remove_qual_req(self):
        """Odebere vybraný požadavek na atestaci."""
        selected = self.qual_tree.selection()
        if not selected:
            return
        indices = sorted([int(item) for item in selected], reverse=True)
        for idx in indices:
            if 0 <= idx < len(self.qualification_requirements):
                del self.qualification_requirements[idx]
        self._refresh_qual_tree()

    def _refresh_pair_tree(self):
        """Obnoví tabulku párových pravidel mezi lékaři."""
        for item in self.pair_tree.get_children():
            self.pair_tree.delete(item)
        for idx, rule in enumerate(self.pair_rules):
            type_label = RULE_TYPE_TO_LABEL.get(rule.rule_type, rule.rule_type)
            scope_label = DAY_SCOPE_TO_LABEL.get(rule.day_scope, rule.day_scope)
            targets_text = ", ".join(rule.target_doctors)
            self.pair_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(type_label, rule.doctor_a, targets_text, scope_label),
            )

    def _add_pair_rule(self):
        """Přidá nové párové pravidlo mezi lékaři."""
        doc_a = self.pair_doctor_a_var.get().strip()
        raw_targets = self.pair_targets_var.get().strip()
        targets = [part.strip() for part in raw_targets.split(",") if part.strip()]

        if not doc_a or not targets:
            messagebox.showerror(
                "Neúplné pravidlo",
                "Vyberte lékaře A a zadejte alespoň jednoho cílového lékaře.",
            )
            return

        rule_type = LABEL_TO_RULE_TYPE.get(self.pair_type_var.get(), "NEVER_TOGETHER")
        day_scope = LABEL_TO_DAY_SCOPE.get(self.pair_scope_var.get(), "ALWAYS")
        self.pair_rules.append(
            PairRule(
                rule_type=rule_type,
                doctor_a=doc_a,
                target_doctors=targets,
                day_scope=day_scope,
            )
        )
        self.pair_targets_var.set("")
        self._refresh_pair_tree()

    def _remove_pair_rule(self):
        """Odebere vybrané párové pravidlo."""
        selected = self.pair_tree.selection()
        if not selected:
            return
        indices = sorted([int(item) for item in selected], reverse=True)
        for idx in indices:
            if 0 <= idx < len(self.pair_rules):
                del self.pair_rules[idx]
        self._refresh_pair_tree()

    def _refresh_doctors_list(self, select_index=None):
        """Obnoví seznam lékařů v listboxu a v nabídce pravidel."""
        self.doctors_listbox.delete(0, tk.END)
        names = []
        for doctor in self.doctors:
            names.append(doctor.name)
            quals_suffix = " [" + ", ".join(doctor.qualifications) + "]" if doctor.qualifications else ""
            self.doctors_listbox.insert(tk.END, doctor.name + quals_suffix)

        self.pair_doc_a_combo["values"] = names
        if names and self.pair_doctor_a_var.get() not in names:
            self.pair_doctor_a_var.set(names[0])

        if select_index is not None and 0 <= select_index < len(self.doctors):
            self.doctors_listbox.selection_clear(0, tk.END)
            self.doctors_listbox.selection_set(select_index)
            self.doctors_listbox.see(select_index)
            self.selected_doctor_index = select_index
            self._populate_doctor_editor(self.doctors[select_index])
        else:
            self.selected_doctor_index = None
            self._clear_doctor_editor()
        self._rebuild_schedule_grid()

    def _on_doctor_selected(self, _event=None):
        """Uloží rozpracované změny předchozího lékaře a zobrazí nově vybraného."""
        selection = self.doctors_listbox.curselection()
        if not selection:
            return
        new_index = int(selection[0])
        if self.selected_doctor_index is not None and self.selected_doctor_index != new_index:
            self._apply_editor_to_selected_doctor(strict=False)
            self._update_listbox_label(self.selected_doctor_index)

        self.selected_doctor_index = new_index
        self._populate_doctor_editor(self.doctors[new_index])
        self._rebuild_schedule_grid()

    def _update_listbox_label(self, idx):
        """Aktualizuje text položky v seznamu lékařů bez ztráty výběru."""
        if idx is None or not (0 <= idx < len(self.doctors)):
            return
        doctor = self.doctors[idx]
        quals_suffix = " [" + ", ".join(doctor.qualifications) + "]" if doctor.qualifications else ""
        was_selected = idx in self.doctors_listbox.curselection()
        self.doctors_listbox.delete(idx)
        self.doctors_listbox.insert(idx, doctor.name + quals_suffix)
        if was_selected:
            self.doctors_listbox.selection_set(idx)

    def _populate_doctor_editor(self, doctor):
        """Vyplní formulářová pole údaji vybraného lékaře."""
        self.doc_name_var.set(doctor.name)
        self.doc_quals_var.set(", ".join(doctor.qualifications))
        self.doc_min_total_var.set(str(doctor.min_shifts_total))
        self.doc_max_total_var.set("" if doctor.max_shifts_total is None else str(doctor.max_shifts_total))
        self.doc_min_week_var.set(str(doctor.min_shifts_per_week))
        self.doc_max_week_var.set("" if doctor.max_shifts_per_week is None else str(doctor.max_shifts_per_week))
        self.doc_min_day_week_var.set(str(doctor.min_day_shifts_per_week))
        self.doc_min_night_week_var.set(str(doctor.min_night_shifts_per_week))
        self.doc_max_consec_days_var.set(
            "" if doctor.max_consecutive_days is None else str(doctor.max_consecutive_days)
        )
        self.doc_max_consec_nights_var.set(
            "" if doctor.max_consecutive_nights is None else str(doctor.max_consecutive_nights)
        )

    def _clear_doctor_editor(self):
        """Vyčistí pole editoru lékaře, pokud není žádný vybrán."""
        self.doc_name_var.set("")
        self.doc_quals_var.set("")
        self.doc_min_total_var.set("0")
        self.doc_max_total_var.set("")
        self.doc_min_week_var.set("0")
        self.doc_max_week_var.set("")
        self.doc_min_day_week_var.set("0")
        self.doc_min_night_week_var.set("0")
        self.doc_max_consec_days_var.set("")
        self.doc_max_consec_nights_var.set("")

    def _apply_editor_to_selected_doctor(self, strict=True):
        """Zapíše hodnoty z editoru do aktuálně vybraného objektu Doctor."""
        idx = self.selected_doctor_index
        if idx is None or not (0 <= idx < len(self.doctors)):
            return True

        doctor = self.doctors[idx]
        name = self.doc_name_var.get().strip()
        if not name:
            if strict:
                raise ValueError("Jméno lékaře nesmí být prázdné.")
            return False

        try:
            min_total = self._parse_int(self.doc_min_total_var.get(), "Min celkem", minimum=0)
            max_total = self._parse_optional_int(self.doc_max_total_var.get(), "Max celkem", minimum=0)
            min_week = self._parse_int(self.doc_min_week_var.get(), "Min / týden", minimum=0)
            max_week = self._parse_optional_int(self.doc_max_week_var.get(), "Max / týden", minimum=0)
            min_day_w = self._parse_int(self.doc_min_day_week_var.get(), "Min denní / týden", minimum=0)
            min_night_w = self._parse_int(self.doc_min_night_week_var.get(), "Min noční / týden", minimum=0)
            max_cd = self._parse_optional_int(self.doc_max_consec_days_var.get(), "Max po sobě denních", minimum=1)
            max_cn = self._parse_optional_int(self.doc_max_consec_nights_var.get(), "Max po sobě nočních", minimum=1)
        except ValueError:
            if strict:
                raise
            return False

        quals = [q.strip() for q in self.doc_quals_var.get().split(",") if q.strip()]
        doctor.name = name
        doctor.qualifications = quals
        doctor.min_shifts_total = min_total
        doctor.max_shifts_total = max_total
        doctor.min_shifts_per_week = min_week
        doctor.max_shifts_per_week = max_week
        doctor.min_day_shifts_per_week = min_day_w
        doctor.min_night_shifts_per_week = min_night_w
        doctor.max_consecutive_days = max_cd
        doctor.max_consecutive_nights = max_cn
        return True

    def _save_selected_doctor_clicked(self):
        """Uloží údaje vybraného lékaře a aktualizuje jeho zobrazení v seznamu."""
        if self.selected_doctor_index is None:
            return
        try:
            self._apply_editor_to_selected_doctor(strict=True)
        except ValueError as err:
            messagebox.showerror("Neplatné údaje lékaře", str(err))
            return
        self._refresh_doctors_list(select_index=self.selected_doctor_index)
        self._set_status("Údaje lékaře byly aktualizovány.")

    def _add_doctor(self):
        """Přidá nového lékaře s výchozí plnou dostupností."""
        self._apply_editor_to_selected_doctor(strict=False)
        existing_names = {d.name for d in self.doctors}
        counter = len(self.doctors) + 1
        candidate = "Lékař " + str(counter)
        while candidate in existing_names:
            counter += 1
            candidate = "Lékař " + str(counter)

        days_count = self._get_current_days_count_safe()
        new_doc = Doctor(name=candidate)
        new_doc.ensure_days(days_count)
        self.doctors.append(new_doc)
        self._refresh_doctors_list(select_index=len(self.doctors) - 1)

    def _remove_doctor(self):
        """Odebere aktuálně vybraného lékaře ze seznamu."""
        if self.selected_doctor_index is None:
            return
        idx = self.selected_doctor_index
        if 0 <= idx < len(self.doctors):
            del self.doctors[idx]
        next_idx = None
        if self.doctors:
            next_idx = min(idx, len(self.doctors) - 1)
        self._refresh_doctors_list(select_index=next_idx)

    def _load_doctor_from_memory(self):
        """Načte uloženého lékaře z dlouhodobé paměti a předvyplní jeho rozvrh pro aktuální období."""
        name = self.saved_doctor_var.get().strip()
        if not name:
            messagebox.showinfo("Paměť profilů", "V paměti zatím není vybrán žádný uložený lékař.")
            return

        days_count = self._get_current_days_count_safe()
        start_weekday = self._get_start_weekday_index()
        loaded = self.controller.load_doctor_for_period(name, days_count, start_weekday)
        if loaded is None:
            messagebox.showwarning("Paměť profilů", "Profil lékaře nebyl v paměti nalezen.")
            return

        self._apply_editor_to_selected_doctor(strict=False)
        target_index = None
        for idx, existing in enumerate(self.doctors):
            if existing.name.strip().lower() == loaded.name.strip().lower():
                target_index = idx
                break

        if target_index is not None:
            self.doctors[target_index] = loaded
            action_text = "byl aktualizován z paměti"
        else:
            self.doctors.append(loaded)
            target_index = len(self.doctors) - 1
            action_text = "byl přidán a předvyplněn z paměti"

        self._refresh_doctors_list(select_index=target_index)
        self._set_status("Lékař " + loaded.name + " " + action_text + ".")

    def _save_all_doctors_to_memory(self):
        """Uloží profily a rozvrhy všech lékařů do trvalého souboru paměti."""
        try:
            config = self.get_config()
            self.controller.save_all_profiles(config)
            self._refresh_saved_doctors_dropdown()
            self._set_status("Profily lékařů byly uloženy do dlouhodobé paměti.")
            messagebox.showinfo(
                "Paměť profilů",
                "Profily a týdenní vzory všech lékařů byly uloženy do paměti.",
            )
        except Exception as err:
            messagebox.showerror("Chyba uložení paměti", str(err))

    def _delete_doctor_from_memory(self):
        """Smaže vybraný profil lékaře z dlouhodobé paměti."""
        name = self.saved_doctor_var.get().strip()
        if not name:
            return
        if self.controller.delete_doctor_profile(name):
            self._refresh_saved_doctors_dropdown()
            self._set_status("Profil '" + name + "' byl odstraněn z paměti.")

    def _on_auto_remember_toggled(self):
        """Uloží stav přepínače automatického zapamatování profilů."""
        self.controller.auto_remember_profiles = bool(self.auto_remember_var.get())

    def _rebuild_schedule_grid(self):
        """Vykreslí klikací mřížku dnů a směn pro aktuálně vybraného lékaře."""
        for child in self.grid_inner.winfo_children():
            child.destroy()
        self.grid_buttons = {}

        if self.selected_doctor_index is None or not (0 <= self.selected_doctor_index < len(self.doctors)):
            ttk.Label(
                self.grid_inner,
                text="Vyberte nebo přidejte lékaře pro úpravu jeho dostupnosti.",
            ).pack(pady=16)
            return

        doctor = self.doctors[self.selected_doctor_index]
        days_count = self._get_current_days_count_safe()
        doctor.ensure_days(days_count)
        start_wd = self._get_start_weekday_index()

        self.grid_inner.columnconfigure(0, weight=1)
        self.grid_inner.columnconfigure(1, weight=1)
        self.grid_inner.columnconfigure(2, weight=1)

        ttk.Label(self.grid_inner, text="Den", font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=4, pady=(0, 4)
        )
        ttk.Label(self.grid_inner, text="Denní směna", font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=1, sticky="ew", padx=4, pady=(0, 4)
        )
        ttk.Label(self.grid_inner, text="Noční směna", font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=2, sticky="ew", padx=4, pady=(0, 4)
        )

        for day_idx in range(days_count):
            weekday = (start_wd + day_idx) % 7
            day_text = "Den " + str(day_idx + 1) + " (" + WEEKDAY_SHORT[weekday] + ")"
            is_weekend = weekday >= 5
            lbl_fg = "#7b1fa2" if is_weekend else "#222222"

            day_lbl = tk.Label(self.grid_inner, text=day_text, fg=lbl_fg, anchor="w")
            day_lbl.grid(row=day_idx + 1, column=0, sticky="w", padx=4, pady=2)

            for col_idx, shift_type in ((1, SHIFT_DAY), (2, SHIFT_NIGHT)):
                state = doctor.get_slot_state(day_idx, shift_type)
                style = SLOT_STYLES.get(state, SLOT_STYLES[STATE_AVAILABLE])
                btn = tk.Button(
                    self.grid_inner,
                    text=style["text"],
                    bg=style["bg"],
                    fg=style["fg"],
                    activebackground=style["activebackground"],
                    relief=tk.GROOVE,
                    bd=1,
                    command=lambda d=day_idx, s=shift_type: self._toggle_grid_slot(d, s),
                )
                btn.grid(row=day_idx + 1, column=col_idx, sticky="ew", padx=4, pady=2)
                self.grid_buttons[(day_idx, shift_type)] = btn

    def _toggle_grid_slot(self, day_index, shift_type):
        """Přepne stav jednoho bloku směny (Dostupný -> Nedostupný -> Preferuje)."""
        if self.selected_doctor_index is None:
            return
        doctor = self.doctors[self.selected_doctor_index]
        current_state = doctor.get_slot_state(day_index, shift_type)
        next_state = SLOT_CYCLE.get(current_state, STATE_AVAILABLE)
        doctor.set_slot_state(day_index, shift_type, next_state)

        btn = self.grid_buttons.get((day_index, shift_type))
        if btn is not None:
            style = SLOT_STYLES[next_state]
            btn.configure(
                text=style["text"],
                bg=style["bg"],
                fg=style["fg"],
                activebackground=style["activebackground"],
            )

    def _quick_all_available(self):
        """Nastaví všechny směny vybraného lékaře jako dostupné."""
        if self.selected_doctor_index is None:
            return
        doctor = self.doctors[self.selected_doctor_index]
        days_count = self._get_current_days_count_safe()
        for d in range(days_count):
            doctor.set_slot_state(d, SHIFT_DAY, STATE_AVAILABLE)
            doctor.set_slot_state(d, SHIFT_NIGHT, STATE_AVAILABLE)
        self._rebuild_schedule_grid()

    def _quick_only_day(self):
        """Nastaví pouze denní směny jako dostupné a noční jako nedostupné."""
        if self.selected_doctor_index is None:
            return
        doctor = self.doctors[self.selected_doctor_index]
        days_count = self._get_current_days_count_safe()
        for d in range(days_count):
            doctor.set_slot_state(d, SHIFT_DAY, STATE_AVAILABLE)
            doctor.set_slot_state(d, SHIFT_NIGHT, STATE_UNAVAILABLE)
        self._rebuild_schedule_grid()

    def _quick_only_night(self):
        """Nastaví pouze noční směny jako dostupné a denní jako nedostupné."""
        if self.selected_doctor_index is None:
            return
        doctor = self.doctors[self.selected_doctor_index]
        days_count = self._get_current_days_count_safe()
        for d in range(days_count):
            doctor.set_slot_state(d, SHIFT_DAY, STATE_UNAVAILABLE)
            doctor.set_slot_state(d, SHIFT_NIGHT, STATE_AVAILABLE)
        self._rebuild_schedule_grid()

    def _quick_no_weekends(self):
        """Označí víkendové dny (So, Ne) vybraného lékaře jako nedostupné."""
        if self.selected_doctor_index is None:
            return
        doctor = self.doctors[self.selected_doctor_index]
        days_count = self._get_current_days_count_safe()
        start_wd = self._get_start_weekday_index()
        for d in range(days_count):
            if (start_wd + d) % 7 >= 5:
                doctor.set_slot_state(d, SHIFT_DAY, STATE_UNAVAILABLE)
                doctor.set_slot_state(d, SHIFT_NIGHT, STATE_UNAVAILABLE)
        self._rebuild_schedule_grid()

    def _quick_vacation_range(self):
        """Nastaví nedostupnost na oba typy směn v rozsahu zvolených dnů."""
        if self.selected_doctor_index is None:
            return
        days_count = self._get_current_days_count_safe()
        try:
            start_day = self._parse_int(self.vacation_from_var.get(), "Od dne", minimum=1, maximum=days_count)
            end_day = self._parse_int(self.vacation_to_var.get(), "Do dne", minimum=1, maximum=days_count)
        except ValueError as err:
            messagebox.showerror("Neplatný rozsah dovolené", str(err))
            return

        if start_day > end_day:
            messagebox.showerror("Neplatný rozsah dovolené", "Počáteční den nesmí být větší než koncový.")
            return

        doctor = self.doctors[self.selected_doctor_index]
        for d in range(start_day - 1, end_day):
            doctor.set_slot_state(d, SHIFT_DAY, STATE_UNAVAILABLE)
            doctor.set_slot_state(d, SHIFT_NIGHT, STATE_UNAVAILABLE)
        self._rebuild_schedule_grid()

    def _parse_int(self, raw_value, field_name, minimum=0, maximum=None):
        """Převede text na celé číslo a ověří jeho meze."""
        text = str(raw_value).strip()
        try:
            value = int(text)
        except ValueError:
            raise ValueError("Pole '" + field_name + "' musí být celé číslo.")
        if value < minimum:
            raise ValueError("Pole '" + field_name + "' nesmí být menší než " + str(minimum) + ".")
        if maximum is not None and value > maximum:
            raise ValueError("Pole '" + field_name + "' nesmí být větší než " + str(maximum) + ".")
        return value

    def _parse_optional_int(self, raw_value, field_name, minimum=0):
        """Převede volitelné pole na celé číslo nebo None při prázdné hodnotě."""
        text = str(raw_value).strip()
        if not text or text == "-":
            return None
        return self._parse_int(text, field_name, minimum=minimum)

    def _set_status(self, text):
        """Předá informační zprávu do stavového řádku hlavního okna."""
        if self.on_status_message is not None:
            self.on_status_message(text)
