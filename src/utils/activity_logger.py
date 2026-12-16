"""Structured JSONL activity logging and crash-resilient log analysis."""

from datetime import datetime
import json
import os


class ActivityLogger:
    """Writes atomic fsynced JSONL worker logs and analyzes completed or crashed runs."""

    @staticmethod
    def _default_logs_dir():
        """Resolve <project_root>/logs relative to src/utils/."""
        utils_dir = os.path.dirname(os.path.abspath(__file__))
        src_dir = os.path.dirname(utils_dir)
        project_root = os.path.dirname(src_dir)
        return os.path.join(project_root, "logs")

    @staticmethod
    def create_log_path(logs_dir=None, prefix="run"):
        """Create and reserve a unique .jsonl log file path for one solver run."""
        target_dir = os.path.abspath(logs_dir) if logs_dir else ActivityLogger._default_logs_dir()
        os.makedirs(target_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        pid = os.getpid()
        base_name = "{0}_{1}_pid{2}".format(prefix, timestamp, pid)

        counter = 0
        while True:
            if counter == 0:
                filename = base_name + ".jsonl"
            else:
                filename = "{0}_{1}.jsonl".format(base_name, counter)

            candidate = os.path.join(target_dir, filename)
            try:
                # Atomically reserve the file so concurrent runs in the same second never collide.
                fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                os.close(fd)
                return candidate
            except FileExistsError:
                counter += 1

    @staticmethod
    def write_event(log_path, log_lock, event_type, actor, details=None, sync=True):
        """Append one JSONL event record safely under lock, flushing and optionally fsyncing to disk."""
        if not log_path:
            return

        record = {
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "pid": os.getpid(),
            "actor": str(actor),
            "event_type": str(event_type),
            "details": details if details is not None else {},
        }
        line = json.dumps(record, ensure_ascii=False) + "\n"

        if log_lock is not None:
            log_lock.acquire()
        try:
            parent_dir = os.path.dirname(os.path.abspath(log_path))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)

            with open(log_path, "a", encoding="utf-8") as log_file:
                log_file.write(line)
                log_file.flush()
                if sync:
                    os.fsync(log_file.fileno())
        finally:
            if log_lock is not None:
                log_lock.release()

    @staticmethod
    def list_log_files(logs_dir=None):
        """Return all .jsonl log file paths in logs_dir sorted newest-first."""
        target_dir = os.path.abspath(logs_dir) if logs_dir else ActivityLogger._default_logs_dir()
        if not os.path.isdir(target_dir):
            return []

        log_files = []
        for entry in os.listdir(target_dir):
            if entry.endswith(".jsonl"):
                full_path = os.path.join(target_dir, entry)
                if os.path.isfile(full_path):
                    log_files.append(full_path)

        log_files.sort(key=ActivityLogger._log_sort_key, reverse=True)
        return log_files

    @staticmethod
    def _log_sort_key(file_path):
        """Sort key pairing modification time and filename for deterministic newest-first order."""
        try:
            mtime = os.path.getmtime(file_path)
        except Exception:
            mtime = 0.0
        return (mtime, os.path.basename(file_path))

    @staticmethod
    def analyze_log_file(file_path):
        """Parse a .jsonl log file, tolerating truncated crash tails and finding interrupted tasks."""
        if not file_path or not os.path.isfile(file_path):
            raise FileNotFoundError("Soubor deníku událostí nebyl nalezen: " + str(file_path))

        with open(file_path, "r", encoding="utf-8", errors="replace") as log_file:
            raw_lines = log_file.readlines()

        non_empty_lines = []
        for raw_line in raw_lines:
            stripped = raw_line.strip()
            if stripped:
                non_empty_lines.append(stripped)

        events = []
        malformed_lines = 0
        has_truncated_tail = False

        run_started = False
        run_finished = False
        run_aborted = False
        started_at = ""
        ended_at = ""
        total_solutions_found = 0

        worker_stats = {}
        claimed_order = []
        claimed_info = {}
        finished_task_ids = set()

        total_non_empty = len(non_empty_lines)
        for index, line_text in enumerate(non_empty_lines):
            try:
                record = json.loads(line_text)
                if not isinstance(record, dict):
                    raise ValueError("Log line is not a JSON object.")
            except Exception:
                malformed_lines += 1
                if index == total_non_empty - 1:
                    has_truncated_tail = True
                continue

            events.append(record)
            event_type = str(record.get("event_type", ""))
            actor = str(record.get("actor", "unknown"))
            pid = record.get("pid")
            timestamp = str(record.get("timestamp", ""))
            details = record.get("details")
            if not isinstance(details, dict):
                details = {}

            if not started_at:
                started_at = timestamp
            ended_at = timestamp

            if event_type == "RUN_STARTED":
                run_started = True
                started_at = timestamp
            elif event_type == "RUN_FINISHED":
                run_finished = True
                ended_at = timestamp
            elif event_type == "RUN_ABORTED":
                run_aborted = True
                ended_at = timestamp

            if event_type == "SOLUTION_FOUND":
                total_solutions_found += 1

            is_worker_event = event_type in (
                "WORKER_STARTED",
                "TASK_CLAIMED",
                "TASK_FINISHED",
                "PAUSED",
                "RESUMED",
                "WORKER_EXITED",
            )
            if is_worker_event or (event_type == "SOLUTION_FOUND" and actor not in ("engine", "scheduler", "coordinator")):
                if actor not in worker_stats:
                    worker_stats[actor] = {
                        "actor": actor,
                        "pid": pid,
                        "tasks_claimed": 0,
                        "tasks_finished": 0,
                        "solutions_found": 0,
                        "pauses": 0,
                        "resumes": 0,
                        "exited": False,
                    }
                stats = worker_stats[actor]
                if pid is not None:
                    stats["pid"] = pid

                if event_type == "TASK_CLAIMED":
                    stats["tasks_claimed"] += 1
                elif event_type == "TASK_FINISHED":
                    stats["tasks_finished"] += 1
                elif event_type == "SOLUTION_FOUND":
                    stats["solutions_found"] += 1
                elif event_type == "PAUSED":
                    stats["pauses"] += 1
                elif event_type == "RESUMED":
                    stats["resumes"] += 1
                elif event_type == "WORKER_EXITED":
                    stats["exited"] = True

            if event_type == "TASK_CLAIMED" and "task_id" in details:
                task_id = details["task_id"]
                if task_id not in claimed_info:
                    claimed_order.append(task_id)
                claimed_info[task_id] = {
                    "task_id": task_id,
                    "actor": actor,
                    "pid": pid,
                    "claimed_at": timestamp,
                }
            elif event_type == "TASK_FINISHED" and "task_id" in details:
                finished_task_ids.add(details["task_id"])

        interrupted_tasks = []
        interrupted_task_details = []
        for task_id in claimed_order:
            if task_id not in finished_task_ids:
                interrupted_tasks.append(task_id)
                interrupted_task_details.append(claimed_info[task_id])

        if run_aborted:
            run_status = "RUN_ABORTED"
        elif run_finished:
            run_status = "RUN_FINISHED"
        elif run_started:
            run_status = "RUN_STARTED"
        else:
            run_status = "UNKNOWN"

        is_crash_suspected = bool(
            (run_started and not run_finished and not run_aborted)
            or len(interrupted_tasks) > 0
            or malformed_lines > 0
        )

        workers_list = []
        for actor_key in sorted(worker_stats.keys()):
            workers_list.append(worker_stats[actor_key])

        return {
            "file_path": file_path,
            "total_lines": total_non_empty,
            "valid_events_count": len(events),
            "malformed_lines": malformed_lines,
            "has_truncated_tail": has_truncated_tail,
            "run_started": run_started,
            "run_finished": run_finished,
            "run_aborted": run_aborted,
            "run_status": run_status,
            "is_crash_suspected": is_crash_suspected,
            "started_at": started_at,
            "ended_at": ended_at,
            "total_solutions_found": total_solutions_found,
            "worker_stats": worker_stats,
            "workers": workers_list,
            "interrupted_tasks": interrupted_tasks,
            "interrupted_task_details": interrupted_task_details,
            "events": events,
        }
