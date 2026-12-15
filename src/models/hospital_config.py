"""Hospital configuration, pair rules, and qualification requirement models."""

from models.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT

MODE_UNLIMITED = "UNLIMITED"
MODE_LIMIT = "LIMIT"
MODE_TIMEOUT = "TIMEOUT"
VALID_SEARCH_MODES = (MODE_UNLIMITED, MODE_LIMIT, MODE_TIMEOUT)

RULE_NEVER_TOGETHER = "NEVER_TOGETHER"
RULE_TOGETHER_WITH_ANY = "TOGETHER_WITH_ANY"
VALID_RULE_TYPES = (RULE_NEVER_TOGETHER, RULE_TOGETHER_WITH_ANY)

SCOPE_ALWAYS = "ALWAYS"
SCOPE_WEEKDAYS = "WEEKDAYS"
SCOPE_WEEKENDS = "WEEKENDS"
VALID_DAY_SCOPES = (SCOPE_ALWAYS, SCOPE_WEEKDAYS, SCOPE_WEEKENDS)

VALID_SHIFT_SCOPES = ("ALL", SHIFT_DAY, SHIFT_NIGHT)


class PairRule:
    """Represents a pairing constraint between doctors on a shift."""

    def __init__(self, rule_type, doctor_a, target_doctors, day_scope="ALWAYS"):
        """Initialize a PairRule and validate rule_type and day_scope."""
        normalized_type = str(rule_type).strip().upper()
        if normalized_type not in VALID_RULE_TYPES:
            raise ValueError("Neplatný typ párového pravidla: " + str(rule_type))

        normalized_scope = str(day_scope).strip().upper()
        if normalized_scope not in VALID_DAY_SCOPES:
            raise ValueError("Neplatný rozsah dnů pravidla: " + str(day_scope))

        self.rule_type = normalized_type
        self.doctor_a = str(doctor_a).strip() if doctor_a is not None else ""
        self.target_doctors = self._normalize_targets(target_doctors)
        self.day_scope = normalized_scope

    def _normalize_targets(self, target_doctors):
        """Convert target_doctors into a clean list of stripped doctor names."""
        result = []
        if target_doctors is None:
            return result
        if isinstance(target_doctors, str):
            text = target_doctors.strip()
            if text:
                result.append(text)
            return result
        for item in target_doctors:
            text = str(item).strip()
            if text:
                result.append(text)
        return result

    def applies_on_weekday(self, weekday_index):
        """Return True if this rule applies on weekday_index (0=Monday .. 6=Sunday)."""
        weekday = int(weekday_index) % 7
        if self.day_scope == SCOPE_ALWAYS:
            return True
        if self.day_scope == SCOPE_WEEKDAYS:
            return 0 <= weekday <= 4
        if self.day_scope == SCOPE_WEEKENDS:
            return weekday >= 5
        return False

    def to_dict(self):
        """Serialize this PairRule to a plain dictionary."""
        return {
            "rule_type": self.rule_type,
            "doctor_a": self.doctor_a,
            "target_doctors": list(self.target_doctors),
            "day_scope": self.day_scope,
        }

    @classmethod
    def from_dict(cls, data):
        """Create a PairRule instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Data párového pravidla musí být slovník.")

        rule_type = data.get("rule_type")
        if rule_type is None:
            raise ValueError("Párové pravidlo musí obsahovat pole 'rule_type'.")

        doctor_a = data.get("doctor_a")
        if doctor_a is None or str(doctor_a).strip() == "":
            raise ValueError("Párové pravidlo musí obsahovat pole 'doctor_a'.")

        # Support both target_doctors list and friendly single doctor_b key.
        targets = data.get("target_doctors")
        if targets is None and "doctor_b" in data:
            targets = [data["doctor_b"]]

        day_scope = data.get("day_scope", SCOPE_ALWAYS)
        return cls(
            rule_type=rule_type,
            doctor_a=doctor_a,
            target_doctors=targets,
            day_scope=day_scope,
        )


class QualificationRequirement:
    """Represents a minimum number of doctors with a given qualification per shift."""

    def __init__(self, qualification, min_count=1, shift_scope="ALL"):
        """Initialize a QualificationRequirement and validate its shift scope."""
        self.qualification = str(qualification).strip() if qualification is not None else ""
        self.min_count = int(min_count)
        if self.min_count < 0:
            raise ValueError("Minimální počet lékařů s atestací nesmí být záporný.")

        normalized_scope = str(shift_scope).strip().upper()
        if normalized_scope not in VALID_SHIFT_SCOPES:
            raise ValueError("Neplatný rozsah směn pro atestaci: " + str(shift_scope))
        self.shift_scope = normalized_scope

    def applies_to_shift(self, shift_type):
        """Return True if this requirement applies to the given shift type."""
        if self.shift_scope == "ALL":
            return True
        return self.shift_scope == str(shift_type).strip().upper()

    def to_dict(self):
        """Serialize this QualificationRequirement to a plain dictionary."""
        return {
            "qualification": self.qualification,
            "min_count": self.min_count,
            "shift_scope": self.shift_scope,
        }

    @classmethod
    def from_dict(cls, data):
        """Create a QualificationRequirement instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Požadavek na atestaci musí být slovník.")

        qual = data.get("qualification")
        if qual is None or str(qual).strip() == "":
            raise ValueError("Požadavek na atestaci musí obsahovat název atestace.")

        return cls(
            qualification=qual,
            min_count=data.get("min_count", 1),
            shift_scope=data.get("shift_scope", "ALL"),
        )


