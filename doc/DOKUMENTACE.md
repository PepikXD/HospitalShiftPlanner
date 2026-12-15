# Dokumentace projektu: Plánování směn v malé nemocnici

---

## 1. Základní identifikační údaje projektu

| Položka | Údaj |
| :--- | :--- |
| **Název projektu** | Plánování směn v malé nemocnici (`HospitalShiftPlanner`) |
| **Typ práce** | **Školní projekt** — předmět **Programové vybavení (PV)** |
| **Škola** | Střední průmyslová škola elektrotechnická, Praha 2, Ječná 30 |
| **Autor** | Štěpán Oberstein |
| **Kontakt** | `oberstein@spsejecna.cz` |
| **Datum vypracování** | 15. 12. 2026 |
| **Verze aplikace** | `v1.0.0` |
| **Použitá technologie** | Python 3.12+ (100% standardní knihovna, GUI `tkinter` / `tkinter.ttk`) |
| **Licence** | MIT Licence |

> **Prohlášení:** Tento projekt vznikl jako **školní projekt** v rámci předmětu Programové vybavení (PV) na Střední průmyslové škole elektrotechnické v Praze 2, Ječná 30.

---

## 2. Účel, cíl a přínos aplikace

Sestavování rozpisu 12hodinových denních a nočních služeb lékařů na nemocničním oddělení je kombinatoricky náročná úloha se souběhem tvrdých provozních pravidel (personální obsazení, atestace, návaznost nočních a denních směn, týdenní i celkové limity, mezilidské vztahy na směně) a individuální dostupnosti či preferencí lékařů. Ruční sestavování tabulek je časově náročné a náchylné k přehlédnutí kolizí.

Cílem aplikace **Plánování směn v malé nemocnici** je poskytnout spolehlivý, plně přenositelný desktopový i konzolový nástroj, který:

1. **Odděluje doménovou a paralelní výpočetní logiku od uživatelského rozhraní**, aby bylo možné jádro spouštět jak z grafického okna (`Tkinter`), tak v dávkovém bezhlavém režimu (`--headless`) a snadno jej testovat.
2. **Využívá paralelní výpočet ve více procesech (`multiprocessing`, kontext `spawn`)**, takže rozděluje stavový prostor na disjunktní podúlohy (prefixy) a umožňuje uživateli výpočet v reálném čase pozastavit, obnovit, restartovat s upraveným zadáním nebo okamžitě bezpečně ukončit.
3. **Včas odhaluje nesplnitelná zadání** pomocí předběžné kontroly konfigurace ještě před spuštěním prohledávání.
4. **Přináší vlastní rozšiřující funkcionalitu — dlouhodobou paměť profilů a rozvrhů lékařů (`DoctorProfileStore`)** v kombinaci s interaktivní klikací mřížkou `Den × Směna`. Opakující se týdenní omezení, atestace a preference lékařů se ukládají do souboru `data/doctor_profiles.json` a automaticky mapují na nová plánovací období (týdenní i vícedenní/měsíční).
5. **Zajišťuje dohledatelnost a diagnostiku poruch** pomocí odolného JSONL deníku událostí (`ActivityLogger`) se zápisem `os.fsync()` a vestavěným analyzátorem nedokončených úloh po případném pádu systému.

---

## 3. Specifikace požadavků uživatele a zadavatele

### 3.1 Funkční a byznys požadavky (BR / FR)

| ID | Kategorie | Popis požadavku | Realizace v projektu |
| :--- | :--- | :--- | :--- |
| **BR-01** | Správa zadání | Definice délky období (`days_count`), počátečního dne (`start_weekday`), požadavků na počet lékařů ve všední dny a o víkendech i výjimek pro konkrétní dny. | `HospitalConfig`, `SetupView` |
| **BR-02** | Pravidla směn | Podpora pravidel max. 1 směna denně, zákaz denní směny po noční, maximální počet po sobě jdoucích pracovních dnů a nočních směn, týdenní a celková minima/maxima. | `Doctor`, `RuleValidator` |
| **BR-03** | Atestace a vztahy | Kontrola minimálního počtu lékařů s danou atestací na směně (`ALL`, `DAY`, `NIGHT`) a párových pravidel (`NEVER_TOGETHER`, `TOGETHER_WITH_ANY`) s platností (`ALWAYS`, `WEEKDAYS`, `WEEKENDS`). | `QualificationRequirement`, `PairRule`, `RuleValidator` |
| **FR-01** | Předběžná validace | Ještě před zahájením prohledávání aplikace ověří konzistenci limitů, personální pokrytí směn a atestací a zobrazí srozumitelná česká varování (včetně etického doporučení při riziku > 7 dnů bez volna). | `RuleValidator.validate_configuration()` |
| **FR-02** | Paralelní řešení a režimy | Generování rozpisů paralelně ve volitelném počtu worker procesů ve 3 režimech: `BEZ OMEZENÍ` (`UNLIMITED`), `LIMIT N` (`LIMIT`) a `TIMEOUT X` (`TIMEOUT`). | `SchedulerEngine`, `PrefixGenerator`, `worker_process` |
| **FR-03** | Řízení za běhu | Okamžité pozastavení (`Pozastavit`), obnovení (`Obnovit`), restart s novým zadáním (`Restartovat s aktuální konfigurací`), zobrazení živých statistik i bezpečné ukončení (`Ukončit aplikaci`). | `SchedulerEngine`, `ExecutionView` |
| **FR-04** | Prohlížení a export | Přepínání mezi nalezenými rozpisy, tabulka denního/nočního obsazení, přehled vytížení lékařů, skóre preferencí, export do JSON a tisknutelného HTML pro lékaře. | `ResultsView`, `ConfigLoader` |
| **FR-05** | Paměť profilů lékařů | Ukládání a znovunačítání profilů a týdenních vzorů dostupnosti lékařů mezi plánovacími obdobími, interaktivní barevná mřížka směn a hromadné předvolby. | `DoctorProfileStore`, `SetupView` |
| **FR-06** | Analýza logů a poruch | Zápis průběhu běhu do `.jsonl` souborů, přehled aktivity workerů a detekce přerušených úloh či poškozených koncových řádků po pádu OS. | `ActivityLogger`, `LogAnalyzerView` |
| **FR-07** | Konzolový režim | Spuštění výpočtu bez grafického okna z příkazové řádky (`--headless <cesta.json>`). | `src/main.py` |

### 3.2 Nefunkční požadavky (NFR)

| ID | Oblast | Požadavek |
| :--- | :--- | :--- |
| **NFR-01** | Přenositelnost | Aplikace smí využívat výhradně standardní knihovnu Pythonu 3.12+ (žádné externí balíčky), aby šla okamžitě spustit na školních počítačích bez instalace závislostí. |
| **NFR-02** | Multiplatformnost IPC | Paralelní procesy musí využívat kontext `spawn` a `multiprocessing.freeze_support()`, aby chování bylo identické na Windows i Linuxu. |
| **NFR-03** | Přesnost a determinismus | V režimu `UNLIMITED` musí paralelní řešič nalézt přesně stejnou množinu unikátních rozpisů jako referenční jednoprocesový řešič (bez duplicit). |
| **NFR-04** | Výkon a ochrana RAM | Dlouhodobé/rozsáhlé scénáře (např. `O4V` 28 dnů) musí najít validní rozpis pod 8 s; scénáře s miliony řešení (např. `VT2`) nesmí vyčerpat RAM ani zahltit disk (omezená mezipaměť vzorků `MAX_STORED_RESULTS = 200`). |
| **NFR-05** | Odezva UI | Grafické rozhraní nesmí během výpočtu zamrzat (periodické dotazování přes `root.after(200, ...)`). Výpočet se nikdy nespouští automaticky při otevření aplikace. |
| **NFR-06** | Bezpečné ukončení | Při zavření okna nebo volání `shutdown_immediately()` nesmí zůstat žádný sirotčí worker proces. |

### 3.3 Diagram případů užití (Use Case)

```mermaid
flowchart LR
    Planner(["Plánovač / Vedoucí lékař"])
    DoctorActor(["Lékař (konzument rozpisu)"])
    SolverActor(["Výpočetní jádro (Workery)"])

    subgraph Sys["Systém Plánování směn v malé nemocnici"]
        UC1(["Načíst / upravit konfiguraci a pravidla (JSON)"])
        UC2(["Upravit dostupnost a preference v mřížce Den x Směna"])
        UC3(["Uložit / předvyplnit profily z paměti DoctorProfileStore"])
        UC4(["Spustit předběžnou kontrolu a varování"])
        UC5(["Spustit paralelní výpočet (UNLIMITED / LIMIT / TIMEOUT)"])
        UC6(["Pozastavit, obnovit, restartovat nebo ukončit výpočet"])
        UC7(["Prohlížet nalezené rozpisy a statistiky směn"])
        UC8(["Exportovat rozpis do HTML nebo JSON"])
        UC9(["Analyzovat JSONL deníky běhů a poruchy"])
        UC10(["Spustit dávkový výpočet přes --headless"])
    end

    Planner --> UC1
    Planner --> UC2
    Planner --> UC3
    Planner --> UC4
    Planner --> UC5
    Planner --> UC6
    Planner --> UC7
    Planner --> UC8
    Planner --> UC9
    Planner --> UC10

    DoctorActor --> UC8
    UC5 --> SolverActor
    UC6 --> SolverActor
    UC9 -.-> SolverActor
```

