# Plánování směn v malé nemocnici (HospitalShiftPlanner)

Desktopová i konzolová aplikace v jazyce Python 3 pro paralelní generování a ověřování rozpisů 12hodinových lékařských služeb (denní a noční směny) s grafickým rozhraním Tkinter.

> **Školní projekt** — předmět Programové vybavení (PV), Střední průmyslová škola elektrotechnická, Praha 2, Ječná 30.  
> **Autor:** Štěpán Oberstein (`oberstein@spsejecna.cz`) | **Verze:** `v1.0.0` | **Datum:** 15. 12. 2026

Kompletní technická, architektonická a uživatelská dokumentace je k dispozici v souboru **[doc/DOKUMENTACE.md](doc/DOKUMENTACE.md)**.

---

## Klíčové vlastnosti

- **100% standardní knihovna Pythonu 3.12+** — žádné externí knihovny ani nutnost instalace balíčků přes `pip` (okamžitě přenositelné na školní i běžné počítače).
- **Paralelní výpočetní jádro (`multiprocessing`, kontext `spawn`)** — rozdělení stromu řešení na disjunktní prefixy, fronta úloh a výsledků, možnost pozastavení (`Pozastavit` / `Obnovit`), restartu za běhu i okamžitého ukončení bez sirotčích procesů.
- **Podpora bohatých pravidel oddělení** — požadavky na počty lékařů (všední dny, víkendy, výjimky pro konkrétní dny), atestace, párová pravidla (`Nesmí sloužit spolu`, `Musí sloužit s jedním z`), limity směn za týden i období, po sobě jdoucí dny/noční služby a zákaz denní po noční.
- **Předběžná kontrola zadání** — včasné odhalení personálního nedostatku nebo rozporných limitů ještě před zahájením výpočtu.
- **Dlouhodobá paměť profilů lékařů (`data/doctor_profiles.json`)** — uložení atestací, limitů a týdenních vzorů dostupnosti lékařů pro rychlé předvyplnění v dalších týdnech či měsících.
- **Export rozpisů a analýza poruch** — tisknutelný český HTML přehled pro lékaře, export do JSON a strukturovaný deník událostí `.jsonl` s detekcí přerušených úloh po pádu systému.

---

## Požadavky a instalace

- **Python 3.12 nebo novější** (včetně standardního modulu `tkinter`, který je běžnou součástí oficiálního instalátoru Pythonu pro Windows i Linuxových balíčků `python3-tk`).
- Žádné další knihovny třetích stran nejsou potřeba.

---

## Spuštění aplikace bez IDE

### Grafické rozhraní (Tkinter GUI)

- **Windows:** spusťte dvojklikem nebo z příkazové řádky:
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

### Konzolový režim (`--headless`)

Pro dávkové spuštění nebo ověření konkrétního JSON scénáře bez otevření okna:

```bash
python3 src/main.py --headless config/scenarios/vu3_chirurgie.json
```

Na Windows lze použít také:

```bat
bin\run.bat --headless config\scenarios\vu3_chirurgie.json
```

---

## Spuštění automatických testů

Testovací sada využívá výhradně standardní modul `unittest`:

- **Windows:**
  ```bat
  bin\run_tests.bat
  ```
- **Linux / macOS:**
  ```bash
  ./bin/run_tests.sh
  ```
- **Přímo pomocí Pythonu:**
  ```bash
  python3 -m unittest discover -s test -v
  ```

---

## Základní ovládání aplikace

Po spuštění se aplikace otevře v klidovém stavu (`IDLE`) se čtyřmi záložkami (výpočet nezačíná automaticky):

1. **`1. Zadání a lékaři`** — výběr ukázkového scénáře (`VO1`–`R5X`) nebo načtení/uložení vlastního JSON souboru, úprava parametrů oddělení, výjimek obsazení, atestací a vztahů mezi lékaři. V pravé části lze spravovat lékaře, používat **Paměť rozvrhů lékařů** a klikáním na barevnou mřížku `Den × Směna` přepínat stavy `Dostupný` (zelená) → `Nedostupný` (červená) → `Preferuje` (modrá).
2. **`2. Výpočet a řízení`** — volba počtu worker procesů a režimu hledání (`BEZ OMEZENÍ`, `LIMIT N`, `TIMEOUT X (s)`), zobrazení varování z předběžné kontroly, spuštění, pozastavení, obnovení, restart za běhu a tabulka živých metrik workerů.
3. **`3. Nalezené rozpisy`** — listování nalezenými rozvrhy (`<<`, `<`, `>`, `>>`), tabulka denního a nočního obsazení, přehled počtu směn na lékaře a export do HTML nebo JSON.
4. **`4. Historie a analýza poruch`** — načtení a kontrola logů `logs/run_*.jsonl`, zobrazení statistik workerů, chronologického seznamu událostí a varování při nedokončených úlohách či poškozeném konci souboru.

---

## Struktura složek projektu

