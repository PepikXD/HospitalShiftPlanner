"""Configuration loading, saving, and result export utilities (JSON and HTML)."""

from datetime import datetime
import html
import json
import os

from models.doctor import SHIFT_DAY, SHIFT_NIGHT
from models.hospital_config import HospitalConfig

WEEKDAY_NAMES_CZ = (
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
)


class ConfigLoader:
    """Provides static methods for loading/saving configurations and exporting schedules."""

    @staticmethod
    def load_from_file(file_path):
        """Load a HospitalConfig from a UTF-8 JSON file, raising clear Czech errors."""
        if not file_path or not os.path.isfile(file_path):
            raise FileNotFoundError("Konfigurační soubor nebyl nalezen: " + str(file_path))

        try:
            with open(file_path, "r", encoding="utf-8") as input_file:
                raw_data = json.load(input_file)
        except json.JSONDecodeError as e:
            raise ValueError("Neplatný formát JSON v konfiguračním souboru: " + str(e))
        except Exception as e:
            raise ValueError("Nepodařilo se načíst konfigurační soubor: " + str(e))

        try:
            return HospitalConfig.from_dict(raw_data)
        except Exception as e:
            raise ValueError("Neplatná struktura konfigurace nemocnice: " + str(e))

    @staticmethod
    def save_to_file(config, file_path):
        """Save a HospitalConfig instance to a UTF-8 JSON file and return True."""
        if not file_path:
            raise ValueError("Cesta k výstupnímu souboru nesmí být prázdná.")

        parent_dir = os.path.dirname(os.path.abspath(file_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        payload = config.to_dict()
        with open(file_path, "w", encoding="utf-8") as output_file:
            json.dump(payload, output_file, indent=2, ensure_ascii=False)
            output_file.write("\n")
        return True

    @staticmethod
    def export_results_to_json(config, results, output_path):
        """Export configuration summary and found ScheduleResult list to UTF-8 JSON."""
        if not output_path:
            raise ValueError("Cesta k exportnímu JSON souboru nesmí být prázdná.")

        parent_dir = os.path.dirname(os.path.abspath(output_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        serialized_results = []
        for item in results:
            if hasattr(item, "to_dict"):
                serialized_results.append(item.to_dict())
            else:
                serialized_results.append(item)

        payload = {
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "hospital_name": config.hospital_name,
            "days_count": config.days_count,
            "start_weekday": config.start_weekday,
            "search_mode": config.search_mode,
            "results_count": len(serialized_results),
            "results": serialized_results,
        }

        with open(output_path, "w", encoding="utf-8") as output_file:
            json.dump(payload, output_file, indent=2, ensure_ascii=False)
            output_file.write("\n")
        return True

    @staticmethod
    def export_results_to_html(config, results, output_path):
        """Export a printable standalone Czech HTML schedule report for doctors."""
        if not output_path:
            raise ValueError("Cesta k exportnímu HTML souboru nesmí být prázdná.")

        parent_dir = os.path.dirname(os.path.abspath(output_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        exported_at = datetime.now().strftime("%d. %m. %Y %H:%M:%S")
        safe_hospital = html.escape(config.hospital_name)
        start_day_name = WEEKDAY_NAMES_CZ[config.start_weekday % 7]

        parts = []
        parts.append("<!DOCTYPE html>")
        parts.append("<html lang=\"cs\">")
        parts.append("<head>")
        parts.append("  <meta charset=\"utf-8\">")
        parts.append("  <title>Rozpis směn – " + safe_hospital + "</title>")
        parts.append("  <style>")
        parts.append("    body { font-family: 'Segoe UI', Arial, sans-serif; margin: 28px; color: #1f2937; background: #ffffff; }")
        parts.append("    h1 { color: #0f4c81; margin-bottom: 6px; }")
        parts.append("    h2 { color: #1e3a5f; margin-top: 28px; border-bottom: 2px solid #cbd5e1; padding-bottom: 4px; }")
        parts.append("    h3 { color: #334155; margin-top: 18px; margin-bottom: 8px; }")
        parts.append("    .meta { color: #475569; margin-bottom: 20px; font-size: 14px; }")
        parts.append("    table { width: 100%; border-collapse: collapse; margin-bottom: 18px; font-size: 14px; }")
        parts.append("    th, td { border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }")
        parts.append("    th { background-color: #e2e8f0; font-weight: 600; }")
        parts.append("    tr.weekend td { background-color: #f1f5f9; }")
        parts.append("    .num { text-align: right; }")
        parts.append("    .empty { padding: 14px; background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }")
        parts.append("    .variant { page-break-inside: avoid; margin-bottom: 32px; }")
        parts.append("    @media print { body { margin: 12px; } }")
        parts.append("  </style>")
        parts.append("</head>")
        parts.append("<body>")
        parts.append("  <h1>Rozpis služeb – " + safe_hospital + "</h1>")
        parts.append(
            "  <div class=\"meta\">"
            + "Délka období: <strong>" + str(config.days_count) + " dnů</strong> | "
            + "Začátek: <strong>" + html.escape(start_day_name) + "</strong> | "
            + "Nalezených variant: <strong>" + str(len(results)) + "</strong> | "
            + "Vytvořeno: " + html.escape(exported_at)
            + "</div>"
        )

        if not results:
            parts.append("  <div class=\"empty\">Nebyly nalezeny žádné platné rozpisy směn.</div>")
        else:
            for index, result in enumerate(results, start=1):
                parts.append(ConfigLoader._render_result_section(config, result, index))

        parts.append("</body>")
        parts.append("</html>")

        html_content = "\n".join(parts) + "\n"
        with open(output_path, "w", encoding="utf-8") as output_file:
            output_file.write(html_content)
        return True

    @staticmethod
    def _render_result_section(config, result, variant_number):
        """Render one ScheduleResult variant into an HTML section string."""
        if isinstance(result, dict):
            assignments = result.get("assignments", [])
            preference_score = result.get("preference_score", 0)
            doctor_counts = result.get("doctor_counts", {})
        else:
            assignments = result.assignments
            preference_score = result.preference_score
            doctor_counts = result.doctor_counts

        lines = []
        lines.append("  <section class=\"variant\">")
        lines.append(
            "    <h2>Varianta rozpisu #"
            + str(variant_number)
            + " (Skóre preferencí: "
            + str(preference_score)
            + ")</h2>"
        )
        lines.append("    <h3>Kalendář směn</h3>")
        lines.append("    <table>")
        lines.append("      <thead>")
        lines.append("        <tr>")
        lines.append("          <th>Den</th>")
        lines.append("          <th>Den v týdnu</th>")
        lines.append("          <th>Denní směna (12h)</th>")
        lines.append("          <th>Noční směna (12h)</th>")
        lines.append("        </tr>")
        lines.append("      </thead>")
        lines.append("      <tbody>")

        for day_index, day_entry in enumerate(assignments):
            weekday_index = config.get_weekday(day_index)
            weekday_name = WEEKDAY_NAMES_CZ[weekday_index]
            row_class = " class=\"weekend\"" if weekday_index >= 5 else ""

            day_doctors = day_entry.get(SHIFT_DAY, [])
            night_doctors = day_entry.get(SHIFT_NIGHT, [])
            day_text = ", ".join(day_doctors) if day_doctors else "–"
            night_text = ", ".join(night_doctors) if night_doctors else "–"

            lines.append("        <tr" + row_class + ">")
            lines.append("          <td>Den " + str(day_index + 1) + "</td>")
            lines.append("          <td>" + html.escape(weekday_name) + "</td>")
            lines.append("          <td>" + html.escape(day_text) + "</td>")
            lines.append("          <td>" + html.escape(night_text) + "</td>")
            lines.append("        </tr>")

        lines.append("      </tbody>")
        lines.append("    </table>")

        lines.append("    <h3>Souhrn směn podle lékařů</h3>")
        lines.append("    <table>")
        lines.append("      <thead>")
        lines.append("        <tr>")
        lines.append("          <th>Lékař</th>")
        lines.append("          <th>Atestace</th>")
        lines.append("          <th class=\"num\">Denní směny</th>")
        lines.append("          <th class=\"num\">Noční směny</th>")
        lines.append("          <th class=\"num\">Celkem směn</th>")
        lines.append("        </tr>")
        lines.append("      </thead>")
        lines.append("      <tbody>")

        # Keep configured doctor order first, then include any extra names found in counts.
        seen_names = []
        for doctor in config.doctors:
            seen_names.append(doctor.name)
            counts = ConfigLoader._extract_counts(doctor.name, assignments, doctor_counts)
            quals_text = ", ".join(doctor.qualifications) if doctor.qualifications else "–"
            lines.append("        <tr>")
            lines.append("          <td>" + html.escape(doctor.name) + "</td>")
            lines.append("          <td>" + html.escape(quals_text) + "</td>")
            lines.append("          <td class=\"num\">" + str(counts[SHIFT_DAY]) + "</td>")
            lines.append("          <td class=\"num\">" + str(counts[SHIFT_NIGHT]) + "</td>")
            lines.append("          <td class=\"num\"><strong>" + str(counts["TOTAL"]) + "</strong></td>")
            lines.append("        </tr>")

        for extra_name in sorted(doctor_counts.keys()):
            if extra_name not in seen_names:
                counts = ConfigLoader._extract_counts(extra_name, assignments, doctor_counts)
                lines.append("        <tr>")
                lines.append("          <td>" + html.escape(extra_name) + "</td>")
                lines.append("          <td>–</td>")
                lines.append("          <td class=\"num\">" + str(counts[SHIFT_DAY]) + "</td>")
                lines.append("          <td class=\"num\">" + str(counts[SHIFT_NIGHT]) + "</td>")
                lines.append("          <td class=\"num\"><strong>" + str(counts["TOTAL"]) + "</strong></td>")
                lines.append("        </tr>")

        lines.append("      </tbody>")
        lines.append("    </table>")
        lines.append("  </section>")
        return "\n".join(lines)

    @staticmethod
    def _extract_counts(doctor_name, assignments, doctor_counts):
        """Return DAY, NIGHT, TOTAL shift counts for doctor_name."""
        if doctor_name in doctor_counts:
            entry = doctor_counts[doctor_name]
            if isinstance(entry, dict):
                day_count = int(entry.get(SHIFT_DAY, 0))
                night_count = int(entry.get(SHIFT_NIGHT, 0))
                total_count = int(entry.get("TOTAL", day_count + night_count))
                return {SHIFT_DAY: day_count, SHIFT_NIGHT: night_count, "TOTAL": total_count}

        # Fallback: compute directly from assignments if counts were not precomputed.
        day_count = 0
        night_count = 0
        for day_entry in assignments:
            if doctor_name in day_entry.get(SHIFT_DAY, []):
                day_count += 1
            if doctor_name in day_entry.get(SHIFT_NIGHT, []):
                night_count += 1
        return {
            SHIFT_DAY: day_count,
            SHIFT_NIGHT: night_count,
            "TOTAL": day_count + night_count,
        }