### 3.4 Tabulka ukázkových situací (`VO1`–`R5X`)

Všechny ukázkové scénáře vycházejí ze zadání předmětu a jsou uloženy v adresáři `config/scenarios/`:

| Scénář | Soubor | Období a obsazení | Klíčová pravidla a omezení | Režim hledání | Výsledek a ověření |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **VO1** | `vo1_jednoduchy.json` | 2 dny (Po–Út), 2 lékaři (`Adam`, `Barbora`), 1D + 1N | `max_one_shift_per_day = true`, `forbid_day_after_night = false` | `UNLIMITED` | Přesně **4** unikátní platné rozpisy (shoda s manuálním výpočtem). |
| **VT2** | `vt2_dostupnost.json` | 7 dnů, 5 lékařů (`Adam`–`Eva`), 1D + 1N | `forbid_day_after_night = true`; Adam mimo Po/St; Barbora mimo So/Ne; Cyril jen noční; David min. 2 směny; Eva max. 3 směny | `UNLIMITED` | Celkem **4 066 278** validních rozpisů (uloženo 200 vzorků); na 4denním řezu ověřena přesná shoda **7 612** paralelně i jednoprocesově. |
| **VU3** | `vu3_chirurgie.json` | 7 dnů, 8 lékařů (`Adam`–`Hana`), 2D + 2N | Min. 1 `chirurgie` na každé směně; `David` musí sloužit s `Adam` nebo `Gabriela`; `Barbora` nesmí s `Cyril`; `Gabriela` max. 1 noční v řadě; `Hana` jen denní; `Eva` mimo Út/Čt; `Filip` mimo So/Ne | `LIMIT 10` | Nalezeno **10** unikátních rozpisů splňujících všechna kvalifikační, párová i individuální pravidla. |
| **O4V** | `o4v_ctyri_tydny.json` | 28 dnů, 10 lékařů (`Adam`–`Jana`), Po–Pá 3D+2N, So–Ne 2D+2N | `Adam` mimo 2. týden; `Barbora` mimo první 3 pondělky; `Cyril` bez nočních 1.–2. týden; `David` max. 8 směn; `Eva` a `Filip` nesmí spolu jen ve všední dny; `Gabriela` max. 3 dny v řadě; `Hana` min. 1 denní/týden; `Ivan` preferuje noční; `Jana` preferuje denní | `LIMIT 1` | Nalezen **1** platný 28denní rozpis za **0,37 s** (skóre preferencí 49). |
| **R5X** | `r5x_nedostatek.json` | 7 dnů, 6 lékařů (`Adam`–`Filip`), 2D + 2N | V pátek (Den 5) jsou 4 lékaři nedostupní (3 na konferenci, 1 na dovolené) při pravidle max. 1 směna/den | `UNLIMITED` | Předběžná kontrola ihned nahlásí nedostatek v Den 5 (Pátek), řešič vrátí **0** rozpisů. |
| **Výchozí** | `default_config.json` | 7 dnů, 5 lékařů (`Adam`–`Eva`), 1D + 1N | Atestace `chirurgie`/`interna`/`anesteziologie`, max. 5 dnů a max. 2 noční v řadě, `forbid_day_after_night = true` | `LIMIT 10` | Nalezeno **10** platných rozpisů za **0,48 s**. |

---

## 4. Architektura aplikace a návrhové vzory

### 4.1 Oddělení logiky od uživatelského rozhraní

Architektura projektu je navržena přísně vrstveně:

1. **Datová vrstva (`src/models/`)** — obsahuje pouze čisté datové modely (`Doctor`, `HospitalConfig`, `PairRule`, `QualificationRequirement`, `ScheduleResult`, `EngineStatus`) a serializaci `to_dict()` / `from_dict()` bez závislosti na GUI nebo vláknech.
2. **Výpočetní vrstva (`src/solver/`)** — obsahuje validaci pravidel, generátor prefixů, paralelní orchestraci worker procesů a samotné zpětné prohledávání (`RuleValidator`, `SearchState`, `PrefixGenerator`, `SchedulerEngine`, `worker_process`). Neobsahuje žádný import z `tkinter` ani `gui`.
3. **Vrstva podpůrných služeb (`src/utils/`)** — zajišťuje vstup/výstup JSON konfigurací a exportů do JSON/HTML (`ConfigLoader`), trvalou paměť profilů lékařů (`DoctorProfileStore`) a atomické JSONL logování s analýzou poruch (`ActivityLogger`).
4. **Prezentační a řídicí vrstva (`src/gui/`)** — odděluje stav aplikace v `AppController` od grafických obrazovek (`MainWindow`, `SetupView`, `ExecutionView`, `ResultsView`, `LogAnalyzerView`).
5. **Vstupní bod (`src/main.py`)** — rozlišuje spuštění Tkinter GUI vs. `--headless` konzolové spuštění a inicializuje podporu `multiprocessing.freeze_support()`.

### 4.2 Použité návrhové vzory

- **Producer-Consumer (Producent–Konzument)**: `PrefixGenerator` vygeneruje disjunktní horní větve stromu řešení a `SchedulerEngine` je jako úlohy `(task_id, next_slot, prefix_slots)` uloží do `task_queue` společně s ukončovacími zarážkami `None`. Nezávislé procesy `worker_process` tyto úlohy souběžně odebírají, prohledávají své podstromy a vzorky nalezených rozpisů odesílají do `result_queue`, odkud je průběžně vyzvedává monitorovací vlákno enginu.
- **Facade / Controller**: Třída `AppController` zapouzdřuje spolupráci mezi `SchedulerEngine`, `RuleValidator`, `ConfigLoader`, `DoctorProfileStore` a `ActivityLogger`. Grafické pohledy tak nemusí znát interní detaily meziprocesové komunikace ani formáty souborů.
- **MVC / View-Controller**: Modely (`Doctor`, `HospitalConfig`, `ScheduleResult`, `EngineStatus`) reprezentují stav úlohy, `AppController` řídí operace nad jádrem a daty, a specializované třídy pohledů (`SetupView`, `ExecutionView`, `ResultsView`, `LogAnalyzerView`) vykreslují jednotlivé záložky okna `MainWindow`.

### 4.3 Přehledové schéma komponent a meziprocesové komunikace

```mermaid
flowchart TB
    subgraph UI["Uživatelské rozhraní a CLI"]
        MainPy["src/main.py (GUI i --headless)"]
        MainWin["MainWindow (ttk.Notebook)"]
        Views["SetupView / ExecutionView / ResultsView / LogAnalyzerView"]
    end

    subgraph CTRL["Kontroler a utility"]
        AppCtrl["AppController (Facade)"]
        CfgLoad["ConfigLoader (JSON / HTML)"]
        ProfStore["DoctorProfileStore"]
        ActLog["ActivityLogger (fsync JSONL)"]
    end

    subgraph CORE["Výpočetní jádro (hlavní proces)"]
        Engine["SchedulerEngine (kontext spawn)"]
        PrefixGen["PrefixGenerator"]
        Monitor["MonitorThread (daemon Thread)"]
    end

    subgraph IPC["IPC primitiva (multiprocessing)"]
        TaskQ["task_queue (Queue)"]
        ResQ["result_queue (Queue)"]
        Events["resume_event / stop_event (Event)"]
        Shared["shared_found_count / shared_stored_count / Arrays (Value, Array, Lock)"]
    end

    subgraph WORKERS["Paralelní procesy (spawn)"]
        W0["worker_process 0 (RuleValidator)"]
        W1["worker_process 1 (RuleValidator)"]
        WN["worker_process N-1 (RuleValidator)"]
    end

    subgraph DISK["Lokální úložiště"]
        CfgFiles["config/*.json"]
        ProfFile["data/doctor_profiles.json"]
        LogFiles["logs/run_*.jsonl"]
    end

    MainPy --> MainWin
    MainPy --> Engine
    MainWin --> Views
    Views --> AppCtrl
    AppCtrl --> Engine
    AppCtrl --> CfgLoad
    AppCtrl --> ProfStore
    AppCtrl --> ActLog

    Engine --> PrefixGen
    Engine --> Monitor
    Engine --> TaskQ
    Engine --> Events
    Engine --> Shared
    Monitor --> ResQ

    TaskQ --> W0
    TaskQ --> W1
    TaskQ --> WN
    W0 --> ResQ
    W1 --> ResQ
    WN --> ResQ
    Events --> W0
    Events --> W1
    Events --> WN
    Shared --> W0
    Shared --> W1
    Shared --> WN

    CfgLoad --> CfgFiles
    ProfStore --> ProfFile
    Engine --> ActLog
    W0 --> ActLog
    W1 --> ActLog
    WN --> ActLog
    ActLog --> LogFiles
```