```text
HospitalShiftPlanner/
├── .gitignore
├── README.md
├── bin/
│   ├── run.bat                      # Spuštění GUI (případně --headless) na Windows
│   ├── run.sh                       # Spuštění GUI (případně --headless) na Linuxu/macOS
│   ├── run_tests.bat                # Spuštění unittest sady na Windows
│   └── run_tests.sh                 # Spuštění unittest sady na Linuxu/macOS
├── config/
│   ├── default_config.json          # Výchozí týdenní konfigurace oddělení
│   └── scenarios/
│       ├── vo1_jednoduchy.json      # Scénář VO1 - Jednoduché plánování
│       ├── vt2_dostupnost.json      # Scénář VT2 - Individuální dostupnost lékařů
│       ├── vu3_chirurgie.json       # Scénář VU3 - Kvalifikace a vztahy mezi lékaři
│       ├── o4v_ctyri_tydny.json     # Scénář O4V - Změny v průběhu 28 dnů
│       └── r5x_nedostatek.json      # Scénář R5X - Nedostatek personálu
├── data/
│   └── doctor_profiles.json         # Dlouhodobá paměť profilů a rozvrhů lékařů
├── doc/
│   └── DOKUMENTACE.md               # Kompletní projektová dokumentace (16 kapitol + diagramy)
├── logs/
│   └── .gitkeep                     # Adresář pro JSONL deníky běhů (run_*.jsonl)
├── src/
│   ├── __init__.py
│   ├── main.py                      # Vstupní bod aplikace (GUI i --headless)
│   ├── gui/
│   │   ├── __init__.py
│   │   ├── controllers/
│   │   │   ├── __init__.py
│   │   │   └── app_controller.py    # Fasáda propojující GUI, solver, paměť a logy
│   │   └── views/
│   │       ├── __init__.py
│   │       ├── main_window.py       # Hlavní okno se 4 záložkami
│   │       ├── setup_view.py        # Karta 1: Zadání, pravidla, paměť a mřížka směn
│   │       ├── execution_view.py    # Karta 2: Řízení paralelního výpočtu
│   │       ├── results_view.py      # Karta 3: Prohlížení rozpisů a exporty
│   │       └── log_analyzer_view.py # Karta 4: Analýza JSONL logů a poruch
│   ├── models/
│   │   ├── __init__.py
│   │   ├── doctor.py                # Model Doctor a konstanty směn/dostupnosti
│   │   ├── hospital_config.py       # Modely HospitalConfig, PairRule, QualificationRequirement
│   │   └── schedule_result.py       # Modely ScheduleResult a EngineStatus
│   ├── solver/
│   │   ├── __init__.py
│   │   ├── rule_validator.py        # Validace, generování kombinací, backtracking a prořezávání
│   │   ├── prefix_generator.py      # Rozdělení stromu na disjunktní prefixy
│   │   ├── worker_process.py        # Smyčka paralelního worker procesu (spawn)
│   │   └── scheduler_engine.py      # Řízení životního cyklu paralelního řešiče
│   └── utils/
│       ├── __init__.py
│       ├── activity_logger.py       # Atomické JSONL logování s fsync a analýzou pádů
│       ├── config_loader.py         # Načítání/ukládání JSON a export do JSON/HTML
│       └── profile_store.py         # Dlouhodobá paměť profilů lékařů
└── test/
    ├── __init__.py
    ├── test_engine_controls.py      # Testy řízení enginu, timeoutu, logů a paměti profilů
    └── test_scenarios.py            # Testy správnosti a výkonu scénářů VO1–R5X
```

---

## Konfigurace a ukázkové scénáře

Všechny konfigurační soubory používají kódování UTF-8 ve formátu JSON:

| Soubor | Popis | Režim | Očekávaný výsledek |
| :--- | :--- | :--- | :--- |
| `config/default_config.json` | Výchozí týdenní provoz (5 lékařů, 7 dnů) | `LIMIT 10` | 10 platných rozpisů |
| `config/scenarios/vo1_jednoduchy.json` | `VO1` — 2 lékaři, 2 dny, bez omezení | `UNLIMITED` | Přesně **4** unikátní rozpisy |
| `config/scenarios/vt2_dostupnost.json` | `VT2` — 5 lékařů, 7 dnů, zákaz denní po noční | `UNLIMITED` | **4 066 278** platných rozpisů (uloženo 200 vzorků) |
| `config/scenarios/vu3_chirurgie.json` | `VU3` — 8 lékařů, atestace chirurgie, párová pravidla | `LIMIT 10` | **10** unikátních platných rozpisů |
| `config/scenarios/o4v_ctyri_tydny.json` | `O4V` — 10 lékařů, 28 dnů, preference a změny v týdnech | `LIMIT 1` | **1** platný 28denní rozpis (< 1 s) |
| `config/scenarios/r5x_nedostatek.json` | `R5X` — 6 lékařů, 4 nedostupní v pátek | `UNLIMITED` | Varování pro Den 5 (Pátek), **0** rozpisů |

Podrobné schéma všech konfiguračních klíčů, přípustných hodnot i formátů exportu je popsáno v [doc/DOKUMENTACE.md](doc/DOKUMENTACE.md).

---

## Licence a právní upozornění

Tento projekt je šířen pod licencí **MIT** (autorská práva: © 2026 Štěpán Oberstein).  
Aplikace slouží výhradně pro školní a modelové účely a **nenahrazuje** právní výklad ani povinnou kontrolu souladu se zákoníkem práce či předpisy zdravotnického zařízení.
