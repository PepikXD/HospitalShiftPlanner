"""Persistent storage for doctor profiles and remembered weekly availability patterns."""

from datetime import datetime
import json
import os

from models.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT, STATE_AVAILABLE


class DoctorProfileStore:
    """Persists doctor constraints and recurring weekly availability across scheduling runs."""

    def __init__(self, file_path=None):
        """Initialize the store, defaulting to <project_root>/data/doctor_profiles.json."""
        if file_path is None:
            utils_dir = os.path.dirname(os.path.abspath(__file__))
            src_dir = os.path.dirname(utils_dir)
            project_root = os.path.dirname(src_dir)
            self.file_path = os.path.join(project_root, "data", "doctor_profiles.json")
        else:
            self.file_path = os.path.abspath(file_path)

    def _read_store(self):
        """Load the JSON profile dictionary from disk, returning empty structure if missing."""
        if not os.path.isfile(self.file_path):
            return {"profiles": {}}

        try:
            with open(self.file_path, "r", encoding="utf-8") as input_file:
                content = input_file.read()
        except Exception as e:
            raise ValueError("Nepodařilo se přečíst paměť profilů lékařů: " + str(e))

        if not content.strip():
            return {"profiles": {}}

        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError("Poškozený JSON soubor s profily lékařů: " + str(e))

        if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
            return {"profiles": {}}
        return data

    def _write_store(self, data):
        """Atomically save the profile dictionary to disk in UTF-8 JSON format."""
        parent_dir = os.path.dirname(self.file_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        temp_path = self.file_path + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as output_file:
            json.dump(data, output_file, indent=2, ensure_ascii=False)
            output_file.write("\n")
        os.replace(temp_path, self.file_path)

    def _build_weekly_pattern(self, schedule_grid, start_weekday):
        """Build a 7-day Monday..Sunday pattern from the doctor's schedule_grid."""
        pattern = []
        for _ in range(7):
            pattern.append({
                SHIFT_DAY: STATE_AVAILABLE,
                SHIFT_NIGHT: STATE_AVAILABLE,
            })

        start = int(start_weekday) % 7
        for day_index, slot in enumerate(schedule_grid):
            weekday = (start + day_index) % 7
            pattern[weekday] = {
                SHIFT_DAY: slot.get(SHIFT_DAY, STATE_AVAILABLE),
                SHIFT_NIGHT: slot.get(SHIFT_NIGHT, STATE_AVAILABLE),
            }
        return pattern

    def _build_profile_entry(self, doctor, start_weekday):
        """Convert a Doctor object into a storable profile dictionary."""
        doctor_dict = doctor.to_dict()
        weekly_pattern = self._build_weekly_pattern(doctor_dict["schedule_grid"], start_weekday)
        return {
            "name": doctor_dict["name"],
            "qualifications": doctor_dict["qualifications"],
            "min_shifts_total": doctor_dict["min_shifts_total"],
            "max_shifts_total": doctor_dict["max_shifts_total"],
            "min_shifts_per_week": doctor_dict["min_shifts_per_week"],
            "max_shifts_per_week": doctor_dict["max_shifts_per_week"],
            "min_day_shifts_per_week": doctor_dict["min_day_shifts_per_week"],
            "min_night_shifts_per_week": doctor_dict["min_night_shifts_per_week"],
            "max_consecutive_days": doctor_dict["max_consecutive_days"],
            "max_consecutive_nights": doctor_dict["max_consecutive_nights"],
            "weekly_pattern": weekly_pattern,
            "last_submitted_grid": doctor_dict["schedule_grid"],
            "last_start_weekday": int(start_weekday) % 7,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }

    def save_doctor_profile(self, doctor, start_weekday=0):
        """Save or update one doctor's constraints and availability memory."""
        if not doctor.name:
            raise ValueError("Nelze uložit profil lékaře bez jména.")

        data = self._read_store()
        data["profiles"][doctor.name] = self._build_profile_entry(doctor, start_weekday)
        self._write_store(data)

    def save_all_profiles_from_config(self, config):
        """Save profiles for every doctor in config and return the count saved."""
        data = self._read_store()
        saved_count = 0
        for doctor in config.doctors:
            if doctor.name:
                data["profiles"][doctor.name] = self._build_profile_entry(
                    doctor,
                    config.start_weekday,
                )
                saved_count += 1
        self._write_store(data)
        return saved_count

    def _find_profile_entry(self, profiles, name):
        """Look up a profile dictionary by exact or whitespace-trimmed name."""
        if not name:
            return None
        if name in profiles:
            return profiles[name]
        trimmed = str(name).strip()
        if trimmed in profiles:
            return profiles[trimmed]
        for key in profiles:
            if key.strip() == trimmed:
                return profiles[key]
        return None

    def _build_grid_for_period(self, profile, days_count, start_weekday):
        """Reconstruct a schedule_grid of length days_count from a stored profile."""
        target_days = int(days_count)
        start = int(start_weekday) % 7
        last_grid = profile.get("last_submitted_grid", [])
        last_start = profile.get("last_start_weekday")

        # Reuse exact last grid only when both period length and start weekday match.
        if (
            isinstance(last_grid, list)
            and len(last_grid) == target_days
            and last_start is not None
            and int(last_start) % 7 == start
        ):
            copied_grid = []
            for slot in last_grid:
                copied_grid.append({
                    SHIFT_DAY: slot.get(SHIFT_DAY, STATE_AVAILABLE),
                    SHIFT_NIGHT: slot.get(SHIFT_NIGHT, STATE_AVAILABLE),
                })
            return copied_grid

        # Map the remembered Monday..Sunday weekly pattern onto the requested period.
        raw_pattern = profile.get("weekly_pattern", [])
        pattern = []
        for idx in range(7):
            if idx < len(raw_pattern) and isinstance(raw_pattern[idx], dict):
                pattern.append({
                    SHIFT_DAY: raw_pattern[idx].get(SHIFT_DAY, STATE_AVAILABLE),
                    SHIFT_NIGHT: raw_pattern[idx].get(SHIFT_NIGHT, STATE_AVAILABLE),
                })
            else:
                pattern.append({
                    SHIFT_DAY: STATE_AVAILABLE,
                    SHIFT_NIGHT: STATE_AVAILABLE,
                })

        rebuilt_grid = []
        for day_index in range(target_days):
            weekday = (start + day_index) % 7
            slot = pattern[weekday]
            rebuilt_grid.append({
                SHIFT_DAY: slot[SHIFT_DAY],
                SHIFT_NIGHT: slot[SHIFT_NIGHT],
            })
        return rebuilt_grid

    def load_doctor_for_period(self, name, days_count, start_weekday=0):
        """Load a Doctor pre-populated for a new period, or return None if not saved."""
        data = self._read_store()
        profile = self._find_profile_entry(data["profiles"], name)
        if profile is None:
            return None

        schedule_grid = self._build_grid_for_period(profile, days_count, start_weekday)
        return Doctor(
            name=profile.get("name", name),
            qualifications=profile.get("qualifications", []),
            min_shifts_total=profile.get("min_shifts_total", 0),
            max_shifts_total=profile.get("max_shifts_total"),
            min_shifts_per_week=profile.get("min_shifts_per_week", 0),
            max_shifts_per_week=profile.get("max_shifts_per_week"),
            min_day_shifts_per_week=profile.get("min_day_shifts_per_week", 0),
            min_night_shifts_per_week=profile.get("min_night_shifts_per_week", 0),
            max_consecutive_days=profile.get("max_consecutive_days"),
            max_consecutive_nights=profile.get("max_consecutive_nights"),
            schedule_grid=schedule_grid,
        )

    def list_saved_doctor_names(self):
        """Return a sorted list of all saved doctor names."""
        data = self._read_store()
        return sorted(list(data["profiles"].keys()))

    def delete_doctor_profile(self, name):
        """Delete a stored doctor profile by name and return True if removed."""
        data = self._read_store()
        if name in data["profiles"]:
            del data["profiles"][name]
            self._write_store(data)
            return True
        return False

    def apply_remembered_profiles(self, config):
        """Preload saved availability and limits onto matching doctors in config."""
        data = self._read_store()
        profiles = data["profiles"]
        preloaded_count = 0

        for doctor in config.doctors:
            profile = self._find_profile_entry(profiles, doctor.name)
            if profile is None:
                continue

            rebuilt_grid = self._build_grid_for_period(
                profile,
                config.days_count,
                config.start_weekday,
            )
            doctor.qualifications = list(profile.get("qualifications", []))
            doctor.min_shifts_total = int(profile.get("min_shifts_total", 0))
            doctor.max_shifts_total = profile.get("max_shifts_total")
            doctor.min_shifts_per_week = int(profile.get("min_shifts_per_week", 0))
            doctor.max_shifts_per_week = profile.get("max_shifts_per_week")
            doctor.min_day_shifts_per_week = int(profile.get("min_day_shifts_per_week", 0))
            doctor.min_night_shifts_per_week = int(profile.get("min_night_shifts_per_week", 0))
            doctor.max_consecutive_days = profile.get("max_consecutive_days")
            doctor.max_consecutive_nights = profile.get("max_consecutive_nights")
            doctor.schedule_grid = rebuilt_grid
            doctor.ensure_days(config.days_count)
            preloaded_count += 1

        return preloaded_count