### 4.4 Diagram tříd (Class Diagram)

```mermaid
classDiagram
    class Doctor {
        +str name
        +list qualifications
        +int min_shifts_total
        +int max_shifts_total
        +int min_shifts_per_week
        +int max_shifts_per_week
        +int min_day_shifts_per_week
        +int min_night_shifts_per_week
        +int max_consecutive_days
        +int max_consecutive_nights
        +list schedule_grid
        +ensure_days(days_count)
        +get_slot_state(day_index, shift_type) str
        +set_slot_state(day_index, shift_type, state)
        +has_qualification(qual_name) bool
        +to_dict() dict
        +from_dict(data) Doctor
    }

    class PairRule {
        +str rule_type
        +str doctor_a
        +list target_doctors
        +str day_scope
        +applies_on_weekday(weekday_index) bool
        +to_dict() dict
        +from_dict(data) PairRule
    }

    class QualificationRequirement {
        +str qualification
        +int min_count
        +str shift_scope
        +applies_to_shift(shift_type) bool
        +to_dict() dict
        +from_dict(data) QualificationRequirement
    }

    class HospitalConfig {
        +str hospital_name
        +int days_count
        +int start_weekday
        +int weekday_day_doctors
        +int weekend_day_doctors
        +int weekday_night_doctors
        +int weekend_night_doctors
        +dict daily_demand_overrides
        +bool max_one_shift_per_day
        +bool forbid_day_after_night
        +int worker_count
        +str search_mode
        +int solution_limit
        +float timeout_seconds
        +get_weekday(day_index) int
        +is_weekend(day_index) bool
        +get_required_doctors(day_index, shift_type) int
        +get_doctor_by_name(name) Doctor
        +to_dict() dict
        +from_dict(data) HospitalConfig
    }

    class ScheduleResult {
        +list assignments
        +int preference_score
        +dict doctor_counts
        +get_doctor_counts(doctor_name) dict
        +get_total_shifts(doctor_name) int
        +to_dict() dict
        +from_dict(data) ScheduleResult
    }

    class EngineStatus {
        +str state
        +float elapsed_seconds
        +int found_count
        +int explored_branches
        +int total_tasks
        +int completed_tasks
        +list worker_statuses
        +list warnings
        +str error_message
        +str log_file_path
        +to_dict() dict
        +from_dict(data) EngineStatus
    }

    class SearchState {
        +list slot_assignments
        +list total_shifts
        +list week_shifts
        +list consec_days
        +list consec_nights
        +int pref_score
        +int explored_count
    }

    class RuleValidator {
        +HospitalConfig config
        +int total_slots
        +list slot_combos
        +validate_configuration() list
        +has_structural_impossibility() bool
        +can_place_combo(state, slot_idx, combo) bool
        +can_finish_from(state, slot_idx) bool
        +solve_from_prefix(prefix_slots, next_slot, on_solution, on_node_visited) int
        +build_schedule_result(slot_assignments, preference_score) ScheduleResult
        +solve_single_process(max_stored_results) tuple
    }

    class PrefixGenerator {
        +generate_prefixes(config_dict, target_prefix_count) tuple
    }

    class SchedulerEngine {
        +start(config)
        +pause()
        +resume()
        +stop()
        +restart(new_config)
        +shutdown_immediately()
        +get_status() EngineStatus
        +get_results(limit) list
        +solve_single_process(config, max_stored_results) tuple
    }

    class DoctorProfileStore {
        +str file_path
        +save_doctor_profile(doctor, start_weekday)
        +save_all_profiles_from_config(config) int
        +load_doctor_for_period(name, days_count, start_weekday) Doctor
        +list_saved_doctor_names() list
        +delete_doctor_profile(name) bool
        +apply_remembered_profiles(config) int
    }

    class ActivityLogger {
        +create_log_path(logs_dir, prefix) str
        +write_event(log_path, log_lock, event_type, actor, details)
        +list_log_files(logs_dir) list
        +analyze_log_file(file_path) dict
    }

    class ConfigLoader {
        +load_from_file(file_path) HospitalConfig
        +save_to_file(config, file_path) bool
        +export_results_to_json(config, results, output_path) bool
        +export_results_to_html(config, results, output_path) bool
    }

    class AppController {
        +SchedulerEngine engine
        +DoctorProfileStore profile_store
        +HospitalConfig current_config
        +load_config_file(file_path) HospitalConfig
        +save_config_file(file_path, config) bool
        +validate_config(config) list
        +start_solver(config) list
        +pause_solver()
        +resume_solver()
        +restart_solver(config) list
        +shutdown()
    }

    class MainWindow {
        +AppController controller
        +SetupView setup_view
        +ExecutionView execution_view
        +ResultsView results_view
        +LogAnalyzerView log_analyzer_view
        +run()
    }

    class SetupView
    class ExecutionView
    class ResultsView
    class LogAnalyzerView

    HospitalConfig *-- Doctor
    HospitalConfig *-- PairRule
    HospitalConfig *-- QualificationRequirement
    RuleValidator --> HospitalConfig
    RuleValidator ..> SearchState
    RuleValidator ..> ScheduleResult
    PrefixGenerator ..> RuleValidator
    SchedulerEngine --> PrefixGenerator
    SchedulerEngine --> RuleValidator
    SchedulerEngine ..> EngineStatus
    SchedulerEngine ..> ScheduleResult
    SchedulerEngine ..> ActivityLogger
    AppController --> SchedulerEngine
    AppController --> DoctorProfileStore
    AppController --> ConfigLoader
    AppController --> ActivityLogger
    AppController --> HospitalConfig
    MainWindow --> AppController
    MainWindow *-- SetupView
    MainWindow *-- ExecutionView
    MainWindow *-- ResultsView
    MainWindow *-- LogAnalyzerView
```

### 4.5 Adresářová struktura projektu

```text
HospitalShiftPlanner/
├── .gitignore
├── README.md
├── bin/
│   ├── run.bat
│   ├── run.sh
│   ├── run_tests.bat
│   └── run_tests.sh
├── config/
│   ├── default_config.json
│   └── scenarios/
│       ├── o4v_ctyri_tydny.json
│       ├── r5x_nedostatek.json
│       ├── vo1_jednoduchy.json
│       ├── vt2_dostupnost.json
│       └── vu3_chirurgie.json
├── data/
│   └── doctor_profiles.json
├── doc/
│   └── DOKUMENTACE.md
├── logs/
│   └── .gitkeep
├── src/
│   ├── __init__.py
│   ├── main.py
│   ├── gui/
│   │   ├── __init__.py
│   │   ├── controllers/
│   │   │   ├── __init__.py
│   │   │   └── app_controller.py
│   │   └── views/
│   │       ├── __init__.py
│   │       ├── execution_view.py
│   │       ├── log_analyzer_view.py
│   │       ├── main_window.py
│   │       ├── results_view.py
│   │       └── setup_view.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── doctor.py
│   │   ├── hospital_config.py
│   │   └── schedule_result.py
│   ├── solver/
│   │   ├── __init__.py
│   │   ├── prefix_generator.py
│   │   ├── rule_validator.py
│   │   ├── scheduler_engine.py
│   │   └── worker_process.py
│   └── utils/
│       ├── __init__.py
│       ├── activity_logger.py
│       ├── config_loader.py
│       └── profile_store.py
└── test/
    ├── __init__.py
    ├── test_engine_controls.py
    └── test_scenarios.py
```

---

## 5. Popis běhu aplikace v typických situacích (behaviorální diagramy)

### 5.1 Stavový diagram životního cyklu výpočtu (State Diagram)

Po vytvoření instance `SchedulerEngine` je stav vždy `IDLE`. Teprve po zavolání `start(config)` přechází engine do `RUNNING` (nebo přímo do `FINISHED`, pokud je strom řešení vyřešen již v `PrefixGenerator` bez nutnosti spouštět worker procesy, případně při strukturální nesplnitelnosti). Z `RUNNING` lze výpočet kdykoliv pozastavit (`PAUSED`) a opět obnovit (`RUNNING`), případně ukončit přirozeně (`FINISHED`), vypršením času (`TIMEOUT`), příkazem uživatele (`STOPPED`) nebo chybou procesu (`ERROR`).

