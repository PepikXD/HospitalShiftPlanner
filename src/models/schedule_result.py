"""Schedule result and solver engine status models."""

from models.doctor import SHIFT_DAY, SHIFT_NIGHT


class ScheduleResult:
    """Represents one complete valid shift schedule across the planning period."""

    def __init__(self, assignments, preference_score=0, doctor_counts=None):
        """Initialize ScheduleResult with per-day assignments and doctor shift counts."""
        self.assignments = self._copy_assignments(assignments)
        self.preference_score = int(preference_score)
        if doctor_counts is None:
            self.doctor_counts = self._compute_doctor_counts(self.assignments)
        else:
            self.doctor_counts = self._copy_doctor_counts(doctor_counts)

    def _copy_assignments(self, assignments):
        """Create a defensive copy of per-day DAY/NIGHT doctor name lists."""
        copied = []
        if assignments is None:
            return copied
        for day_entry in assignments:
            if not isinstance(day_entry, dict):
                raise ValueError("Položka přiřazení dne musí být slovník.")
            day_doctors = list(day_entry.get(SHIFT_DAY, []))
            night_doctors = list(day_entry.get(SHIFT_NIGHT, []))
            copied.append({
                SHIFT_DAY: day_doctors,
                SHIFT_NIGHT: night_doctors,
            })
        return copied

    def _compute_doctor_counts(self, assignments):
        """Calculate DAY, NIGHT, and TOTAL shift counts per doctor from assignments."""
        counts = {}
        for day_entry in assignments:
            for doctor_name in day_entry.get(SHIFT_DAY, []):
                if doctor_name not in counts:
                    counts[doctor_name] = {SHIFT_DAY: 0, SHIFT_NIGHT: 0, "TOTAL": 0}
                counts[doctor_name][SHIFT_DAY] += 1
                counts[doctor_name]["TOTAL"] += 1

            for doctor_name in day_entry.get(SHIFT_NIGHT, []):
                if doctor_name not in counts:
                    counts[doctor_name] = {SHIFT_DAY: 0, SHIFT_NIGHT: 0, "TOTAL": 0}
                counts[doctor_name][SHIFT_NIGHT] += 1
                counts[doctor_name]["TOTAL"] += 1
        return counts

    def _copy_doctor_counts(self, doctor_counts):
        """Copy doctor_counts dictionary while normalizing dict/int entries."""
        copied = {}
        for name in doctor_counts:
            entry = doctor_counts[name]
            if isinstance(entry, dict):
                day_val = int(entry.get(SHIFT_DAY, 0))
                night_val = int(entry.get(SHIFT_NIGHT, 0))
                total_val = int(entry.get("TOTAL", day_val + night_val))
                copied[name] = {
                    SHIFT_DAY: day_val,
                    SHIFT_NIGHT: night_val,
                    "TOTAL": total_val,
                }
            else:
                copied[name] = {
                    SHIFT_DAY: 0,
                    SHIFT_NIGHT: 0,
                    "TOTAL": int(entry),
                }
        return copied

    def get_doctor_counts(self, doctor_name):
        """Return {'DAY': int, 'NIGHT': int, 'TOTAL': int} for doctor_name."""
        if doctor_name in self.doctor_counts:
            entry = self.doctor_counts[doctor_name]
            return {
                SHIFT_DAY: int(entry.get(SHIFT_DAY, 0)),
                SHIFT_NIGHT: int(entry.get(SHIFT_NIGHT, 0)),
                "TOTAL": int(entry.get("TOTAL", 0)),
            }
        return {SHIFT_DAY: 0, SHIFT_NIGHT: 0, "TOTAL": 0}

    def get_total_shifts(self, doctor_name):
        """Return total assigned shifts for doctor_name."""
        return self.get_doctor_counts(doctor_name)["TOTAL"]

    def to_dict(self):
        """Serialize this ScheduleResult into a plain dictionary."""
        return {
            "assignments": self._copy_assignments(self.assignments),
            "preference_score": self.preference_score,
            "doctor_counts": self._copy_doctor_counts(self.doctor_counts),
        }

    @classmethod
    def from_dict(cls, data):
        """Create a ScheduleResult instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Výsledek rozpisu musí být slovník.")
        return cls(
            assignments=data.get("assignments", []),
            preference_score=data.get("preference_score", 0),
            doctor_counts=data.get("doctor_counts"),
        )


class EngineStatus:
    """Snapshot of the parallel scheduler engine's current progress and state."""

    def __init__(
        self,
        state="IDLE",
        elapsed_seconds=0.0,
        found_count=0,
        explored_branches=0,
        total_tasks=0,
        completed_tasks=0,
        worker_statuses=None,
        warnings=None,
        error_message="",
        log_file_path="",
    ):
        """Initialize an EngineStatus snapshot."""
        self.state = str(state)
        self.elapsed_seconds = float(elapsed_seconds)
        self.found_count = int(found_count)
        self.explored_branches = int(explored_branches)
        self.total_tasks = int(total_tasks)
        self.completed_tasks = int(completed_tasks)
        self.worker_statuses = list(worker_statuses) if worker_statuses is not None else []
        self.warnings = list(warnings) if warnings is not None else []
        self.error_message = str(error_message) if error_message is not None else ""
        self.log_file_path = str(log_file_path) if log_file_path is not None else ""

    def to_dict(self):
        """Serialize this EngineStatus snapshot into a plain dictionary."""
        return {
            "state": self.state,
            "elapsed_seconds": self.elapsed_seconds,
            "found_count": self.found_count,
            "explored_branches": self.explored_branches,
            "total_tasks": self.total_tasks,
            "completed_tasks": self.completed_tasks,
            "worker_statuses": list(self.worker_statuses),
            "warnings": list(self.warnings),
            "error_message": self.error_message,
            "log_file_path": self.log_file_path,
        }

    @classmethod
    def from_dict(cls, data):
        """Create an EngineStatus instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Stav enginu musí být slovník.")
        return cls(
            state=data.get("state", "IDLE"),
            elapsed_seconds=data.get("elapsed_seconds", 0.0),
            found_count=data.get("found_count", 0),
            explored_branches=data.get("explored_branches", 0),
            total_tasks=data.get("total_tasks", 0),
            completed_tasks=data.get("completed_tasks", 0),
            worker_statuses=data.get("worker_statuses"),
            warnings=data.get("warnings"),
            error_message=data.get("error_message", ""),
            log_file_path=data.get("log_file_path", ""),
        )
