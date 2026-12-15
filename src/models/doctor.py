"""Doctor data model and shift availability constants."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"

STATE_AVAILABLE = "AVAILABLE"
STATE_UNAVAILABLE = "UNAVAILABLE"
STATE_PREFERRED = "PREFERRED"

VALID_SHIFTS = (SHIFT_DAY, SHIFT_NIGHT)
VALID_STATES = (STATE_AVAILABLE, STATE_UNAVAILABLE, STATE_PREFERRED)


class Doctor:
    """Represents a single doctor, their shift constraints, and availability grid."""

    def __init__(
        self,
        name,
        qualifications=None,
        min_shifts_total=0,
        max_shifts_total=None,
        min_shifts_per_week=0,
        max_shifts_per_week=None,
        min_day_shifts_per_week=0,
        min_night_shifts_per_week=0,
        max_consecutive_days=None,
        max_consecutive_nights=None,
        schedule_grid=None,
    ):
        """Initialize a Doctor instance with constraints and optional schedule grid."""
        self.name = str(name).strip() if name is not None else ""
        self.qualifications = self._normalize_qualifications(qualifications)

        self.min_shifts_total = self._parse_int(min_shifts_total, 0)
        self.max_shifts_total = self._parse_optional_int(max_shifts_total)
        self.min_shifts_per_week = self._parse_int(min_shifts_per_week, 0)
        self.max_shifts_per_week = self._parse_optional_int(max_shifts_per_week)
        self.min_day_shifts_per_week = self._parse_int(min_day_shifts_per_week, 0)
        self.min_night_shifts_per_week = self._parse_int(min_night_shifts_per_week, 0)
        self.max_consecutive_days = self._parse_optional_int(max_consecutive_days)
        self.max_consecutive_nights = self._parse_optional_int(max_consecutive_nights)

        self.schedule_grid = self._copy_schedule_grid(schedule_grid)

    def _normalize_qualifications(self, qualifications):
        """Convert qualifications input to a clean list of non-empty strings."""
        result = []
        if qualifications is None:
            return result
        for item in qualifications:
            text = str(item).strip()
            if text:
                result.append(text)
        return result

    def _parse_int(self, value, default_value):
        """Parse an integer value, falling back to default_value when None or empty."""
        if value is None or value == "":
            return default_value
        return int(value)

    def _parse_optional_int(self, value):
        """Parse an optional integer limit, returning None when unset."""
        if value is None or value == "":
            return None
        return int(value)

    def _normalize_state(self, state):
        """Validate and normalize a slot availability state string."""
        if state is None:
            return STATE_AVAILABLE
        normalized = str(state).strip().upper()
        if normalized not in VALID_STATES:
            raise ValueError("Neplatný stav dostupnosti směny: " + str(state))
        return normalized

    def _copy_schedule_grid(self, schedule_grid):
        """Create a defensive, normalized copy of a schedule grid list."""
        copied = []
        if schedule_grid is None:
            return copied
        for day_entry in schedule_grid:
            if not isinstance(day_entry, dict):
                raise ValueError("Položka v rozvrhu dostupnosti lékaře musí být slovník.")
            day_state = self._normalize_state(day_entry.get(SHIFT_DAY, STATE_AVAILABLE))
            night_state = self._normalize_state(day_entry.get(SHIFT_NIGHT, STATE_AVAILABLE))
            copied.append({
                SHIFT_DAY: day_state,
                SHIFT_NIGHT: night_state,
            })
        return copied

    def ensure_days(self, days_count):
        """Pad or trim schedule_grid so its length matches days_count."""
        target_count = int(days_count)
        if target_count < 0:
            raise ValueError("Počet dnů nesmí být záporný.")

        # Pad missing days with default available slots for both shifts.
        while len(self.schedule_grid) < target_count:
            self.schedule_grid.append({
                SHIFT_DAY: STATE_AVAILABLE,
                SHIFT_NIGHT: STATE_AVAILABLE,
            })

        # Trim extra days when the planning period is shortened.
        if len(self.schedule_grid) > target_count:
            self.schedule_grid = self.schedule_grid[:target_count]

    def get_slot_state(self, day_index, shift_type):
        """Safely return the state of a doctor's slot, defaulting to AVAILABLE out of bounds."""
        shift_key = str(shift_type).strip().upper()
        if shift_key not in VALID_SHIFTS:
            raise ValueError("Neplatný typ směny: " + str(shift_type))

        index = int(day_index)
        if index < 0 or index >= len(self.schedule_grid):
            return STATE_AVAILABLE

        slot = self.schedule_grid[index]
        return slot.get(shift_key, STATE_AVAILABLE)

    def set_slot_state(self, day_index, shift_type, state):
        """Validate and set the availability state for a day and shift, padding if needed."""
        index = int(day_index)
        if index < 0:
            raise ValueError("Index dne nesmí být záporný.")

        shift_key = str(shift_type).strip().upper()
        if shift_key not in VALID_SHIFTS:
            raise ValueError("Neplatný typ směny: " + str(shift_type))

        state_key = str(state).strip().upper()
        if state_key not in VALID_STATES:
            raise ValueError("Neplatný stav dostupnosti: " + str(state))

        if index >= len(self.schedule_grid):
            self.ensure_days(index + 1)

        self.schedule_grid[index][shift_key] = state_key

    def has_qualification(self, qual_name):
        """Return True if the doctor holds qual_name (case-insensitive, whitespace-trimmed)."""
        if qual_name is None:
            return False
        target = str(qual_name).strip().lower()
        if not target:
            return False
        for qualification in self.qualifications:
            if str(qualification).strip().lower() == target:
                return True
        return False

    def to_dict(self):
        """Serialize this Doctor instance into a plain JSON-friendly dictionary."""
        copied_grid = []
        for day_entry in self.schedule_grid:
            copied_grid.append({
                SHIFT_DAY: day_entry.get(SHIFT_DAY, STATE_AVAILABLE),
                SHIFT_NIGHT: day_entry.get(SHIFT_NIGHT, STATE_AVAILABLE),
            })

        return {
            "name": self.name,
            "qualifications": list(self.qualifications),
            "min_shifts_total": self.min_shifts_total,
            "max_shifts_total": self.max_shifts_total,
            "min_shifts_per_week": self.min_shifts_per_week,
            "max_shifts_per_week": self.max_shifts_per_week,
            "min_day_shifts_per_week": self.min_day_shifts_per_week,
            "min_night_shifts_per_week": self.min_night_shifts_per_week,
            "max_consecutive_days": self.max_consecutive_days,
            "max_consecutive_nights": self.max_consecutive_nights,
            "schedule_grid": copied_grid,
        }

    @classmethod
    def from_dict(cls, data):
        """Create a Doctor instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Data lékaře musí být slovník.")

        raw_name = data.get("name")
        if raw_name is None or str(raw_name).strip() == "":
            raise ValueError("Lékař musí mít vyplněné jméno.")

        return cls(
            name=str(raw_name).strip(),
            qualifications=data.get("qualifications"),
            min_shifts_total=data.get("min_shifts_total", 0),
            max_shifts_total=data.get("max_shifts_total"),
            min_shifts_per_week=data.get("min_shifts_per_week", 0),
            max_shifts_per_week=data.get("max_shifts_per_week"),
            min_day_shifts_per_week=data.get("min_day_shifts_per_week", 0),
            min_night_shifts_per_week=data.get("min_night_shifts_per_week", 0),
            max_consecutive_days=data.get("max_consecutive_days"),
            max_consecutive_nights=data.get("max_consecutive_nights"),
            schedule_grid=data.get("schedule_grid"),
        )