```mermaid
stateDiagram-v2
    [*] --> IDLE : Inicializace SchedulerEngine
    IDLE --> RUNNING : start(config) s prefixy pro workery
    IDLE --> FINISHED : start(config) s přímým výsledkem nebo 0 větvemi
    RUNNING --> PAUSED : pause() / resume_event.clear()
    PAUSED --> RUNNING : resume() / resume_event.set()
    RUNNING --> FINISHED : Všechny úlohy dokončeny nebo dosažen LIMIT N
    RUNNING --> TIMEOUT : Aktivní čas >= timeout_seconds
    RUNNING --> STOPPED : stop() nebo shutdown_immediately()
    PAUSED --> STOPPED : stop() nebo shutdown_immediately()
    RUNNING --> ERROR : Neočekávané selhání worker procesu
    FINISHED --> RUNNING : restart(new_config) nebo start(config)
    TIMEOUT --> RUNNING : restart(new_config) nebo start(config)
    STOPPED --> RUNNING : restart(new_config) nebo start(config)
    ERROR --> RUNNING : restart(new_config) nebo start(config)
```

### 5.2 Sekvenční diagram paralelního výpočtu a řízení procesů (Sequence Diagram)

Následující diagram zachycuje typickou relaci od spuštění přes paralelní zpracování úloh, pozastavení/obnovení za běhu až po okamžité ukončení aplikace:

```mermaid
sequenceDiagram
    actor User as Uživatel v GUI
    participant GUI as ExecutionView a MainWindow
    participant Engine as SchedulerEngine
    participant IPC as Queue, Event a Lock
    participant Worker as worker_process
    participant Log as ActivityLogger

    User->>GUI: Klikne Spustit generování
    GUI->>Engine: start(config)
    Engine->>Log: write_event RUN_STARTED
    Engine->>IPC: Vloží prefixy a None sentinely do task_queue
    Engine->>Worker: spawn Process run_worker_loop
    Engine->>GUI: Návrat a spuštění MonitorThread
    Worker->>Log: write_event WORKER_STARTED

    loop Dokud nejsou prázdné fronty nebo stop_event
        Worker->>IPC: task_queue.get(timeout=0.1)
        Worker->>Log: write_event TASK_CLAIMED
        Worker->>IPC: Zápis vzorku do result_queue do limitu MAX_STORED_RESULTS
        Worker->>Log: write_event SOLUTION_FOUND
        GUI->>Engine: Periodický dotaz get_status každých 200 ms
        Engine-->>GUI: EngineStatus se stavem, větvemi a workery
    end

    User->>GUI: Klikne Pozastavit
    GUI->>Engine: pause()
    Engine->>IPC: resume_event.clear()
    Engine->>Log: write_event RUN_PAUSED
    Worker->>Log: write_event PAUSED
    Worker->>IPC: Čeká na resume_event.wait(0.1)

    User->>GUI: Klikne Obnovit
    GUI->>Engine: resume()
    Engine->>IPC: resume_event.set()
    Engine->>Log: write_event RUN_RESUMED
    Worker->>Log: write_event RESUMED

    User->>GUI: Zavře okno nebo klikne Ukončit aplikaci
    GUI->>Engine: shutdown_immediately()
    Engine->>IPC: stop_event.set() a resume_event.set()
    Engine->>Worker: terminate() a join(1.0)
    Engine->>Log: write_event RUN_ABORTED
```

### 5.3 Diagram aktivit řešení problému a ochrany paměti (Activity Diagram)

```mermaid
flowchart TD
    Start(["Spuštění start(config)"]) --> Validate["RuleValidator.validate_configuration() (předběžná kontrola)"]
    Validate --> CheckImp{"has_structural_impossibility()?"}
    CheckImp -- "Ano (např. R5X)" --> DirectZero["Vrátit 0 řešení a zalogovat RUN_FINISHED"]
    CheckImp -- "Ne" --> GenPrefix["PrefixGenerator.generate_prefixes() do hloubky max 4"]
    GenPrefix --> DirectLeaf{"Strom vyčerpán v prefixech?"}
    DirectLeaf -- "Ano (např. VO1)" --> DirectSave["Uložit přímá řešení a ukončit"]
    DirectLeaf -- "Ne" --> Enqueue["Vložit prefixy a None do task_queue, spustit workery"]
    Enqueue --> Claim["Worker odebere prefix z task_queue a zapíše TASK_CLAIMED"]
    Claim --> DFS["Rekurzivní DFS po slotech (can_place_combo + can_finish_from)"]
    DFS --> PollSig{"Uzel dělitelný 512: stop_event nebo pauza?"}
    PollSig -- "stop_event" --> FlushExit["Dávkový flush nálezů a ukončení úlohy"]
    PollSig -- "Pozastaveno" --> WaitResume["Čekat v smyčce na resume_event"] --> DFS
    PollSig -- "Pokračovat" --> LeafCheck{"Kompletní validní rozpis?"}
    LeafCheck -- "Ne" --> DFS
    LeafCheck -- "Ano" --> StoreCap{"Uloženo méně než max_to_store?"}
    StoreCap -- "Ano" --> PushQ["Vytvořit ScheduleResult, uložit do result_queue a logovat SOLUTION_FOUND"]
    StoreCap -- "Ne (rychlá větev)" --> BatchInc["Zvýšit lokální dávku (flush po 512 pod counter_lock)"]
    PushQ --> CheckLim{"Dosažen LIMIT N?"}
    BatchInc --> CheckLim
    CheckLim -- "Ano" --> SetStop["Nastavit stop_event"] --> FlushExit
    CheckLim -- "Ne" --> DFS
    FlushExit --> TaskDone["Zapsat TASK_FINISHED a WORKER_EXITED"]
    TaskDone --> End(["MonitorThread zapíše RUN_FINISHED"])
```

### 5.4 Optimalizace pro milionové stavové prostory (omezení vzorků a dávkové počítání)

U scénářů bez pevného limitu řešení (např. `VT2` se **4 066 278** platnými rozvrhy) by vytváření objektu `ScheduleResult`, serializace přes `multiprocessing.Queue` a zápis události s `os.fsync()` u každého ze 4 milionů nálezů vedlo k vyčerpání paměti RAM i k mnohonásobnému zpomalení disku. Proto je v `worker_process.py` a `scheduler_engine.py` zavedena dvoustupňová pojistka:

1. **Omezení uložených a zalogovaných vzorků (`MAX_STORED_RESULTS = 200`)**: Pro režimy `UNLIMITED` a `TIMEOUT` se ukládá a v GUI zobrazuje nejvýše 200 vzorků rozpisů (pro režim `LIMIT` nejvýše `min(solution_limit, 1000)`). Sdílený čítač `shared_stored_count` chráněný zámkem `counter_lock` hlídá přesné dodržení tohoto stropu napříč všemi workery.
2. **Dávkové počítání listů (`BATCH_FLUSH_SIZE = 512`)**: Po naplnění limitu vzorků přechází worker v režimech `UNLIMITED`/`TIMEOUT` do bezalokační rychlé větve — pouze zvyšuje lokální čítač a po každých 512 nalezených rozvrzích (a také při pauze, ukončení nebo dokončení úlohy) jednorázově přičte dávku do `shared_found_count.value` a `worker_found[worker_id]`.
3. **Informování uživatele v GUI i CLI**: V pohledu `ResultsView` se v hlavičce navigace zobrazí přesný údaj `"Rozpis X z Y uložených (celkem nalezeno: Z)"` a v `--headless` výstupu řádky `Nalezeno rozpisů celkem` a `Uložených vzorků rozpisů`.

---

## 6. Rozhraní, meziprocesová komunikace (IPC) a závislosti

### 6.1 Použitá IPC primitiva (`multiprocessing` a `threading`)

Engine vytváří kontext pomocí `multiprocessing.get_context("spawn")`, čímž garantuje identický izolovaný start dětských procesů na Windows i Linuxu a předchází nebezpečí poškození stavu `tkinter` po `fork()`.