class HospitalConfig:
    """Complete scheduling problem configuration and solver parameters."""

    def __init__(
        self,
        hospital_name="Nemocniční oddělení",
        days_count=7,
        start_weekday=0,
        weekday_day_doctors=1,
        weekend_day_doctors=1,
        weekday_night_doctors=1,
        weekend_night_doctors=1,
        daily_demand_overrides=None,
        max_one_shift_per_day=True,
        forbid_day_after_night=True,
        doctors=None,
        qualification_requirements=None,
        pair_rules=None,
        worker_count=4,
        search_mode=MODE_LIMIT,
        solution_limit=10,
        timeout_seconds=10.0,
    ):
        """Initialize HospitalConfig and align every doctor's grid to days_count."""
        self.hospital_name = str(hospital_name) if hospital_name is not None else "Nemocniční oddělení"
        self.days_count = int(days_count)
        self.start_weekday = int(start_weekday) % 7

        self.weekday_day_doctors = int(weekday_day_doctors)
        self.weekend_day_doctors = int(weekend_day_doctors)
        self.weekday_night_doctors = int(weekday_night_doctors)
        self.weekend_night_doctors = int(weekend_night_doctors)
        self.daily_demand_overrides = self._normalize_overrides(daily_demand_overrides)

        self.max_one_shift_per_day = bool(max_one_shift_per_day)
        self.forbid_day_after_night = bool(forbid_day_after_night)

        self.doctors = self._normalize_doctors(doctors)
        self.qualification_requirements = self._normalize_qual_reqs(qualification_requirements)
        self.pair_rules = self._normalize_pair_rules(pair_rules)

        self.worker_count = int(worker_count)
        if self.worker_count < 1:
            self.worker_count = 1

        normalized_mode = str(search_mode).strip().upper()
        if normalized_mode not in VALID_SEARCH_MODES:
            raise ValueError("Neplatný režim vyhledávání: " + str(search_mode))
        self.search_mode = normalized_mode

        self.solution_limit = int(solution_limit)
        self.timeout_seconds = float(timeout_seconds)

        # Ensure every doctor's availability grid matches the configured period length.
        if self.days_count >= 0:
            for doctor in self.doctors:
                doctor.ensure_days(self.days_count)

    def _normalize_overrides(self, overrides):
        """Convert daily_demand_overrides into a clean dictionary keyed by str(day_index)."""
        result = {}
        if overrides is None:
            return result
        if not isinstance(overrides, dict):
            raise ValueError("Pole daily_demand_overrides musí být slovník.")
        for key in overrides:
            day_key = str(key).strip()
            entry = overrides[key]
            if not isinstance(entry, dict):
                raise ValueError("Položka v daily_demand_overrides musí být slovník.")
            cleaned_entry = {}
            if SHIFT_DAY in entry and entry[SHIFT_DAY] is not None:
                cleaned_entry[SHIFT_DAY] = int(entry[SHIFT_DAY])
            elif "day" in entry and entry["day"] is not None:
                cleaned_entry[SHIFT_DAY] = int(entry["day"])
            if SHIFT_NIGHT in entry and entry[SHIFT_NIGHT] is not None:
                cleaned_entry[SHIFT_NIGHT] = int(entry[SHIFT_NIGHT])
            elif "night" in entry and entry["night"] is not None:
                cleaned_entry[SHIFT_NIGHT] = int(entry["night"])
            result[day_key] = cleaned_entry
        return result

    def _normalize_doctors(self, doctors):
        """Normalize doctors list, converting dict entries via Doctor.from_dict."""
        result = []
        if doctors is None:
            return result
        for item in doctors:
            if isinstance(item, Doctor):
                result.append(item)
            elif isinstance(item, dict):
                result.append(Doctor.from_dict(item))
            else:
                raise ValueError("Položka v seznamu lékařů musí být Doctor nebo slovník.")
        return result

    def _normalize_qual_reqs(self, reqs):
        """Normalize qualification requirements list."""
        result = []
        if reqs is None:
            return result
        for item in reqs:
            if isinstance(item, QualificationRequirement):
                result.append(item)
            elif isinstance(item, dict):
                result.append(QualificationRequirement.from_dict(item))
            else:
                raise ValueError("Položka požadavku na atestaci musí být QualificationRequirement nebo slovník.")
        return result

    def _normalize_pair_rules(self, rules):
        """Normalize pair rules list."""
        result = []
        if rules is None:
            return result
        for item in rules:
            if isinstance(item, PairRule):
                result.append(item)
            elif isinstance(item, dict):
                result.append(PairRule.from_dict(item))
            else:
                raise ValueError("Položka párového pravidla musí být PairRule nebo slovník.")
        return result

    def get_weekday(self, day_index):
        """Return weekday index (0=Monday .. 6=Sunday) for the given day_index."""
        return (self.start_weekday + int(day_index)) % 7

    def is_weekend(self, day_index):
        """Return True if day_index falls on Saturday (5) or Sunday (6)."""
        return self.get_weekday(day_index) >= 5

    def get_required_doctors(self, day_index, shift_type):
        """Return required doctor count for day_index and shift_type, checking overrides first."""
        shift_key = str(shift_type).strip().upper()
        if shift_key not in (SHIFT_DAY, SHIFT_NIGHT):
            raise ValueError("Neplatný typ směny: " + str(shift_type))

        # Check both str and int keys so direct in-memory edits also work safely.
        override = None
        str_key = str(day_index)
        if str_key in self.daily_demand_overrides:
            override = self.daily_demand_overrides[str_key]
        elif day_index in self.daily_demand_overrides:
            override = self.daily_demand_overrides[day_index]

        if isinstance(override, dict):
            if shift_key in override and override[shift_key] is not None:
                return int(override[shift_key])
            lower_key = shift_key.lower()
            if lower_key in override and override[lower_key] is not None:
                return int(override[lower_key])

        if self.is_weekend(day_index):
            if shift_key == SHIFT_DAY:
                return self.weekend_day_doctors
            return self.weekend_night_doctors

        if shift_key == SHIFT_DAY:
            return self.weekday_day_doctors
        return self.weekday_night_doctors

    def get_doctor_by_name(self, name):
        """Find and return a Doctor by name, or None if not found."""
        if name is None:
            return None
        for doctor in self.doctors:
            if doctor.name == name:
                return doctor
        trimmed = str(name).strip()
        for doctor in self.doctors:
            if doctor.name.strip() == trimmed:
                return doctor
        return None

    def to_dict(self):
        """Serialize this HospitalConfig into a JSON-compatible dictionary."""
        doctors_data = []
        for doctor in self.doctors:
            doctors_data.append(doctor.to_dict())

        qual_data = []
        for req in self.qualification_requirements:
            qual_data.append(req.to_dict())

        pair_data = []
        for rule in self.pair_rules:
            pair_data.append(rule.to_dict())

        overrides_data = {}
        for key in self.daily_demand_overrides:
            entry = self.daily_demand_overrides[key]
            overrides_data[str(key)] = dict(entry)

        return {
            "hospital_name": self.hospital_name,
            "days_count": self.days_count,
            "start_weekday": self.start_weekday,
            "weekday_day_doctors": self.weekday_day_doctors,
            "weekend_day_doctors": self.weekend_day_doctors,
            "weekday_night_doctors": self.weekday_night_doctors,
            "weekend_night_doctors": self.weekend_night_doctors,
            "daily_demand_overrides": overrides_data,
            "max_one_shift_per_day": self.max_one_shift_per_day,
            "forbid_day_after_night": self.forbid_day_after_night,
            "doctors": doctors_data,
            "qualification_requirements": qual_data,
            "pair_rules": pair_data,
            "worker_count": self.worker_count,
            "search_mode": self.search_mode,
            "solution_limit": self.solution_limit,
            "timeout_seconds": self.timeout_seconds,
        }

    @classmethod
    def from_dict(cls, data):
        """Build a HospitalConfig instance from a dictionary, accepting friendly JSON aliases."""
        if not isinstance(data, dict):
            raise ValueError("Konfigurace nemocnice musí být JSON objekt (slovník).")

        hospital_name = data.get("hospital_name")
        if hospital_name is None:
            hospital_name = data.get("name", data.get("department_name", "Nemocniční oddělení"))

        days_count = data.get("days_count")
        if days_count is None:
            days_count = data.get("days", data.get("period_days", 7))

        start_weekday = cls._parse_start_weekday(data.get("start_weekday", 0))

        weekday_day = data.get("weekday_day_doctors", data.get("day_doctors", 1))
        weekend_day = data.get("weekend_day_doctors", data.get("day_doctors", weekday_day))
        weekday_night = data.get("weekday_night_doctors", data.get("night_doctors", 1))
        weekend_night = data.get("weekend_night_doctors", data.get("night_doctors", weekday_night))

        overrides = data.get("daily_demand_overrides")
        if overrides is None:
            overrides = data.get("demand_overrides")

        worker_count = data.get("worker_count")
        if worker_count is None:
            worker_count = data.get("workers", data.get("num_workers", 4))

        search_mode = data.get("search_mode", data.get("mode", MODE_LIMIT))
        solution_limit = data.get("solution_limit", data.get("limit", 10))
        timeout_seconds = data.get("timeout_seconds", data.get("timeout", 10.0))

        return cls(
            hospital_name=hospital_name,
            days_count=days_count,
            start_weekday=start_weekday,
            weekday_day_doctors=weekday_day,
            weekend_day_doctors=weekend_day,
            weekday_night_doctors=weekday_night,
            weekend_night_doctors=weekend_night,
            daily_demand_overrides=overrides,
            max_one_shift_per_day=data.get("max_one_shift_per_day", True),
            forbid_day_after_night=data.get("forbid_day_after_night", True),
            doctors=data.get("doctors"),
            qualification_requirements=data.get("qualification_requirements"),
            pair_rules=data.get("pair_rules"),
            worker_count=worker_count,
            search_mode=search_mode,
            solution_limit=solution_limit,
            timeout_seconds=timeout_seconds,
        )

    @staticmethod
    def _parse_start_weekday(value):
        """Parse start_weekday from an integer 0..6 or Czech/English weekday name."""
        if isinstance(value, int) and not isinstance(value, bool):
            return value % 7
        text = str(value).strip().lower()
        name_map = {
            "0": 0, "po": 0, "pondělí": 0, "pondeli": 0, "mon": 0, "monday": 0,
            "1": 1, "út": 1, "ut": 1, "úterý": 1, "utery": 1, "tue": 1, "tuesday": 1,
            "2": 2, "st": 2, "středa": 2, "streda": 2, "wed": 2, "wednesday": 2,
            "3": 3, "čt": 3, "ct": 3, "čtvrtek": 3, "ctvrtek": 3, "thu": 3, "thursday": 3,
            "4": 4, "pá": 4, "pa": 4, "pátek": 4, "patek": 4, "fri": 4, "friday": 4,
            "5": 5, "so": 5, "sobota": 5, "sat": 5, "saturday": 5,
            "6": 6, "ne": 6, "neděle": 6, "nedele": 6, "sun": 6, "sunday": 6,
        }
        if text in name_map:
            return name_map[text]
        return int(value) % 7