| Primitivum / Mechanismus | Název v kódu | Účel a synchronizace |
| :--- | :--- | :--- |
| **`multiprocessing.get_context("spawn")`** | `self.mp_ctx` | Izolované spouštění procesů kompatibilní se školními stanicemi Windows (vyžaduje picklovatelné argumenty a `freeze_support()` v `main.py`). |
| **`multiprocessing.Queue`** | `task_queue`, `result_queue` | Fronta disjunktních prefixových úloh pro workery (s ukončovacím sentinelem `None`) a fronta nalezených rozpisů zpět do hlavního procesu. |
| **`multiprocessing.Event`** | `resume_event`, `stop_event` | Okamžitá signalizace pauzy/obnovení (`clear()`/`set()`) a řízeného ukončení všech worker procesů. |
| **`multiprocessing.Value("i", ...)`** | `shared_found_count`, `shared_stored_count`, `shared_completed_tasks` | Sdílené atomické celočíselné čítače celkových nálezů, uložených vzorků a dokončených prefixových úloh. |
| **`multiprocessing.Array("i", N)`** | `worker_states`, `worker_pids`, `worker_tasks`, `worker_explored`, `worker_found` | Pole bez zámkového režijního blokování pro živý přenos PID, stavového kódu (`0=IDLE`, `1=WORKING`, `2=PAUSED`, `3=FINISHED`, `4=STOPPED`), ID aktuální úlohy, počtu prohledaných větví a počtu nalezených rozpisů pro tabulku v GUI. |
| **`multiprocessing.Lock`** | `counter_lock`, `log_lock` | `counter_lock` zajišťuje konzistentní inkrementaci sdílených čítačů a dodržení `LIMIT N`; `log_lock` serializuje zápis řádků do sdíleného `.jsonl` logu. |
| **`threading.Thread(daemon=True)`** | `_monitor_thread` | Lehké monitorovací vlákno vyprazdňující `result_queue`, hlídající aktivní `timeout_seconds` (bez započtení času v pauze) a finalizující stav enginu. |
| **`root.after(200, ...)`** | `_poll_job` (`ExecutionView`) | Neblokující periodické obnovování GUI každých 200 ms v hlavním vlákně Tkinter. |

### 6.2 Závislosti a požadavky na prostředí

Projekt má **nulové externí závislosti třetích stran**. Všechny moduly pocházejí ze **standardní knihovny Pythonu 3.12+**:

- **GUI:** `tkinter`, `tkinter.ttk`, `tkinter.filedialog`, `tkinter.messagebox`
- **Paralelismus a časování:** `multiprocessing`, `threading`, `queue`, `time`, `os`, `sys`
- **Data, logy a export:** `json`, `html`, `datetime`, `itertools`, `argparse`
- **Testování:** `unittest`, `tempfile`

**Odůvodnění volby čisté standardní knihovny:** Na školních počítačích často nelze instalovat balíčky třetích stran (`pip install`) kvůli chybějícím oprávněním nebo izolovaným prostředím. Čistý Python 3.12+ zaručuje, že aplikaci lze nakopírovat na libovolný počítač a ihned spustit jediným skriptem v `bin/`.

---

## 7. Právní a licenční aspekty projektu

- **Licence softwaru:** Zdrojový kód projektu je poskytován pod **MIT Licencí** (© 2026 Štěpán Oberstein). Licence umožňuje volné používání, studium, úpravy i šíření pro výukové a nekomerční i komerční účely při zachování uvedení autora a zřeknutí se záruky.
- **Modelový charakter pravidel a odpovědnost:** Matematický model plánování směn (`max_one_shift_per_day`, `forbid_day_after_night`, `max_consecutive_days`, `max_consecutive_nights`) slouží jako akademický a demonstrační model 12hodinových služeb. Aplikace **nenahrazuje** právní kontrolu dle zákoníku práce ČR (zákon č. 262/2006 Sb.), nařízení vlády o pracovní době ve zdravotnictví ani interní směrnice nemocnice. Konečnou odpovědnost za schválený rozpis směn nese vždy oprávněný vedoucí pracovník.
- **Ochrana soukromí a dat:** Aplikace neodesílá žádná data po síti, neobsahuje telemetrii ani databázi pacientů. Veškeré konfigurace, profily lékařů (`data/doctor_profiles.json`), exporty a protokoly běhů jsou ukládány výhradně lokálně.

---

## 8. Popis konfigurace aplikace

Konfigurace je uložena ve formátu JSON (kódování UTF-8). Výchozí šablona se nachází v `config/default_config.json`, ukázkové úlohy v `config/scenarios/*.json` a trvalá paměť lékařů v `data/doctor_profiles.json`.

### 8.1 Parametry hlavní konfigurace (`HospitalConfig`)

| Klíč JSON | Typ | Výchozí hodnota | Přípustné hodnoty a význam |
| :--- | :--- | :--- | :--- |
| `hospital_name` | `string` | `"Nemocniční oddělení"` | Název nemocnice nebo oddělení (zobrazuje se v hlavičce i HTML exportu). |
| `days_count` | `int` | `7` | Délka plánovaného období ve dnech (`>= 1`, v GUI `1–90`). |
| `start_weekday` | `int` / `string` | `0` | Počáteční den v týdnu (`0` = Pondělí až `6` = Neděle; akceptuje i zkratky `"po"`..`"ne"` nebo `"Pondělí"`..`"Neděle"`). |
| `weekday_day_doctors` | `int` | `1` | Počet lékařů požadovaný na denní směnu ve všední dny (Po–Pá), `>= 0`. |
| `weekend_day_doctors` | `int` | `1` | Počet lékařů požadovaný na denní směnu o víkendech (So–Ne), `>= 0`. |
| `weekday_night_doctors` | `int` | `1` | Počet lékařů požadovaný na noční směnu ve všední dny (Po–Pá), `>= 0`. |
| `weekend_night_doctors` | `int` | `1` | Počet lékařů požadovaný na noční směnu o víkendech (So–Ne), `>= 0`. |
| `daily_demand_overrides` | `object` | `{}` | Výjimky obsazení pro konkrétní index dne (klíč `"0"`, `"1"`, ...), např. `{"4": {"DAY": 3, "NIGHT": 1}}`. |
| `max_one_shift_per_day` | `bool` | `true` | Pokud je `true`, stejný lékař nesmí sloužit denní i noční směnu v tentýž den. |
| `forbid_day_after_night` | `bool` | `true` | Pokud je `true`, lékař po noční směně dne `d` nesmí nastoupit na denní směnu dne `d + 1`. |
| `worker_count` | `int` | `4` | Počet souběžných worker procesů (`>= 1`, v GUI validováno `1–32`). |
| `search_mode` | `string` | `"LIMIT"` | Režim zastavení: `"UNLIMITED"` (všechna řešení), `"LIMIT"` (max. N řešení), `"TIMEOUT"` (časový limit X s). |
| `solution_limit` | `int` | `10` | Počet požadovaných rozpisů pro režim `"LIMIT"` (`>= 1`). |
| `timeout_seconds` | `float` | `10.0` | Aktivní doba výpočtu v sekundách pro režim `"TIMEOUT"` (`> 0.0`). |
| `doctors` | `array` | `[]` | Seznam objektů definujících jednotlivé lékaře (viz tabulka 8.2). |
| `qualification_requirements` | `array` | `[]` | Seznam požadavků na atestace na směně (viz tabulka 8.3). |
| `pair_rules` | `array` | `[]` | Seznam párových vztahů mezi lékaři (viz tabulka 8.4). |

### 8.2 Parametry objektu lékaře (`Doctor`)

| Klíč JSON | Typ | Výchozí | Význam |
| :--- | :--- | :--- | :--- |
| `name` | `string` | *(povinné)* | Jedinečné jméno lékaře (nesmí být prázdné). |
| `qualifications` | `list[str]` | `[]` | Seznam atestací (porovnáváno bez rozlišení velikosti písmen). |
| `min_shifts_total` | `int` | `0` | Minimální počet směn za celé období (`>= 0`). |
| `max_shifts_total` | `int \| null` | `null` | Maximální počet směn za celé období (`null` = bez omezení). |
| `min_shifts_per_week` | `int` | `0` | Minimální celkový počet směn v každém plném 7denním týdnu. |
| `max_shifts_per_week` | `int \| null` | `null` | Maximální celkový počet směn v každém týdnu (`null` = bez omezení). |
| `min_day_shifts_per_week` | `int` | `0` | Minimální počet denních směn za týden. |
| `min_night_shifts_per_week` | `int` | `0` | Minimální počet nočních směn za týden. |
| `max_consecutive_days` | `int \| null` | `null` | Maximální počet po sobě jdoucích pracovních dnů (`null` = bez omezení). |
| `max_consecutive_nights` | `int \| null` | `null` | Maximální počet po sobě jdoucích nočních směn (`null` = bez omezení). |
| `schedule_grid` | `list[dict]` | `[]` | Pole o délce `days_count`; každý prvek má klíče `"DAY"` a `"NIGHT"` s hodnotami `"AVAILABLE"`, `"UNAVAILABLE"` nebo `"PREFERRED"`. |

### 8.3 Požadavky na atestace (`QualificationRequirement`) a párová pravidla (`PairRule`)

| Třída | Klíč | Přípustné hodnoty | Význam |
| :--- | :--- | :--- | :--- |
| `QualificationRequirement` | `qualification` | neprázdný řetězec | Název požadované atestace (např. `"chirurgie"`). |
| `QualificationRequirement` | `min_count` | `int >= 0` (výchozí `1`) | Minimální počet lékařů s touto atestací na směně. |
| `QualificationRequirement` | `shift_scope` | `"ALL"`, `"DAY"`, `"NIGHT"` | Na které typy směn se požadavek vztahuje. |
| `PairRule` | `rule_type` | `"NEVER_TOGETHER"`, `"TOGETHER_WITH_ANY"` | Zakazuje společnou směnu, nebo podmiňuje službu lékaře A přítomností alespoň jednoho cílového lékaře. |
| `PairRule` | `doctor_a` | neprázdný řetězec | Jméno hlavního lékaře pravidla. |
| `PairRule` | `target_doctors` | `list[str]` (alias `doctor_b`) | Seznam cílových lékařů (u `TOGETHER_WITH_ANY` stačí alespoň jeden z nich na stejné směně). |
| `PairRule` | `day_scope` | `"ALWAYS"`, `"WEEKDAYS"`, `"WEEKENDS"` | Časová platnost pravidla (vždy, jen Po–Pá, nebo jen So–Ne). |

---

## 9. Instalace a spuštění aplikace bez IDE

### 9.1 Instalace a požadavky

1. Ověřte, že je v systému nainstalován **Python 3.12 nebo novější** (na Windows s volbou *tcl/tk and IDLE* pro podporu Tkinter; na Debian/Ubuntu balíček `python3-tk` pokud není součástí základní instalace):
   ```bash
   python3 --version
   ```
2. Rozbalte nebo naklonujte složku `HospitalShiftPlanner`. Žádné virtuální prostředí ani `pip install` není potřeba.

### 9.2 Spuštění grafického rozhraní (GUI)

- **Windows (Průzkumník nebo příkazový řádek):**
  ```bat
  bin\run.bat
  ```
- **Linux / macOS:**
  ```bash
  ./bin/run.sh
  ```
- **Přímo z kořenové složky projektu:**
  ```bash
  python3 src/main.py
  ```

### 9.3 Spuštění v konzolovém režimu (`--headless`)

Pro automatické řešení bez otevření okna předejte parametr `--headless` s cestou k JSON souboru:

```bash
python3 src/main.py --headless config/scenarios/vo1_jednoduchy.json
```

Na Windows lze stejně předat argument skriptu `bin\run.bat --headless config\scenarios\vo1_jednoduchy.json`. Skript vypíše souhrn parametrů, varování z předběžné kontroly, celkový počet nalezených rozpisů a podrobný první rozpis včetně součtu směn za lékaře, načež skončí s návratovým kódem `0` (nebo `1` při neplatné cestě či poškozeném JSON souboru).

### 9.4 Spuštění automatické testovací sady

- **Windows:** `bin\run_tests.bat`
- **Linux / macOS:** `./bin/run_tests.sh`
- **Přímo:** `python3 -m unittest discover -s test -v`

---

## 10. Návod k použití aplikace

Po spuštění `MainWindow` je aplikace v klidovém stavu (`Připraveno — vyberte scénář nebo upravte zadání`). Práce probíhá ve čtyřech záložkách:

### 10.1 Karta `1. Zadání a lékaři` (`SetupView`)

1. **Načtení scénáře nebo souboru:** V horní liště vyberte ukázkový scénář (`VO1`–`R5X`, `Výchozí konfigurace`) a klikněte na `Načíst scénář`, případně použijte `Načíst JSON` / `Uložit JSON` pro práci s vlastními soubory.
2. **Parametry nemocnice a období:** Zadejte název oddělení, počet dnů (`Použít dny`), počáteční den v týdnu (`Pondělí`–`Neděle`), požadavky na denní/noční směny ve všední dny a o víkendech a zaškrtávátka `Max 1 směna denně` / `Zákaz denní směny po noční`.
3. **Výjimky obsazení, atestace a párová pravidla:** V levém sloupci lze přidávat či odebírat odchylky pro konkrétní dny (např. zvýšená potřeba v pátek), požadavky na atestace i párové vztahy mezi lékaři.
4. **Dlouhodobá paměť rozvrhů lékařů (`DoctorProfileStore`):**
   - Tlačítko **`Uložit profily lékařů do paměti`** uloží všechny aktuální lékaře (jejich atestace, limity i týdenní vzor dostupnosti Po–Ne) do souboru `data/doctor_profiles.json`.
   - Zaškrtávátko **`Automaticky zapamatovat profily při spuštění`** (výchozí zapnuto) průběžně aktualizuje paměť při každém spuštění či restartu výpočtu.
   - Tlačítko **`Načíst uloženého lékaře z paměti`** načte vybraného lékaře z rozbalovacího seznamu a automaticky naplní jeho rozvrh pro aktuální délku období a počáteční den v týdnu. Uživatel tak při plánování dalšího týdne či měsíce nemusí zadávat opakující se omezení znovu — pouze doklikne výjimečné dny (např. dovolenou).
5. **Interaktivní klikací mřížka `Den × Směna`:** V pravém dolním panelu kliknutím na tlačítko směny (`Denní směna` / `Noční směna`) pro konkrétní den přepínáte stav v cyklu:
   - **Dostupný** (zelená) → **Nedostupný** (červená) → **Preferuje** (modrá).
   - K dispozici jsou také hromadné předvolby: `Vše dostupné`, `Jen denní`, `Jen noční`, `Bez víkendů` a `Dovolená od-do` (označí celý rozsah dnů jako nedostupný).
6. Tlačítkem **`Ověřit zadání`** můžete předběžně zkontrolovat konflikty, nebo tlačítkem **`Spustit výpočet >>`** přejít rovnou ke generování.

### 10.2 Karta `2. Výpočet a řízení` (`ExecutionView`)

1. Nastavte **Počet worker procesů** (`1–16` v číselníku), **Režim hledání** (`BEZ OMEZENÍ`, `LIMIT N`, `TIMEOUT X (s)`) a číselný parametr N/X.
2. Klikněte na **`Spustit generování`**. Okamžitě se zobrazí výstup předběžné kontroly v sekci *Předběžná kontrola a varování*.
3. Během výpočtu se každých 200 ms aktualizují živé metriky (stav enginu, uplynulý aktivní čas, počet nalezených rozpisů, prohledané větve, dokončené úlohy, název JSONL logu) a tabulka jednotlivých worker procesů (`Worker #`, `PID`, `Stav`, `Úloha`, `Větve`, `Nalezeno`).
4. Výpočet lze kdykoliv ovládat tlačítky **`Pozastavit`**, **`Obnovit`**, **`Restartovat s aktuální konfigurací`** (upravíte-li mezitím zadání na 1. kartě), **`Zobrazit aktuální stav`** nebo bezpečně ukončit tlačítkem **`Ukončit aplikaci`**.

### 10.3 Karta `3. Nalezené rozpisy` (`ResultsView`)

1. Pomocí tlačítek `<<`, `<`, `>`, `>>` listujte uloženými rozvrhy. V hlavičce vidíte pořadí rozpisu (při překročení limitu vzorků formou `Rozpis X z 200 uložených (celkem nalezeno: Z)`) a **Skóre preferencí**.
2. Horní tabulka zobrazuje obsazení denní a noční směny pro každý den, spodní tabulka součet denních, nočních a celkových služeb pro každého lékaře.
3. Tlačítko **`Exportovat HTML (pro lékaře)`** vytvoří přehlednou samostatnou webovou stránku vhodnou pro tisk nebo rozeslání lékařům; **`Exportovat JSON`** uloží strukturovaný výstup pro další zpracování.

### 10.4 Karta `4. Historie a analýza poruch` (`LogAnalyzerView`)

1. Rozbalovací seznam zobrazuje dostupné deníky `logs/run_*.jsonl` seřazené od nejnovějšího (obnovení tlačítkem `Obnovit seznam logů`).
2. Barevný pruh nahoře okamžitě indikuje, zda běh skončil konzistentně (zelený pruh), nebo zda došlo k poruše či nečekanému přerušení (červený varovný pruh vypisující neuzavřené `interrupted_tasks` a počet poškozených řádků).
3. Tabulky níže zobrazují souhrnné statistiky jednotlivých workerů (`Převzaté úlohy`, `Dokončené úlohy`, `Nalezeno`, `Pozastavení`, `Řádně ukončen`) a chronologický výpis posledních až 500 událostí.

---

## 11. Specifikace importu a exportu dat

### 11.1 Vstupní konfigurační JSON (import i export zadání)

- **Povinná pole:** `doctors` (každý objekt musí mít neprázdné `name`).
- **Nepovinná pole (doplněna výchozími hodnotami v `HospitalConfig.from_dict` / `Doctor.from_dict`):** `hospital_name`, `days_count`, `start_weekday`, `weekday_day_doctors`, `weekend_day_doctors`, `weekday_night_doctors`, `weekend_night_doctors`, `daily_demand_overrides`, `max_one_shift_per_day`, `forbid_day_after_night`, `worker_count`, `search_mode`, `solution_limit`, `timeout_seconds`, `qualification_requirements`, `pair_rules`, a u lékařů `qualifications`, limity i `schedule_grid` (chybějící dny se doplní jako `AVAILABLE`).

Ukázka minimálního vstupního JSON:

```json
{
  "hospital_name": "Ukázkové oddělení",
  "days_count": 2,
  "start_weekday": 0,
  "doctors": [
    { "name": "Adam", "qualifications": ["chirurgie"] },
    { "name": "Barbora", "qualifications": [] }
  ],
  "qualification_requirements": [
    { "qualification": "chirurgie", "min_count": 1, "shift_scope": "ALL" }
  ]
}
```

### 11.2 Paměť profilů lékařů (`data/doctor_profiles.json`)

- **Povinná kořenová struktura:** `{"profiles": { ... }}`.
- **Pole profilu pod klíčem jména lékaře:**
  - Povinné: `name`, `weekly_pattern` (seznam 7 slovníků Po–Ne se stavy `DAY`/`NIGHT`).
  - Nepovinné / metadatové: `qualifications`, všechny limity (`min_shifts_total`, `max_shifts_total`, `min_shifts_per_week`, `max_shifts_per_week`, `min_day_shifts_per_week`, `min_night_shifts_per_week`, `max_consecutive_days`, `max_consecutive_nights`), `last_submitted_grid`, `last_start_weekday`, `updated_at`.
  - Při shodě délky období i počátečního dne se obnoví přesný `last_submitted_grid`; při změně délky období nebo počátečního dne se automaticky namapuje `weekly_pattern` podle `(start_weekday + day_index) % 7`.

### 11.3 Export výsledků do JSON (`ConfigLoader.export_results_to_json`)

Výstupní JSON obsahuje hlavičku běhu a pole nalezených rozpisů:

- **Pole kořenového objektu:** `exported_at` (ISO 8601), `hospital_name`, `days_count`, `start_weekday`, `search_mode`, `results_count`, `results`.
- **Položka v `results`:** `assignments` (pole dní `{"DAY": [jména], "NIGHT": [jména]}`), `preference_score` (int) a `doctor_counts` (`{jméno: {"DAY": int, "NIGHT": int, "TOTAL": int}}`).

### 11.4 Export výsledků do HTML (`ConfigLoader.export_results_to_html`)

Samostatný HTML5 dokument (`lang="cs"`, UTF-8) s vloženým CSS stylem včetně pravidel `@media print`. Obsahuje název oddělení, délku období, počáteční den, počet variant, čas vytvoření a pro každou variantu rozpisu tabulku *Kalendář směn* (se zvýrazněnými víkendovými řádky) a tabulku *Souhrn směn podle lékařů*.

### 11.5 Formát deníku událostí (`logs/run_<YYYYMMDD_HHMMSS>_pid<PID>.jsonl`)

Každý řádek představuje jeden samostatný JSON objekt zapsaný pod zámkem a ihned zapsaný na disk (`flush()` + `os.fsync()`):

```json
{"timestamp": "2026-12-15T13:06:11.210", "pid": 31194, "actor": "worker-2", "event_type": "TASK_CLAIMED", "details": {"task_id": 0, "next_slot": 1}}
```

| Pole záznamu | Povinnost | Význam |
| :--- | :--- | :--- |
| `timestamp` | Povinné | Lokální čas záznamu ve formátu ISO s milisekundami. |
| `pid` | Povinné | Identifikátor procesu OS (`os.getpid()`), který událost zapsal. |
| `actor` | Povinné | `"engine"` nebo `"worker-<id>"`. |
| `event_type` | Povinné | `RUN_STARTED`, `WORKER_STARTED`, `TASK_CLAIMED`, `SOLUTION_FOUND`, `TASK_FINISHED`, `PAUSED`, `RESUMED`, `RUN_PAUSED`, `RUN_RESUMED`, `WORKER_EXITED`, `WORKER_ERROR`, `RUN_FINISHED`, `RUN_ABORTED`, `RUN_ERROR`. |
| `details` | Povinné (objekt) | Doplňková metadata (např. `task_id`, `global_found`, `explored_branches`, `final_state`, `stopped_early`). |

---

## 12. Předpokládané chybové stavy, varování a postupy řešení

| Stav / Chybové hlášení | Kde vzniká | Příčina | Doporučený postup řešení |
| :--- | :--- | :--- | :--- |
| **`Nedostatek personálu: Den X (...) vyžaduje celkem ... při pravidle max. 1 směna denně`** (např. **`R5X`**) | `RuleValidator.validate_configuration()` | Součet potřebných lékařů na denní a noční směnu v daný den převyšuje počet dostupných unikátních lékařů. | Doplnit další lékaře, zrušit nedostupnost v mřížce, snížit požadavek výjimkou dne, nebo povolit více směn denně. |
| **`Nedostatek atestací: Den X — ... vyžaduje K× 'Q', dostupných je jen M`** | `RuleValidator.validate_configuration()` | Na směnu není k dispozici dostatečný počet dostupných lékařů s požadovanou atestací. | Přidat atestaci jinému dostupnému lékaři nebo upravit jeho dostupnost. |
| **`Chyba pravidel lékaře ...: min. celkem je větší než max. celkem`** (nebo týdenní rozpory) | `RuleValidator.validate_configuration()` | Neplatně zadaná dolní a horní mez u konkrétního lékaře. | Opravit hodnoty `Min` a `Max` v editoru lékaře na 1. záložce. |
| **`Nemožná kombinace: Den X — směna nemá žádnou přípustnou kombinaci`** | `RuleValidator.validate_configuration()` | Konfliktní párová pravidla (`NEVER_TOGETHER` / `TOGETHER_WITH_ANY`) nebo kombinace s atestacemi pro danou směnu. | Zkontrolovat a zmírnit párová pravidla nebo rozsah jejich platnosti (`ALWAYS` vs. `WEEKDAYS`). |
| **`Etické doporučení: Lékaři bez omezení nejvýše 7 pracovních dnů v řadě...`** | `RuleValidator.validate_configuration()` | U období delšího než 7 dnů nemají lékaři nastavený limit `max_consecutive_days <= 7`. | Varovná (neblokující) zpráva — doporučuje nastavit `Max po sobě den.` nejvýše na 5–7 dnů. |
| **`Konfigurační soubor nebyl nalezen`** / **`Neplatný formát JSON`** | `ConfigLoader.load_from_file()` | Chybná cesta k souboru, syntaktická chyba JSON nebo chybějící klíč (např. prázdné `name` lékaře). | Ověřit cestu k souboru a validitu UTF-8 JSON syntaxe podle kapitoly 11.1. |
| **`Poškozený JSON soubor s profily lékařů`** | `DoctorProfileStore._read_store()` | Ruční nevalidní úprava souboru `data/doctor_profiles.json`. | Opravit JSON syntaxi nebo smazat obsah souboru a obnovit na `{"profiles": {}}`. |
| **`Neplatné parametry výpočtu`** (v GUI) | `ExecutionView._collect_config_with_execution_params()` | Zadána nečíselná hodnota workerů (`1–32`), `Limit N < 1` nebo `Timeout X <= 0`. | Opravit číselný vstup ve formuláři parametrů výpočtu. |
| **`VAROVÁNÍ: Běh nebyl čistě uzavřen nebo obsahuje poruchy!`** (`interrupted_tasks`, `malformed_lines > 0`) | `ActivityLogger.analyze_log_file()` / `LogAnalyzerView` | Výpočet byl násilně přerušen (pád OS, výpadek proudu, `SIGKILL`) uprostřed rozpracované úlohy nebo uprostřed zápisu posledního řádku `.jsonl`. | Analyzátor automaticky přeskočí useknutý konec souboru (`has_truncated_tail`), vypíše ID nedokončených úloh (`interrupted_tasks`) a běh lze bezpečně spustit znovu. |

---

## 13. Ověření, testování a validace aplikace

### 13.1 Metodika ověření

Správnost, výkon a spolehlivost aplikace byly ověřeny na třech úrovních:

1. **Automatizovaná sada jednotkových a integračních testů (`unittest`)** — 14 testovacích případů rozdělených do `test/test_scenarios.py` a `test/test_engine_controls.py`. Testy scénářů používají vlastní nezávislý validátor `_assert_valid_schedule()`, který nad každým vráceným `ScheduleResult` znovu kontroluje počty lékařů, zákazy 2 směn/den a denní po noční, dostupnost, atestace, párová pravidla, týdenní i celková minima/maxima, po sobě jdoucí řady i přesné skóre preferencí.
2. **Konfrontace paralelního a jednoprocesového řešiče** — u scénářů `VO1` (4 rozpisy) a `VT2` (2denní řez: 25 rozpisů; 4denní řez: 7 612 rozpisů) bylo ověřeno, že paralelní výpočet v kontextu `spawn` se 4 workery vrací na kus shodné výsledky a stejný celkový počet bez duplicit jako referenční jednoprocesový řešič `solve_single_process()`.
3. **Konzolové (`--headless`) a grafické (`Tkinter` přes `xvfb-run`) ověření** — kontrola spuštění `bin/run.sh`, chování klidového startu, klikací mřížky, ukládání profilů, živého výpočtu, pozastavení/obnovení, navigace výsledků, HTML/JSON exportů, zobrazení varovného banneru v analyzátoru logů i korektního ukončení bez sirotčích procesů při `WM_DELETE_WINDOW`.

### 13.2 Přehled automatických testů (`unittest`)

| Testovací soubor | Testovací metoda | Ověřovaná funkcionalita |
| :--- | :--- | :--- |
| `test/test_scenarios.py` | `test_vo1_simple_planning` | Scénář `VO1`: bez varování, přesně 4 unikátní rozpisy, shoda množin s `solve_single_process`, validace pravidel. |
| `test/test_scenarios.py` | `test_vt2_availability_parallel_parity_and_rules` | Scénář `VT2`: 2denní úplná shoda množin (25), 4denní parita v režimu `spawn` se 4 workery (`7 612 == 7 612`, 200 uložených vzorků), 7denní kontrola všech omezení v `LIMIT 50`. |
| `test/test_scenarios.py` | `test_vu3_qualifications_and_pair_rules` | Scénář `VU3`: 10 unikátních rozpisů, atestace `chirurgie`, párová pravidla `TOGETHER_WITH_ANY` a `NEVER_TOGETHER`, `max_consecutive_nights = 1` Gabriely, dostupnost Hany, Evy a Filipa. |
| `test/test_scenarios.py` | `test_o4v_four_weeks_within_budget` | Scénář `O4V`: 28denní rozpis nalezen pod 8 s, přechody pravidel mezi týdny, týdenní `NEVER_TOGETHER` Eva–Filip, řada Gabriely <= 3, denní minima Hany, skóre preferencí Ivana a Jany. |
| `test/test_scenarios.py` | `test_r5x_shortage_warning_and_zero_solutions` | Scénář `R5X`: předběžné varování pro Pátek (Den 5) a návrat 0 rozpisů. |
| `test/test_scenarios.py` | `test_default_config_valid_and_solvable` | Výchozí konfigurace `config/default_config.json`: načtení bez varování, 10 validních rozpisů. |
| `test/test_engine_controls.py` | `test_engine_starts_idle` | Engine po konstrukci zůstává ve stavu `"IDLE"` s nulovými výsledky. |
| `test/test_engine_controls.py` | `test_pause_and_resume` | `pause()` zmrazí stav i počet větví na `PAUSED`, `resume()` obnoví postup v `RUNNING`. |
| `test/test_engine_controls.py` | `test_restart_with_updated_config` | `restart(new_config)` zruší běžící dlouhý běh a dokončí s novým zadáním (`VO1` = 4 rozpisy). |
| `test/test_engine_controls.py` | `test_mode_timeout` | Režim `MODE_TIMEOUT` (1,0 s) zastaví výpočet v limitu se stavem `TIMEOUT` a nenulovými nálezy. |
| `test/test_engine_controls.py` | `test_shutdown_immediately_leaves_zero_alive_workers` | `shutdown_immediately()` ukončí všechny 4 procesy (ověření přes `os.kill(pid, 0)` a `active_children()` = `[]`) a zapíše `RUN_ABORTED`. |
| `test/test_engine_controls.py` | `test_activity_logger_post_crash_interrupted_tasks` | Simulace havárie s useknutým posledním JSON řádkem: detekce `interrupted_tasks = [1, 2]`, `malformed_lines = 1`, `has_truncated_tail = True`, `is_crash_suspected = True`. |
| `test/test_engine_controls.py` | `test_two_concurrent_engines_without_log_collision` | Dvě souběžné instance `SchedulerEngine` běží současně bez kolize `.jsonl` logů a vrací vlastní správné výsledky (4 a 5). |
| `test/test_engine_controls.py` | `test_doctor_profile_store_save_and_reload_across_periods` | Uložení profilu lékaře (Po–Ne) a znovunačtení do 14denního období začínajícího ve středu včetně `apply_remembered_profiles()`. |

### 13.3 Reálné naměřené výsledky běhů

Testování proběhlo v prostředí **Linux, Python 3.12.16 (2 vCPU)**:

- **Spuštění celé testovací sady (`python3 -m unittest discover -s test -v`):**
  ```text
  Ran 14 tests in 9.541s
  OK
  ```
- **Reálná měření v konzolovém režimu (`./bin/run.sh --headless <scénář>`):**

| Scénář | Stav výpočtu | Naměřený čas | Celkem nalezeno | Uložených vzorků | Poznámka z běhu |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`VO1`** | `FINISHED` | `0.00 s` | `4` | `4` | Bez varování; vyřešeno přímo v prefixech. |
| **`VT2`** *(7 dnů, `UNLIMITED`, 2 vCPU)* | `FINISHED` | `19.27 s` | `4 066 278` | `200` | Ověřena funkčnost dávkového počítání bez vyčerpání RAM. |
| **`VT2`** *(4 dny, `UNLIMITED`)* | `FINISHED` | `1.98 s` | `7 612` | `200` | Přesná shoda se `solve_single_process` (`7 612` za `0.036 s`). |
| **`VU3`** | `FINISHED` | `0.42 s` | `10` | `10` | Bez varování; všechna kvalifikační a párová pravidla splněna. |
| **`O4V`** | `FINISHED` | `0.37 s` | `1` | `1` | Skóre preferencí `49`; etické varování pro lékaře bez limitu řady <= 7. |
| **`R5X`** | `FINISHED` | `0.00 s` | `0` | `0` | Pre-flight varování: *Den 5 (Pátek) vyžaduje celkem 4 lékařů, dostupných je jen 2*. |
| **`default_config.json`** | `FINISHED` | `0.48 s` | `10` | `10` | Bez varování. |

---

## 14. Správa, zálohování a údržba provozu

- **Zálohování konfigurací a profilů:** Doporučuje se pravidelně zálohovat adresář `config/` a soubor `data/doctor_profiles.json`. Třída `DoctorProfileStore` provádí zápis atomicky přes dočasný soubor `.tmp` a následné `os.replace()`, čímž chrání data před poškozením při neočekávaném přerušení zápisu.
- **Údržba adresáře `logs/`:** Každý běh generuje jeden deník `logs/run_<datum>_<čas>_pid<PID>.jsonl`. Soubory `.jsonl` jsou vyloučeny z verzování v `.gitignore` (zatímco `logs/.gitkeep` zůstává sledován v Gitu). Při dlouhodobém provozu stačí starší deníky z `logs/` archivovat nebo odstranit.

---

## 15. Přehled verzí

| Verze | Datum | Popis změn |
| :--- | :--- | :--- |
| **`v1.0.0`** | 15. 12. 2026 | První kompletní vydání školního projektu: datové modely, předběžná validace, paralelní řešič v kontextu `spawn` s ochranou RAM (`MAX_STORED_RESULTS = 200`), 4kartové GUI Tkinter, dlouhodobá paměť profilů `DoctorProfileStore`, JSON/HTML exporty, odolný JSONL deník s analýzou poruch, scénáře `VO1`–`R5X`, spouštěcí skripty `bin/` a sada 14 automatických testů `unittest`. |

---

## 16. Známá omezení a možnosti dalšího rozvoje

### Známá omezení

1. **Exponenciální kombinatorika při režimu `BEZ OMEZENÍ`:** Úloha plánování směn je obecně NP-těžká. U velkých zadání s mnoha lékaři a volnými omezeními roste počet platných rozpisů exponenciálně (jak ilustruje již 7denní `VT2` se 4 miliony řešení). Pro běžné provozní plánování je proto doporučeno používat režim `LIMIT N` nebo `TIMEOUT X (s)`.
2. **Heuristika bez globální garance optima:** V režimech `LIMIT` a `TIMEOUT` řadí heuristika `_score_combo()` kombinace tak, aby byl co nejrychleji nalezen vyvážený a preferencím vyhovující rozpis. U omezeného počtu řešení však nemusí jít o matematicky globální maximum skóre preferencí přes celý strom.
3. **Lokální ukládání bez autentizace a sítě:** Všechna data jsou ukládána do lokálních JSON souborů; aplikace neposkytuje síťovou synchronizaci více uživatelů ani databázový backend.

### Možnosti dalšího rozvoje

- Doplnění metody *Branch-and-Bound* pro nalezení globálně optimálního rozpisu z hlediska preferencí a rovnoměrnosti zátěže.
- Export individuálního rozpisu každého lékaře do kalendářového formátu `.ics` (iCalendar) nebo `.csv`.
- Podpora více nemocničních oddělení najednou a volitelné zohlednění hodinových odpočinků podle přesné legislativy.
